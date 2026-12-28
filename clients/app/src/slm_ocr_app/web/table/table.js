// A table as a real table (C310): its caption, its header cells and spans, the
// figures to the right, a place that nothing was read for shown as one, and one
// cell that can be chosen by pointer and by arrow keys.
//
// A cell is found by its block and its row and column (`cellNode`, `rowNode`), for
// the marks and corrections that are put there. A row that a person added stands
// before the row it names, and the rows that were read keep their numbers.

import { changed, field } from "../corrections/editor.js";
import { KINDS, WORDS } from "../marks/model.js";
import { sign } from "../signs.js";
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
  windowed,
} from "./grid.js";

/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("./grid.js").At} At */
/** @typedef {import("./grid.js").Place} Place */
/** @typedef {import("./grid.js").Row} Row */

/** @typedef {At & { added?: string }} Spot A place of the table, or of a row added to it.
 *
 * @typedef {object} Changes What a person changed in this table (14.8).
 * @property {Map<string, import("../types.js").Correction>} cells By "row,column".
 * @property {import("../types.js").RowAdded[]} rows Added, in the file's order.
 * @property {import("../types.js").Correction} [caption]
 *
 * @typedef {import("../corrections/editor.js").Editing & { cell?: Spot,
 *   caption?: boolean, row?: { before: number, missing: boolean } }} TableEditing
 *
 * @typedef {object} Choosing What one table of a part needs to be chosen in.
 * @property {Spot | null} cell The chosen place of this table, if any.
 * @property {boolean} stop Whether Tab reaches a cell of it.
 * @property {(at: Spot, from: "click" | "key") => void} choose
 * @property {(from: "click" | "key") => void} [chooseCaption]
 * @property {boolean} [captioned] Whether the caption is what is chosen.
 * @property {Changes} [changes]
 * @property {TableEditing} [editing] What is being typed in this table.
 * @property {() => void} leave Back from a cell to its part.
 * @property {Marked} [marks] What a check says of its cells and rows.
 * @property {{ from: number, to: number }} [rows] Only these rows below the
 *   headings, where it is shown in part.
 */

/**
 * @typedef {import("../marks/model.js").ShownKind} ShownKind
 *
 * @typedef {object} Marked
 * @property {{ row: number, column: number, kind: ShownKind }[]} cells
 * @property {{ row: number, kind: ShownKind, gap: boolean }[]} rows Those named
 *   by a mark, whether it names their cells or not; `gap` where a row may be
 *   missing above.
 */

/** The more pressing of two meanings. @param {ShownKind | undefined} held
 * @param {ShownKind} next */
const pressing = (held, next) =>
  held && KINDS.indexOf(held) <= KINDS.indexOf(next) ? held : next;

/**
 * The marks of a table by the place each is drawn at, and by row; how many stand
 * on rows that are not drawn.
 *
 * @param {Marked | undefined} marks
 * @param {Row[]} rows Those drawn.
 * @param {Row[]} all Every row from the first, of which those drawn are part.
 */
function onPlaces(marks, rows, all) {
  /** @type {Map<Place, ShownKind>} */
  const cells = new Map();
  /** @type {Map<number, ShownKind>} */
  const lines = new Map();
  /** @type {Set<number>} */
  const gaps = new Set();
  /** @type {Set<Place>} The cells that say what their row is. */
  const signed = new Set();
  /** @type {Set<number>} Marked rows in which no cell starts. */
  const bare = new Set();
  const drawn = new Map(rows.map((row) => [row.number, row]));
  const missed = new Set();
  for (const { row, column, kind } of marks?.cells ?? []) {
    const covered = drawn.has(row) ? covering(all, row, column) : undefined;
    // Where the rows are shown in part, the cell is the one drawn for it: at its
    // own row, or, if it began above, at the row of the mark.
    const place =
      covered &&
      (drawn.get(covered.row) ?? drawn.get(row))?.places.find(
        (one) => one.column === covered.column,
      );
    if (place) cells.set(place, pressing(cells.get(place), kind));
    else missed.add(row);
  }
  for (const { row, kind, gap } of marks?.rows ?? []) {
    if (!drawn.has(row)) {
      missed.add(row);
      continue;
    }
    lines.set(row, pressing(lines.get(row), kind));
    if (gap) gaps.add(row);
    // Where no cell that starts in the row is marked, the first that does says
    // what the row is: a cell from above is not in this row's own place.
    const own = new Set(all[row - 1].places.map((place) => place.column));
    const starting = (drawn.get(row)?.places ?? []).filter((place) =>
      own.has(place.column),
    );
    if (starting.some((place) => cells.has(place))) continue;
    if (starting.length) signed.add(starting[0]);
    else bare.add(row);
  }
  return { cells, lines, gaps, signed, bare, missed: missed.size };
}

/** @param {ShownKind} kind */
const said = (kind) => html`${sign(kind)}<span class="away">${WORDS[kind]}: </span>`;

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
    const marked = new Set(choosing.marks?.rows.map((one) => one.row));
    return html`<p class="cut-note">A table is not drawn here, as the page holds very
      many. It is in the result.${
        marked.size ? ` Rows of it that are marked: ${told(marked.size)}.` : ""
      }</p>`;
  }
  // Where it is shown in part, the part may lie beyond where a whole one is cut.
  const { rows: all, cut } = choosing.rows
    ? layout(table, Number.MAX_SAFE_INTEGER)
    : layout(table, Math.min(MOST_PLACES, budget.places));
  const held = choosing.rows ? all : within(all, budget);
  const left = cut + all.length - held.length;
  const rows = choosing.rows ? windowed(held, table.header_rows, choosing.rows) : held;
  budget.places -= rows.reduce((sum, row) => sum + row.places.length, 0);
  const marks = onPlaces(choosing.marks, rows, held);
  const figures = figureColumns(table);
  const rtl = runsRight(table);
  const direction = rtl ? "rtl" : "ltr";
  const { changes, editing } = choosing;
  const chosenAdded = choosing.cell?.added;
  const current =
    choosing.cell && chosenAdded === undefined
      ? covering(held, choosing.cell.row, choosing.cell.column)
      : undefined;
  const stop = choosing.stop ? (current ?? rows[0]?.places[0]) : undefined;
  // Where rows stand that were not read: before these rows.
  const befores = (changes?.rows ?? []).map((entry) => entry.row_added.before);
  if (editing?.row) befores.push(editing.row.before);
  /** The rows added inside a cell that spans rows, which it covers too.
   * @param {Place} place */
  const inside = (place) =>
    befores.filter(
      (before) => before > place.row && before <= place.row + place.rowSpan - 1,
    ).length;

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
    const spans = place.rowSpan + inside(place);
    const rowspan = spans > 1 ? spans : nothing;
    const colspan = place.columnSpan > 1 ? place.columnSpan : nothing;
    const tab = place === stop ? "0" : "-1";
    const chosen = place === current ? "true" : nothing;
    const change = changes?.cells.get(`${place.row},${place.column}`);
    const typing =
      editing?.cell !== undefined &&
      editing.cell.added === undefined &&
      editing.cell.row === place.row &&
      editing.cell.column === place.column;
    const marked = marks.cells.get(place);
    const kind = typing || change ? "corrected" : marked;
    const row = marks.signed.has(place);
    const inner =
      typing && editing
        ? field(editing, 0, "What the page says")
        : change
          ? changed(change.read, change.now)
          : [
              marked ? said(marked) : nothing,
              !marked && row
                ? said(/** @type {ShownKind} */ (marks.lines.get(place.row)))
                : nothing,
              words(place),
            ];
    // A header cell with no words names nothing, and is read as any cell.
    return place.header && place.text
      ? html`<th class=${classes(place)} dir="auto" scope=${place.scope ?? nothing}
          rowspan=${rowspan} colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}
          data-kind=${kind ?? nothing}>${inner}</th>`
      : html`<td class=${classes(place)} dir="auto" rowspan=${rowspan}
          colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}
          data-kind=${kind ?? nothing}>${inner}</td>`;
  };

  /** A marked row that cells from above fill: what it is stands after them.
   * @param {number} number */
  const note = (number) => {
    if (!marks.bare.has(number)) return nothing;
    const chosen =
      choosing.cell?.row === number && choosing.cell.column > table.columns;
    return html`<td class="row-note" tabindex="-1" data-row=${number}
      data-column=${table.columns + 1} aria-current=${chosen ? "true" : nothing}>${said(
        /** @type {ShownKind} */ (marks.lines.get(number)),
      )}<span class="away">this row</span></td>`;
  };

  /** @param {Row} row */
  const line = (row) => {
    const named = [
      choosing.cell?.row === row.number ? "current-row" : "",
      marks.gaps.has(row.number) ? "gap" : "",
      row.closes ? "head-end" : "",
    ].filter(Boolean);
    return html`<tr class=${named.join(" ")}
      data-kind=${marks.lines.get(row.number) ?? nothing}
      data-row=${row.number}>${row.places.map(cell)}${note(row.number)}</tr>`;
  };

  /** What a column is headed. @param {number} column */
  const heading = (column) =>
    (table.header_rows ? covering(all, table.header_rows, column)?.text : undefined) ||
    `column ${column}`;

  /** The columns of a row added before `before`: all but those that a cell which
   * spans rows runs through. @param {number} before */
  const columnsAt = (before) =>
    Array.from({ length: table.columns }, (_, at) => at + 1).filter((column) => {
      const above = covering(all, before, column);
      return !above || above.row >= before;
    });

  /** @param {import("../types.js").RowAdded} entry */
  const addedLine = (entry) => {
    const { id, before } = entry.row_added;
    return html`<tr class="added" data-added=${id} data-kind="corrected">${columnsAt(
      before,
    ).map((column, at) => {
      const typing = editing?.cell?.added === id && editing.cell.column === column;
      const chosen = chosenAdded === id && choosing.cell?.column === column;
      const text = entry.now[column - 1] ?? "";
      // Words wrap as they do in the rows that were read.
      const look = figures.has(column)
        ? "figures"
        : text.length > 60
          ? "words long"
          : text.length > 14
            ? "words"
            : "";
      return html`<td class=${look} dir="auto"
        tabindex="-1" aria-current=${chosen ? "true" : nothing} data-row=${before}
        data-column=${column} data-added=${id}>${
          typing && editing
            ? field(editing, 0, "What the page says")
            : [
                at === 0
                  ? html`${sign("corrected")}<span class="away">Added: </span>`
                  : nothing,
                markedUpTo(text, LIMITS.cell),
              ]
        }</td>`;
    })}</tr>`;
  };

  const newLine = () => {
    const added = editing?.row;
    if (!editing || !added) return nothing;
    const what = added.missing ? "Missing row" : "New row";
    return html`<tr class="added editing" data-kind="corrected">${columnsAt(
      added.before,
    ).map(
      (column) =>
        html`<td class=${figures.has(column) ? "figures" : ""}>${field(
          editing,
          column - 1,
          `${what}, ${heading(column)}`,
        )}</td>`,
    )}</tr>`;
  };

  /** A row with those added before it. @param {Row} row */
  const lines = (row) => {
    if (!befores.length) return line(row);
    const added = (changes?.rows ?? []).filter(
      (entry) => entry.row_added.before === row.number,
    );
    return [
      added.map(addedLine),
      editing?.row?.before === row.number ? newLine() : nothing,
      line(row),
    ];
  };

  /** Those added after the last row. */
  const after = () => {
    const last = table.rows + 1;
    if (!befores.includes(last) || rows.at(-1)?.number !== table.rows) return nothing;
    return [
      (changes?.rows ?? [])
        .filter((entry) => entry.row_added.before === last)
        .map(addedLine),
      editing?.row?.before === last ? newLine() : nothing,
    ];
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
    ...(node.dataset.added ? { added: node.dataset.added } : {}),
  });

  const click = (/** @type {MouseEvent} */ event) => {
    const node = aimed(event);
    if (!node?.dataset.column) return;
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
    // A row that was added is outside the grid the arrows move in.
    if (at.added !== undefined && event.key.startsWith("Arrow")) return;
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
      // Up and down lead out of the cell that stands after a row's last column.
      const down = key === "ArrowDown" ? 1 : key === "ArrowUp" ? -1 : 0;
      const next =
        here.column > table.columns && down
          ? covering(rows, here.row + down, table.columns) && {
              row: here.row + down,
              column: table.columns,
            }
          : move(rows, here, key, whole);
      if (!next) return;
      choosing.choose(next, "key");
    }
    event.preventDefault();
    event.stopPropagation();
  };

  const { caption } = table;
  const rewritten = changes?.caption;
  const captionSaid = () => {
    if (editing?.caption) return field(editing, 0, "What the page says");
    if (rewritten) return changed(rewritten.read, rewritten.now);
    return markedUpTo(/** @type {string} */ (caption), LIMITS.cell);
  };
  // A caption can be chosen, to be corrected as a text is.
  const captionPressed = (/** @type {Event} */ event) => {
    if (!choosing.chooseCaption) return;
    const key = /** @type {KeyboardEvent} */ (event).key;
    if (key !== undefined && key !== "Enter" && key !== " ") return;
    event.preventDefault();
    event.stopPropagation();
    choosing.chooseCaption(key === undefined ? "click" : "key");
  };
  const head = rows.filter((row) => row.head);
  // The frame runs as its table does, so that it starts at the first column.
  return html`<div class="frame" dir=${direction}>
      <table class="grid" dir=${direction}
        aria-label=${caption ? nothing : "Table"} @click=${click} @keydown=${keydown}>
        ${
          caption
            ? html`<caption dir="auto" tabindex=${choosing.stop ? "0" : "-1"}
              aria-current=${choosing.captioned ? "true" : nothing}
              data-kind=${rewritten ? "corrected" : nothing} @click=${captionPressed}
              @keydown=${captionPressed}>${captionSaid()}</caption>`
            : nothing
        }
        ${head.length ? html`<thead>${head.map(line)}</thead>` : nothing}
        <tbody>${rows.slice(head.length).map(lines)}${after()}</tbody>
      </table>
    </div>
    <p class="more" aria-hidden="true">Wider than the text: scroll sideways for the rest.</p>
    ${
      left && marks.missed
        ? html`<p class="cut-note">Rows that are marked and not drawn here:
          ${told(marks.missed)}.</p>`
        : nothing
    }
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
 * @param {{ block: number, row: number, column: number, added?: string }} place
 * @returns {HTMLTableCellElement | null}
 */
export function cellNode(part, { block, row, column, added }) {
  if (added !== undefined) {
    const id = CSS.escape(added);
    return (
      blockIn(part, block)?.querySelector(
        `td[data-added="${id}"][data-column="${column}"]`,
      ) ?? null
    );
  }
  const cells = /** @type {Iterable<HTMLTableCellElement>} */ (
    blockIn(part, block)?.querySelectorAll("td, th") ?? []
  );
  for (const cell of cells) {
    if (cell.dataset.added !== undefined) continue;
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
