// What was read, as elements of our own: text as text, a table's grid as a table.

import { h, math } from "./dom.js";
import { icon, sign } from "./signs.js";

// The samples' formulas as MathML. The app draws them with a library (C311); this
// design has none, so the few it shows are written out here.
const mi = (text) => math("mi", null, text);
const mo = (text) => math("mo", null, text);
const mn = (text) => math("mn", null, text);
const sub = (base, below) => math("msub", null, base, below);
const FORMULAS = {
  L_0: () => [sub(mi("L"), mn("0"))],
  L_1: () => [sub(mi("L"), mn("1"))],
  S: () => [mi("S")],
  "r < 0.3": () => [mi("r"), mo("<"), mn("0.3")],
  "S = \\frac{L_0 - L_1}{L_0} \\times 100\\,\\%": () => [
    mi("S"), mo("="),
    math("mfrac", null, math("mrow", null, sub(mi("L"), mn("0")), mo("−"), sub(mi("L"), mn("1"))), sub(mi("L"), mn("0"))),
    mo("×"), mn("100"), math("mspace", { width: "0.17em" }), mi("%"),
  ],
  "\\bar{S} = \\frac{1}{n} \\sum_{i=1}^{n} S_i": () => [
    math("mover", { accent: "true" }, mi("S"), mo("¯")), mo("="),
    math("mfrac", null, mn("1"), mi("n")),
    math("munderover", null, mo("∑"), math("mrow", null, mi("i"), mo("="), mn("1")), mi("n")),
    sub(mi("S"), mi("i")),
  ],
};

export function drawMath(latex, display = false) {
  const made = FORMULAS[latex];
  if (!made) return h("code", null, latex);
  return math("math", { display: display ? "block" : "inline" }, math("mrow", null, made()));
}

const FIGURE = /^[−-]?[\d.,\s]+%?$/;

/** The columns whose cells are figures, which are set to the right. */
function figureColumns(table) {
  const counts = new Map();
  for (const cell of table.cells) {
    if (cell.header || !cell.text) continue;
    const seen = counts.get(cell.column) ?? { all: 0, figures: 0 };
    seen.all += 1;
    if (FIGURE.test(cell.text)) seen.figures += 1;
    counts.set(cell.column, seen);
  }
  return new Set([...counts].filter(([, seen]) => seen.figures / seen.all > 0.6).map(([column]) => column));
}

export const placeKey = (place) => [place.element, place.block ?? 1, place.row ?? 0, place.column ?? 0].join("|");

function drawTable(table, context) {
  const figures = figureColumns(table);
  const rows = Array.from({ length: table.rows }, () => []);
  for (const cell of table.cells) rows[cell.row - 1].push(cell);
  const made = rows.map((cells, index) => {
    const number = index + 1;
    const filled = new Set();
    const row = h("tr", { data: { row: number } });
    let last = 0;
    for (const cell of cells.sort((a, b) => a.column - b.column)) {
      for (let missing = last + 1; missing < cell.column; missing += 1) if (!filled.has(missing)) row.append(absent(number, missing));
      last = cell.column + (cell.column_span ?? 1) - 1;
      const node = h(
        cell.header ? "th" : "td",
        {
          class: [figures.has(last) && (cell.header || !cell.text || FIGURE.test(cell.text)) && "figures", !figures.has(cell.column) && cell.text.length > 14 && "words"].filter(Boolean).join(" ") || undefined,
          scope: cell.header ? "col" : undefined,
          colspan: cell.column_span,
          rowspan: cell.row_span,
          tabindex: -1,
          data: { row: number, column: cell.column },
        },
        h("bdi", null, cell.text),
      );
      context?.cell?.(node, cell);
      row.append(node);
    }
    // A row that is short of a place shows the place, so that it can be filled.
    for (let missing = last + 1; missing <= table.columns; missing += 1) row.append(absent(number, missing));
    context?.row?.(row, number);
    return row;
  });
  const node = h(
    "table",
    { "aria-label": table.caption ?? "Table" },
    h("thead", null, made.slice(0, table.header_rows)),
    h("tbody", null, made.slice(table.header_rows)),
  );
  return h("div", { class: "frame" }, node);

  function absent(row, column) {
    const cell = h("td", { class: "absent", tabindex: -1, data: { row, column } }, h("span", { class: "away" }, "nothing was read here"));
    context?.cell?.(cell, { row, column, text: "", absent: true });
    return cell;
  }
}

function drawText(block) {
  // `dir` is worked out from the text itself, which it would not be inside a <bdi>.
  const parts = [];
  for (const run of block.runs) {
    if (run.math !== undefined) {
      // So does what opens one.
      const before = parts.at(-1);
      const open = before instanceof Text ? (/[^\s\p{L}\p{N}]+$/u.exec(before.data)?.[0] ?? "") : "";
      if (open) before.data = before.data.slice(0, -open.length);
      parts.push(h("span", { class: "math" }, open, drawMath(run.math)));
      continue;
    }
    // What closes a bracket or a sentence stays with the math before it.
    const close = parts.length ? (/^[^\s\p{L}\p{N}]+/u.exec(run.text)?.[0] ?? "") : "";
    if (close) parts.at(-1).append(close);
    parts.push(document.createTextNode(run.text.slice(close.length)));
  }
  return h(block.heading ? `h${Math.min(6, block.heading + 1)}` : "p", { dir: "auto", class: block.heading ? (block.heading === 1 ? "title" : "section_heading") : undefined }, parts);
}

/** One block; `context` lets the caller mark a table's rows and cells. */
export function drawBlock(block, context) {
  if (block.kind === "text") return drawText(block);
  if (block.kind === "formula") return h("div", { class: "formula" }, drawMath(block.latex, true));
  if (block.kind === "table") return drawTable(block.table, context);
  if (block.kind === "code") return h("pre", null, block.text);
  return h("div", null, h("p", { class: "quiet" }, block.why), h("pre", null, block.text));
}

const HEADINGS = { title: "h2", section_heading: "h3" };

/** What an element holds, by its status. */
export function drawElement(element, context) {
  if (element.status === "waiting") return h("div", { class: "unread", role: "img", "aria-label": "Not read yet" });
  if (element.status === "failed") {
    return h("div", { class: "part-failed", data: { kind: "failed" } }, sign("failed"), h("span", null, "This part could not be read. Look at it on the page."));
  }
  if (element.blocks.length === 0) {
    return h("p", { class: "nothing" }, icon(element.type === "figure" ? "picture" : "minus"), element.type === "figure" ? "A picture" : "Nothing to read here");
  }
  const blocks = element.blocks.map((block, index) => {
    const node = drawBlock(block, context?.(index + 1));
    const holder = h("div", { data: { block: index + 1 } }, node);
    context?.(index + 1)?.block?.(holder, block);
    return holder;
  });
  const heading = HEADINGS[element.type];
  if (heading) return h(heading, { dir: "auto" }, element.blocks[0].runs.map((run) => run.text));
  return blocks.length === 1 ? blocks[0] : h("div", { class: "blocks" }, blocks);
}

/** A block as the plain text a person corrects. */
export function plainText(block) {
  if (!block) return "";
  if (block.kind === "text") return block.runs.map((run) => (run.math === undefined ? run.text : `$${run.math}$`)).join("");
  if (block.kind === "formula") return block.latex;
  return block.text ?? "";
}
