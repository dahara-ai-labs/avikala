// What the app makes of findings: their kinds and words, their order, where each
// stands on a page, what a row is called, and what is said of them. Nothing here
// touches the page, so that it can be tested by itself.

import { columnName, isFigure } from "../table/grid.js";
import { cutText } from "../text/limits.js";

/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").FindingKind} FindingKind */
/** @typedef {import("../types.js").PageShape} PageShape */
/** @typedef {import("../types.js").Counts} Counts */
/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("../types.js").Element} Element */

/**
 * @typedef {object} Target Where a finding stands on a page, as far as what it names
 *   is there and drawn.
 * @property {"page" | "part" | "block" | "row" | "cell"} level
 * @property {number} [at] The part's place on the page, from 0.
 * @property {number} [block] From 1.
 * @property {number} [row] From 1.
 * @property {number} [column] From 1.
 * @property {"no_part" | "no_block" | "no_row" | "undrawn"} [why] Why it stands less
 *   exactly than it names.
 */

/** @typedef {{ finding: Finding, target: Target }} Mark */

/** The kinds, the most pressing first. */
export const READ_KINDS = /** @type {const} */ ([
  "failed",
  "does_not_add_up",
  "doubtful",
  "could_not_be_judged",
]);

/** Those, and what a person has answered (14.8), which presses least. */
export const KINDS = /** @type {const} */ ([...READ_KINDS, "corrected", "settled"]);

/** @typedef {typeof KINDS[number]} ShownKind What a mark is drawn and told as. */

/** @type {Record<ShownKind, string>} */
export const WORDS = {
  failed: "Not read",
  does_not_add_up: "Does not add up",
  doubtful: "Doubtful",
  could_not_be_judged: "Could not be judged",
  corrected: "Changed by you",
  settled: "Left as read",
};

/** Said with "Changed by you" for as long as it is true: until the checks run
 * again on what was changed (14.9). */
export const NOT_CHECKED = "Not checked since you changed it.";

/** Said of a mark that is still open where something else of what it is on was
 * changed: what it says, a sum among it, is of the figures as they were. */
export const FROM_BEFORE = "Worked out before your change, and not again since.";

/** Said of a mark that was answered as right after a part of what it names had
 * been changed: it is changed, and not left as read. */
export const REST_AS_READ =
  "You changed part of what it names, and said the rest is right as read.";

/** Said of a mark that stays as it was although its table was checked again. */
export const UNSETTLED = "Checked again: your change does not settle this.";

// Of a finding that the check of tables said of the corrected figures that it
// holds, or is gone: its word, and what is said of it.
const AGAIN = {
  holds: ["Adds up now", "Checked again: with your change, the figures add up."],
  gone: [
    "No longer found",
    "Checked again: with your change, this is no longer found.",
  ],
};

/** @param {string | undefined} state */
const held = (state) =>
  state === "holds" || state === "gone" ? AGAIN[state] : undefined;

/**
 * What is said of a finding since its part was changed, or nothing.
 *
 * @param {Finding & { state?: string, again?: boolean, unsettled?: boolean }} finding
 */
export function sinceWords(finding) {
  const again = held(finding.state);
  if (again) return again[1];
  if (finding.unsettled && finding.state !== "looked_at") return UNSETTLED;
  if (finding.state === "changed") return NOT_CHECKED;
  return finding.again && finding.state !== "looked_at"
    ? "Checked again since you changed the figures."
    : "";
}

/** Said under a finding that was answered: what it was found in. One that the
 * check gave with what was changed in it was not found in what was read.
 * @param {Finding & { again?: boolean }} finding */
export const foundIn = ({ again }) =>
  again
    ? "The app found this with your changes counted in."
    : "The app found this when it read the page.";

/**
 * What a finding is drawn and told as: its kind, one of ours whatever the string,
 * or what a person has answered it with.
 *
 * @param {Finding & { state?: string }} finding
 * @returns {ShownKind}
 */
export function kindOf(finding) {
  if (finding.state === "changed" || held(finding.state)) return "corrected";
  if (finding.state === "looked_at") return "settled";
  return Object.hasOwn(WORDS, finding.kind) ? finding.kind : "could_not_be_judged";
}

/** The word for it. @param {Finding & { state?: string }} finding */
export const wordOf = (finding) => {
  const again = held(finding.state);
  if (again) return again[0];
  return finding.state === "looked_at" && finding.kind === "failed"
    ? "Left unread"
    : WORDS[kindOf(finding)];
};

/** The most pressing kind of these, or none. @param {Finding[]} found */
export const worst = (found) =>
  KINDS.find((kind) => found.some((one) => kindOf(one) === kind));

/**
 * Those that are stepped through: what claims something, and what could not be
 * judged only where that is asked for.
 *
 * @param {Finding[]} found
 * @param {boolean} [unjudged]
 */
export const places = (found, unjudged = false) =>
  unjudged ? found : found.filter((one) => kindOf(one) !== "could_not_be_judged");

/**
 * The place after, or before, the finding `from` among those of its page, or the
 * first or last of a page where `from` is null.
 *
 * @param {Finding[]} found All of a page, in order.
 * @param {string | null} from
 * @param {1 | -1} by
 * @param {boolean} [unjudged]
 * @returns {Finding | undefined}
 */
export function neighbour(found, from, by, unjudged = false) {
  const here = from === null ? -1 : found.findIndex((one) => one.id === from);
  let after = found;
  if (here >= 0) after = by > 0 ? found.slice(here + 1) : found.slice(0, here);
  const stepped = places(after, unjudged);
  return by > 0 ? stepped[0] : stepped.at(-1);
}

/**
 * The place after, or before, a part that is chosen and has no mark of its own, or
 * a row of one, among those of its page.
 *
 * @param {Mark[]} marks All of a page, in order.
 * @param {number} at The part's place on the page, from 0.
 * @param {number} row The chosen row, or 0.
 * @param {1 | -1} by
 * @param {boolean} [unjudged]
 * @returns {Mark | undefined}
 */
export function beyond(marks, at, row, by, unjudged = false) {
  const found = marks.filter(({ finding, target }) => {
    if (!unjudged && kindOf(finding) === "could_not_be_judged") return false;
    const part = target.at ?? -1;
    if (part !== at) return by > 0 ? part > at : part < at;
    const line = target.row ?? 0;
    return by > 0 ? line > row : line < row;
  });
  return by > 0 ? found[0] : found.at(-1);
}

/**
 * Where a row stands among the lines of its table on the page, and how many lines
 * there are: a row that the reading lost, as a finding says, is a line there too.
 *
 * @param {Finding[]} findings
 * @param {string} element
 * @param {number} block
 * @param {number} row
 * @param {number} rows Those that were read.
 */
export function linesOf(findings, element, block, row, rows) {
  const lost = findings.filter(
    (one) =>
      one.missing_above &&
      one.element === element &&
      one.block === block &&
      one.rows?.length,
  );
  const above = lost.filter((one) => Math.min(...(one.rows ?? [])) <= row);
  return { row: row + above.length, rows: rows + lost.length };
}

/**
 * Where a place stands among all of the document's, from 1; unknown until every
 * page before its own is here.
 *
 * @param {(page: number) => Finding[] | undefined} of The findings of a page.
 * @param {string} id
 * @param {number} page
 * @param {boolean} [unjudged]
 * @returns {number | undefined}
 */
export function position(of, id, page, unjudged = false) {
  let before = 0;
  for (let number = 1; number < page; number += 1) {
    const found = of(number);
    if (!found) return undefined;
    before += places(found, unjudged).length;
  }
  const at = places(of(page) ?? [], unjudged).findIndex((one) => one.id === id);
  return at < 0 ? undefined : before + at + 1;
}

/**
 * Where a finding stands, given the part it names: its place on the page, from 0,
 * and the part, or -1 and none where the page has no part of that name.
 *
 * @param {Finding} finding
 * @param {number} at
 * @param {Element | undefined} element
 * @param {{ parts: number, blocks: number }} limits
 * @returns {Target}
 */
function placed(finding, at, element, limits) {
  if (finding.element === undefined) return { level: "page" };
  if (!element) return { level: "page", why: "no_part" };
  if (at >= limits.parts) return { level: "page", why: "undrawn" };
  const number = finding.block;
  if (number === undefined) return { level: "part", at };
  const block = element.blocks[number - 1];
  if (!block) return { level: "part", at, why: "no_block" };
  if (number > limits.blocks) return { level: "part", at, why: "undrawn" };
  /** @type {Target} */
  const whole = { level: "block", at, block: number };
  const row = finding.rows?.[0];
  const column = finding.columns?.[0];
  if (row === undefined && column === undefined) return whole;
  // A row that a person added is drawn by no number of the reading.
  if (row === undefined && finding.rows_added?.length) return whole;
  const table = block.kind === "table" ? block.table : undefined;
  if (!table || (row ?? 1) > table.rows) return { ...whole, why: "no_row" };
  if (column === undefined) return { ...whole, level: "row", row };
  if (column > table.columns) {
    return row === undefined
      ? { ...whole, why: "no_row" }
      : { ...whole, level: "row", row, why: "no_row" };
  }
  // A column alone is marked where it is named, at its head.
  return { ...whole, level: "cell", row: row ?? 1, column };
}

/**
 * Where a finding stands on its page. What it names and is not there, or is not
 * drawn for its size, is left out, so that what remains is true.
 *
 * @param {Finding} finding
 * @param {PageShape} data
 * @param {{ parts: number, blocks: number }} limits
 */
export function targetOf(finding, data, limits) {
  const at = data.elements.findIndex((one) => one.id === finding.element);
  return placed(finding, at, data.elements[at], limits);
}

/**
 * The findings of a page by where they stand: those about the page, and those of
 * each part by its place, in the order given.
 *
 * @param {PageShape} data
 * @param {{ parts: number, blocks: number }} limits
 * @returns {{ page: Mark[], parts: Map<number, Mark[]>, all: Mark[] }}
 */
export function marksOf(data, limits) {
  // Looked up once, so that thousands of findings stay quick.
  const index = new Map(data.elements.map((element, at) => [element.id, at]));
  /** @type {Mark[]} */
  const page = [];
  /** @type {Map<number, Mark[]>} */
  const parts = new Map();
  const all = data.findings.map((finding) => {
    const named = finding.element;
    const at = named === undefined ? -1 : (index.get(named) ?? -1);
    const mark = { finding, target: placed(finding, at, data.elements[at], limits) };
    const part = mark.target.at;
    if (part === undefined) page.push(mark);
    else {
      const of = parts.get(part);
      if (of) of.push(mark);
      else parts.set(part, [mark]);
    }
    return mark;
  });
  return { page, parts, all };
}

const NAME = 40;

/** @param {string} text */
const short = (text) => {
  const cut = cutText(text.trim(), NAME);
  return cut.left ? `${cut.text.trimEnd()}…` : cut.text;
};

/**
 * The words of each row of a table, and which of them more than one row has. A table
 * can have thousands of rows and as many marks, so it is gone through once.
 *
 * @type {WeakMap<Table, { words: Map<number, string>, shared: Set<string> }>}
 */
const named = new WeakMap();

/** The first two of each row's cells that are words. @param {Table} table */
function wordsOfRows(table) {
  let found = named.get(table);
  if (found) return found;
  /** @type {Map<number, string[]>} */
  const rows = new Map();
  for (const cell of table.cells) {
    if (!cell.text.trim() || isFigure(cell.text)) continue;
    const words = rows.get(cell.row);
    if (!words) rows.set(cell.row, [short(cell.text)]);
    else if (words.length < 2) words.push(short(cell.text));
  }
  /** @type {Set<string>} */
  const seen = new Set();
  found = { words: new Map(), shared: new Set() };
  for (const [row, two] of rows) {
    const words = two.join(", ");
    found.words.set(row, words);
    if (seen.has(words)) found.shared.add(words);
    seen.add(words);
  }
  named.set(table, found);
  return found;
}

/**
 * What the rows or columns of a finding are called: a row by its own words, which is
 * how a person looks for it.
 *
 * @param {Table} table
 * @param {number[]} rows
 * @param {number[]} columns
 * @returns {string | undefined}
 */
export function rowName(table, rows, columns) {
  const [row] = rows;
  if (row === undefined) {
    const [column] = columns;
    if (column === undefined || column > table.columns) return undefined;
    const head = columnName(table, column);
    return head ? `the column “${short(head)}”` : `column ${column}`;
  }
  if (row > table.rows) return undefined;
  const { words, shared } = wordsOfRows(table);
  const own = words.get(row);
  // Words that other rows have too are told apart by the row's number.
  const name = !own ? `row ${row}` : shared.has(own) ? `${own}, row ${row}` : own;
  const more = rows.length - 1;
  return more ? `${name} and ${more} more ${more === 1 ? "row" : "rows"}` : name;
}

/**
 * The pages with places, those with the most first, then those with the more
 * pressing kind.
 *
 * @param {Finding[]} found
 * @returns {{ page: number, places: number, kind: ShownKind }[]}
 */
export function lookFirst(found) {
  /** @type {Map<number, Finding[]>} */
  const pages = new Map();
  for (const one of places(found)) {
    // One about the whole document is on no page to look at.
    if (one.whole_document) continue;
    const of = pages.get(one.page);
    if (of) of.push(one);
    else pages.set(one.page, [one]);
  }
  return [...pages]
    .map(([page, of]) => ({
      page,
      places: of.length,
      kind: /** @type {ShownKind} */ (worst(of)),
    }))
    .sort(
      (a, b) =>
        b.places - a.places ||
        KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) ||
        a.page - b.page,
    );
}

/** The places of a document by kind, in words. @param {Counts} counts */
export function summary(counts) {
  const sums = counts.does_not_add_up;
  return [
    counts.failed && `${counts.failed} not read`,
    sums && `${sums} ${sums === 1 ? "that does" : "that do"} not add up`,
    counts.doubtful && `${counts.doubtful} doubtful`,
  ]
    .filter(Boolean)
    .join(", ");
}

/**
 * Whether an element is all of its page: a page read whole, or one that failed to
 * be read at all, which is one part whose box is the page.
 *
 * @param {import("../types.js").Element} element
 */
export const fillsPage = ({ whole_page, status, box }) =>
  Boolean(whole_page) || (status === "failed" && box.join() === "0,0,1,1");

// Whether `reason` holds `figure` as it is, and not as a part of a longer number.
const holds = (/** @type {string} */ reason, /** @type {string} */ figure) =>
  new RegExp(
    `(?<!\\d|\\d[.,])${figure.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![.,]?\\d)`,
  ).test(reason);

/**
 * What was read and what was expected, as a sentence: only of a finding about a
 * figure that was read, which names a cell, and whose reason does not hold both
 * already. Nothing where a row may be missing, as what stands there was read.
 *
 * @param {Finding} finding
 */
export function expectation(finding) {
  const { found, expected, reason, rows, rows_added, columns } = finding;
  const cell = columns?.length && (rows?.length || rows_added?.length);
  const figures = [found, expected].filter((figure) => figure !== undefined);
  if (finding.missing_above || !cell) return "";
  if (figures.every((figure) => holds(reason, figure))) return "";
  const said = [
    found === undefined ? "" : `read as ${short(found)}`,
    expected === undefined ? "" : `expected ${short(expected)}`,
  ]
    .filter(Boolean)
    .join(", ");
  return `${said.charAt(0).toUpperCase()}${said.slice(1)}.`;
}

/**
 * What is said of `count` places to look at, `unread` of which were not read: a
 * part each, or a whole page.
 *
 * @param {number} count
 * @param {number} unread
 * @param {string} [said] The count as it is written.
 */
export function needing(count, unread, said = String(count)) {
  const one = count === 1;
  if (unread === count) return `${said} ${one ? "place was" : "places were"} not read`;
  return `${said} ${one ? "place needs" : "places need"} a look`;
}

/**
 * What a screen reader is told of a mark that is reached.
 *
 * @param {Finding} finding
 * @param {string} where
 * @param {[number, number] | undefined} at Which of how many places.
 */
export function announcement(finding, where, at) {
  const kind = kindOf(finding);
  const head = [WORDS[kind], at ? `${at[0]} of ${at[1]}` : "", where].filter(Boolean);
  const reason = cutText(finding.reason, 1000).text;
  return [
    `${head.join(", ")}.`,
    sinceWords(finding),
    "rest" in finding && finding.rest ? REST_AS_READ : "",
    "since" in finding && finding.since ? FROM_BEFORE : "",
    reason,
    // What was expected is of the figure as it was read.
    kind === "corrected" ? "" : expectation(finding),
  ]
    .filter(Boolean)
    .join(" ");
}
