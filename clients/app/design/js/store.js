// A recording, the corrections made to it, and what the checks say of the corrected
// figures. The last is a stand-in for the design: it can judge the samples' own
// findings and nothing else.

import { plainText, placeKey } from "./read.js";

export async function load(folder) {
  const base = new URL(`../../samples/${folder}/`, import.meta.url);
  const get = async (name) => (await fetch(new URL(name, base))).json();
  const document = await get("document.json");
  const pages = new Map(await Promise.all(document.pages.map(async (page) => [page.number, await get(`pages/${page.number}.json`)])));
  return { folder, document, pages, picture: (number) => new URL(`pages/${number}.webp`, base).href, saved: () => get("corrections.json") };
}

const amount = (text) => {
  const clean = (text ?? "").replaceAll(",", "").trim();
  return /^-?\d+(\.\d+)?$/.test(clean) ? Math.round(Number(clean) * 100) : undefined;
};
export const money = (pence) => (pence / 100).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export class Store {
  /** Each entry is a list of changes made together, so that one undo takes them back. */
  history = [];
  undone = [];
  listeners = new Set();

  constructor(recording) {
    Object.assign(this, recording);
  }

  /** What was corrected goes along when the view is switched, which in this design is
   * another page. The app keeps it in a file of its own (C317). */
  recall() {
    this.history = JSON.parse(sessionStorage.getItem(`corrections:${this.folder}`) ?? "[]");
    return this;
  }

  keep() {
    sessionStorage.setItem(`corrections:${this.folder}`, JSON.stringify(this.history));
  }

  get corrections() {
    return this.history.flat();
  }

  changed() {
    this.keep();
    for (const run of this.listeners) run();
  }

  add(...entries) {
    this.history.push(entries.map((entry) => ({ ...entry, at: new Date().toISOString() })));
    this.undone = [];
    this.changed();
  }

  undo() {
    const entry = this.history.pop();
    if (entry) this.undone.push(entry);
    this.changed();
    return entry;
  }

  redo() {
    const entry = this.undone.pop();
    if (entry) this.history.push(entry);
    this.changed();
    return entry;
  }

  /** The correction in force at a place, the last one made. */
  at(place) {
    const key = placeKey(place);
    return this.corrections.findLast((entry) => entry.place && placeKey(entry.place) === key);
  }

  /** A row by its own words, which is how a person looks for it. */
  rowName(finding) {
    const table = finding.element && this.element(finding.element)?.blocks[(finding.block ?? 1) - 1]?.table;
    if (!table || !finding.rows) return undefined;
    const words = table.cells.filter((cell) => cell.row === finding.rows[0] && cell.text && !/^[\d.,\s%−-]+$/.test(cell.text)).slice(0, 2).map((cell) => cell.text);
    return words.join(", ") || `row ${finding.rows[0]}`;
  }

  element(id) {
    for (const page of this.pages.values()) {
      const found = page.elements.find((element) => element.id === id);
      if (found) return found;
    }
    return undefined;
  }

  pageOf(id) {
    for (const page of this.pages.values()) if (page.elements.some((element) => element.id === id)) return page.number;
    return undefined;
  }

  read(place) {
    const block = this.element(place.element)?.blocks[(place.block ?? 1) - 1];
    if (place.row === undefined) return plainText(block);
    return block?.table?.cells.find((cell) => cell.row === place.row && cell.column === place.column)?.text ?? "";
  }

  now(place) {
    return this.at(place)?.now ?? this.read(place);
  }

  /** The rows a person added before a row, which is not yet in the plan's shapes. */
  added(element, before) {
    return this.corrections.filter((entry) => entry.row_added && entry.row_added.element === element && entry.row_added.before === before);
  }

  get findings() {
    return [...this.pages.values()].flatMap((page) => page.findings);
  }

  /** What can be said of a mark that a correction has settled, and no more. */
  settled(finding) {
    if (finding.kind === "does_not_add_up" && finding.check === "tables") return "The rows now add up to the stated total.";
    return { failed: "What you typed is kept. Nothing has checked it.", doubtful: "The row is whole again. Its figures were not added up." }[finding.kind] ?? "The figures here now hold together.";
  }

  /** `open`, `cleared` by a correction or `looked_at` by the person. */
  state(finding) {
    if (this.corrections.some((entry) => entry.finding === finding.id)) return "looked_at";
    return this.holds(finding) ? "cleared" : "open";
  }

  open() {
    return this.findings.filter((finding) => finding.kind !== "could_not_be_judged" && this.state(finding) === "open");
  }

  steps() {
    return this.findings.filter((finding) => finding.kind !== "could_not_be_judged");
  }

  holds(finding) {
    if (finding.kind === "failed") return Boolean(this.at({ element: finding.element, block: 1 }));
    if (finding.kind === "doubtful") {
      const row = finding.rows[0];
      const table = this.element(finding.element).blocks[0].table;
      const touched = this.corrections.some((entry) => entry.place?.element === finding.element && entry.place.row === row);
      if (!touched) return false;
      if (finding.columns) {
        // The figure that was run together, and the empty balance, both filled.
        const balance = { element: finding.element, block: 1, row, column: table.columns };
        return amount(this.now({ ...balance, column: finding.columns[0] })) !== undefined && amount(this.now(balance)) !== undefined;
      }
      return Boolean(this.now({ element: finding.element, block: 1, row, column: table.columns }));
    }
    if (finding.kind === "does_not_add_up" && finding.check === "tables") return this.totalHolds(finding);
    if (finding.kind === "does_not_add_up") return this.rowHolds(finding.element, finding.rows[0]);
    return false;
  }

  /** Whether the rows above a stated total add up to it. */
  totalHolds({ element, rows: [row], columns: [column] }) {
    const { header_rows: heads } = this.element(element).blocks[0].table;
    const cell = (at) => amount(this.now({ element, block: 1, row: at, column }));
    let sum = 0;
    for (let at = heads + 1; at < row; at += 1) sum += cell(at) ?? Number.NaN;
    return sum === cell(row);
  }

  /** What can be said when no mark is open, or none was ever made. Never that all is
   * well: only what was looked at, and first of all what was not. */
  verdict() {
    const name = (check) => check.name.charAt(0).toLowerCase() + check.name.slice(1);
    const { checks } = this.document;
    const missed = checks.filter((check) => check.state !== "done");
    const looked = `What was checked: ${checks.filter((check) => check.state === "done").map(name).join("; ")}.`;
    return missed.length
      ? { head: "Not everything was checked", text: `${looked} ${missed.map((check) => `Not checked: ${name(check)}. ${check.why}`).join(" ")}` }
      : { head: "No problem found", text: `${looked} A mistake that these checks cannot see is still possible.` };
  }

  /** Whether a statement's row, and any added before it, lead to its balance. */
  rowHolds(element, row) {
    const cell = (at, column) => amount(this.now({ element, block: 1, row: at, column }));
    let balance = cell(row - 1, 5);
    const step = (out, paid, stated) => {
      balance = (balance ?? Number.NaN) - (out ?? 0) + (paid ?? 0);
      return stated === undefined || balance === stated;
    };
    const added = this.added(element, row).map((entry) => entry.now.map(amount));
    return added.every((cells) => step(cells[2], cells[3], cells[4])) && step(cell(row, 3), cell(row, 4), cell(row, 5));
  }

  /** A statement from its opening to its closing balance, on the figures as they
   * now stand; nothing for a document that is not one. */
  balances() {
    const tables = [...this.pages.values()].flatMap((page) => page.elements).filter((element) => element.blocks[0]?.table?.cells[4]?.text === "Balance");
    if (tables.length === 0) return undefined;
    const sums = { out: 0, paid: 0, uncounted: 0 };
    let opening;
    let closing;
    for (const { id, blocks } of tables) {
      const { rows } = blocks[0].table;
      for (let row = 2; row <= rows; row += 1) {
        for (const entry of this.added(id, row)) {
          sums.out += amount(entry.now[2]) ?? 0;
          sums.paid += amount(entry.now[3]) ?? 0;
        }
        const text = (column) => this.now({ element: id, block: 1, row, column });
        if (row === 2) opening ??= amount(text(5));
        if (row === rows) closing = amount(text(5));
        for (const [name, column] of [["out", 3], ["paid", 4]]) {
          const value = amount(text(column));
          if (value !== undefined) sums[name] += value;
          else if (text(column)) sums.uncounted += 1;
        }
      }
    }
    const worked = opening + sums.paid - sums.out;
    return { opening, ...sums, worked, closing, difference: closing - worked };
  }
}
