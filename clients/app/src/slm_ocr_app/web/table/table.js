// A table as a real table (C310): its caption, its header cells and spans, the
// figures to the right, a place that nothing was read for shown as one, and one
// cell that can be chosen by pointer and by arrow keys.
//
// A cell is found by its block and its row and column (`cellNode`, `rowNode`), for
// the marks and corrections that later tasks put there.

import { LIMITS, told } from "../text/limits.js";
import { markedUpTo } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import {
  covering,
  figureColumns,
  isFigure,
  layout,
  MOST_PLACES,
  move,
} from "./grid.js";

/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("./grid.js").At} At */
/** @typedef {import("./grid.js").Place} Place */
/** @typedef {import("./grid.js").Row} Row */

/**
 * @typedef {object} Choosing What one table of a part needs to be chosen in.
 * @property {At | null} cell The chosen place of this table, if any.
 * @property {boolean} stop Whether Tab reaches a cell of it.
 * @property {(at: At, from: "click" | "key") => void} choose
 * @property {() => void} leave Back from a cell to its part.
 */

// The most characters of a cell of the first column that is kept on one line.
const SHORT = 12;
// A letter that is written from right to left.
const RIGHT_TO_LEFT = /^[\u0591-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/;

/** Whether the table's columns run from right to left, as its first letter does.
 * @param {Table} table */
function runsRight(table) {
  for (const { text } of table.cells.slice(0, 40)) {
    const letter = /\p{L}/u.exec(text.slice(0, 200))?.[0];
    if (letter) return RIGHT_TO_LEFT.test(letter);
  }
  return false;
}

/** As many rows as the page's budget of characters lasts for, and one at least.
 * @param {Row[]} rows @param {import("../text/limits.js").Budget} budget */
function within(rows, budget) {
  let kept = 0;
  for (const row of rows) {
    const length = row.places.reduce(
      (sum, place) => sum + Math.min(place.text.length, LIMITS.cell),
      0,
    );
    if (kept > 0 && length > budget.characters) break;
    budget.characters = Math.max(0, budget.characters - length);
    kept += 1;
  }
  return rows.slice(0, kept);
}

/** @param {Place} place */
function words(place) {
  if (place.absent) return html`<span class="away">nothing was read here</span>`;
  return markedUpTo(place.text, LIMITS.cell);
}

/**
 * @param {Table} table
 * @param {Choosing} choosing
 * @param {import("../text/limits.js").Budget} budget
 */
export function tableView(table, choosing, budget) {
  if (budget.places < 1) {
    return html`<p class="cut-note">A table is not drawn here, as the page holds very
      many. It is in the result.</p>`;
  }
  const { rows: all, cut } = layout(table, Math.min(MOST_PLACES, budget.places));
  const rows = within(all, budget);
  const left = cut + all.length - rows.length;
  budget.places -= rows.reduce((sum, row) => sum + row.places.length, 0);
  const figures = figureColumns(table);
  const rtl = runsRight(table);
  const direction = rtl ? "rtl" : "ltr";
  const current = choosing.cell
    ? covering(rows, choosing.cell.row, choosing.cell.column)
    : undefined;
  const stop = choosing.stop ? (current ?? rows[0]?.places[0]) : undefined;

  /** @param {Place} place */
  const classes = (place) =>
    [
      figures.has(place.column + place.columnSpan - 1) &&
      (place.header || !place.text || isFigure(place.text))
        ? "figures"
        : place.text.length > 60
          ? "words long"
          : place.text.length > 14 && !figures.has(place.column)
            ? "words"
            : // Such as two figures that were read into one cell.
              !isFigure(place.text) && place.text.includes(" ") && !place.header
              ? "split"
              : "",
      place.absent ? "absent" : "",
      place.scope?.startsWith("col") && place.text.length > 12 ? "named" : "",
      place.column === 1 && place.columnSpan === 1 ? "first" : "",
      // Such as a date: broken over two lines, it is slow to read.
      place.column === 1 && place.text.length <= SHORT ? "short" : "",
      place === current ? "current" : "",
    ]
      .filter(Boolean)
      .join(" ");

  /** @param {Place} place */
  const cell = (place) => {
    const rowspan = place.rowSpan > 1 ? place.rowSpan : nothing;
    const colspan = place.columnSpan > 1 ? place.columnSpan : nothing;
    const tab = place === stop ? "0" : "-1";
    const chosen = place === current ? "true" : nothing;
    // A header cell with no words names nothing, and is read as any cell.
    return place.header && place.text
      ? html`<th class=${classes(place)} dir="auto" scope=${place.scope ?? nothing}
          rowspan=${rowspan} colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}>${words(place)}</th>`
      : html`<td class=${classes(place)} dir="auto" rowspan=${rowspan}
          colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}>${words(place)}</td>`;
  };

  /** @param {Row} row */
  const line = (row) => {
    const marks = [
      choosing.cell?.row === row.number ? "current-row" : "",
      row.closes ? "head-end" : "",
    ];
    return html`<tr class=${marks.filter(Boolean).join(" ")}
      data-row=${row.number}>${row.places.map(cell)}</tr>`;
  };

  /** The cell that an event is about, if it is one of this table's.
   * @param {Event} event */
  const aimed = (event) => {
    const node = /** @type {Element} */ (event.target).closest("td, th");
    return node instanceof HTMLTableCellElement ? node : null;
  };
  /** @param {HTMLTableCellElement} node */
  const startOf = (node) => ({
    row: Number(node.dataset.row),
    column: Number(node.dataset.column),
  });

  const click = (/** @type {MouseEvent} */ event) => {
    const node = aimed(event);
    if (!node) return;
    event.stopPropagation();
    choosing.choose(startOf(node), "click");
  };

  const keydown = (/** @type {KeyboardEvent} */ event) => {
    const node = aimed(event);
    if (!node || event.altKey) return;
    // With Control or Command, only Home and End are the table's: the arrows are
    // the browser's, such as for going back.
    const whole = event.ctrlKey || event.metaKey;
    if (whole && event.key !== "Home" && event.key !== "End") return;
    // Where the arrows are in the grid: the chosen place, if this cell covers it,
    // and else where the cell starts.
    const held =
      choosing.cell && covering(rows, choosing.cell.row, choosing.cell.column);
    const at = startOf(node);
    const here =
      held && held.row === at.row && held.column === at.column && choosing.cell
        ? choosing.cell
        : at;
    if (event.key === "Escape") choosing.leave();
    else if (event.key === "Enter" || event.key === " ") choosing.choose(here, "key");
    else {
      // In a table that runs from right to left, left is further on.
      const key =
        rtl && event.key === "ArrowLeft"
          ? "ArrowRight"
          : rtl && event.key === "ArrowRight"
            ? "ArrowLeft"
            : event.key;
      const next = move(rows, here, key, whole);
      if (!next) return;
      choosing.choose(next, "key");
    }
    event.preventDefault();
    event.stopPropagation();
  };

  const { caption } = table;
  const head = rows.filter((row) => row.head);
  // The frame runs as its table does, so that it starts at the first column.
  return html`<div class="frame" dir=${direction}>
      <table class="grid" dir=${direction}
        aria-label=${caption ? nothing : "Table"} @click=${click} @keydown=${keydown}>
        ${caption ? html`<caption dir="auto">${markedUpTo(caption, LIMITS.cell)}</caption>` : nothing}
        ${head.length ? html`<thead>${head.map(line)}</thead>` : nothing}
        <tbody>${rows.slice(head.length).map(line)}</tbody>
      </table>
    </div>
    <p class="more" aria-hidden="true">Wider than the text: scroll sideways for the rest.</p>
    ${
      left
        ? html`<p class="cut-note">This table is cut for its size: ${told(left)} more
          ${left === 1 ? "row is" : "rows are"} in the result, which holds all of it.</p>`
        : nothing
    }`;
}

/** @param {Element} part @param {number} block */
const blockIn = (part, block) => part.querySelector(`.block[data-block="${block}"]`);

/**
 * The cell of a part's block that covers a row and column, or null.
 *
 * @param {Element} part
 * @param {{ block: number, row: number, column: number }} place
 * @returns {HTMLTableCellElement | null}
 */
export function cellNode(part, { block, row, column }) {
  const cells = /** @type {Iterable<HTMLTableCellElement>} */ (
    blockIn(part, block)?.querySelectorAll("td, th") ?? []
  );
  for (const cell of cells) {
    const [down, across] = [Number(cell.dataset.row), Number(cell.dataset.column)];
    if (down <= row && row < down + cell.rowSpan) {
      if (across <= column && column < across + cell.colSpan) return cell;
    }
  }
  return null;
}

/**
 * A row of a part's table, or null.
 *
 * @param {Element} part
 * @param {{ block: number, row: number }} place
 * @returns {HTMLTableRowElement | null}
 */
export const rowNode = (part, { block, row }) =>
  blockIn(part, block)?.querySelector(`tr[data-row="${row}"]`) ?? null;
