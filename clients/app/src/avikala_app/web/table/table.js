// A table as a real table (C310): its caption, its header cells and spans, the
// figures to the right, a place that nothing was read for shown as one, and one
// cell that can be chosen by pointer and by arrow keys.
//
// A cell is found by its block and its row and column (`cellNode`, `rowNode`), for
// the marks and corrections that are put there. Those are the row and column where
// it starts in what was read, whatever of the table is shown (`placeIn` of
// grid.js). A row that a person added stands before the row it names, and the rows
// that were read keep their numbers.

import { changed, field } from "../corrections/editor.js";
import { KINDS, WORDS } from "../marks/model.js";
import { sign } from "../signs.js";
import { LIMITS, told } from "../text/limits.js";
import { marked, markedUpTo } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import {
  columnName,
  covering,
  figureColumns,
  figureText,
  freeColumns,
  isFigure,
  layout,
  MOST_PLACES,
  spoken,
  stepped,
  windowed,
} from "./grid.js";

/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("./grid.js").At} At */
/** @typedef {import("./grid.js").Place} Place */
/** @typedef {import("./grid.js").Row} Row */

/** @typedef {At & { added?: string, via?: At }} Spot A place of the table, or of a
 * row added to it. In a cell that covers several places, `via` is where the arrows
 * are.
 *
 * @typedef {object} Changes What a person changed in this table (14.8).
 * @property {Map<string, import("../types.js").Correction>} cells By "row,column".
 * @property {import("../types.js").RowAdded[]} rows Added, in the file's order.
 * @property {import("../types.js").Correction} [caption]
 * @property {boolean} checked Whether its cells and rows were checked again.
 *
 * @typedef {import("../corrections/editor.js").Editing & { cell?: Spot,
 *   caption?: boolean, row?: { before: number, missing: boolean, ahead?: string,
 *   behind?: string } }} TableEditing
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
 * @property {{ after: number, kind: ShownKind }[]} columns Where a column may be
 *   missing: after the one named, 0 before the first.
 */

/** The more pressing of two meanings. @param {ShownKind | undefined} held
 * @param {ShownKind} next */
const pressing = (held, next) =>
  held && KINDS.indexOf(held) <= KINDS.indexOf(next) ? held : next;

/** The places of these rows, each by its own row and column. @param {Row[]} rows */
const drawnPlaces = (rows) =>
  new Map(
    rows.flatMap((row) =>
      row.places.map((place) => [`${place.row},${place.column}`, place]),
    ),
  );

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
  const places = drawnPlaces(rows);
  const missed = new Set();
  for (const { row, column, kind } of marks?.cells ?? []) {
    const covered = drawn.has(row) ? covering(all, row, column) : undefined;
    const place = covered && places.get(`${covered.row},${covered.column}`);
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
    const starting = (drawn.get(row)?.places ?? []).filter(
      (place) => place.row === row,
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
  if (!place.parts) return markedUpTo(place.text, LIMITS.cell);
  const { pieces, left } = spoken(place.parts, LIMITS.cell);
  const away = (/** @type {string} */ said) => html`<span class="away">${said}</span>`;
  // Only what there is: an empty place in a list costs the page a node, of which
  // it has a budget (C321).
  const drawn = [];
  for (const { text, position, struck, before, after } of pieces) {
    const shown = marked(text);
    const set =
      position === "raised"
        ? html`<sup>${shown}</sup>`
        : position === "lowered"
          ? html`<sub>${shown}</sub>`
          : shown;
    if (before) drawn.push(away(before));
    drawn.push(struck ? html`<s>${set}</s>` : set);
    if (after) drawn.push(away(after));
  }
  if (left)
    drawn.push(
      html`<span class="cut-mark"> … cut: ${told(left)} more characters</span>`,
    );
  return drawn;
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
  const read = choosing.cell && chosenAdded === undefined ? choosing.cell : null;
  const found = read ? covering(held, read.row, read.column) : undefined;
  const current = found && drawnPlaces(rows).get(`${found.row},${found.column}`);
  // The one cell that Tab reaches; an added one, where that is chosen.
  const onAdded =
    chosenAdded !== undefined &&
    (changes?.rows ?? []).some((entry) => entry.row_added.id === chosenAdded);
  const stop = choosing.stop && !onAdded ? (current ?? rows[0]?.places[0]) : undefined;
  // Where rows stand that were not read: before these rows.
  const befores = (changes?.rows ?? []).map((entry) => entry.row_added.before);
  if (editing?.row) befores.push(editing.row.before);
  const shown = new Set(rows.map((row) => row.number));
  /** The rows added inside a cell that spans rows, as it is drawn, which it
   * covers too. @param {Place} place */
  const inside = (place) =>
    befores.filter(
      (before) =>
        before > (place.start ?? place.row) &&
        before < place.row + place.rowSpan &&
        shown.has(before),
    ).length;

  /** On which side of a place a column may be missing, if on either.
   * @param {Place} place */
  const gapAt = (place) => {
    for (const { after, kind } of choosing.marks?.columns ?? []) {
      if (place.column === after + 1) return { side: "before", kind };
      const last = place.column + place.columnSpan - 1;
      if (after >= table.columns && last === table.columns)
        return { side: "after", kind };
    }
    return undefined;
  };

  /** @param {Place} place */
  const classes = (place) =>
    [
      figures.has(place.column + place.columnSpan - 1) &&
      (place.header || !place.text || isFigure(figureText(place)))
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
      gapAt(place) ? `gap-${gapAt(place)?.side}` : "",
    ]
      .filter(Boolean)
      .join(" ");

  /** @param {Place} place */
  const cell = (place) => {
    const spans = (place.drawn ?? place.rowSpan) + inside(place);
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
    const gap = gapAt(place);
    // What is said before the cell's words, where anything is: of most, nothing.
    const first = [];
    // Said once, at the top of the two columns it stands between.
    if (gap && place.row === rows[0]?.number)
      first.push(
        html`<span class="away">A column may be missing ${gap.side} this one. </span>`,
      );
    if (marked) first.push(said(marked));
    else if (row)
      first.push(said(/** @type {ShownKind} */ (marks.lines.get(place.row))));
    const inner =
      typing && editing
        ? field(
            editing,
            0,
            `What the page says, row ${place.row}, ${heading(place.column)}`,
          )
        : change
          ? changed(change.read, change.now, changes?.checked)
          : first.length
            ? [...first, words(place)]
            : words(place);
    // A header cell with no words names nothing, and is read as any cell.
    // A heading that was changed is read over its column as it was put.
    const short = change?.now || nothing;
    return place.header && place.text
      ? html`<th class=${classes(place)} dir="auto" scope=${place.scope ?? nothing}
          abbr=${short}
          rowspan=${rowspan} colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}
          data-from=${place.start ?? nothing} data-gap=${gap?.kind ?? nothing}
          data-kind=${kind ?? nothing}>${inner}</th>`
      : html`<td class=${classes(place)} dir="auto" rowspan=${rowspan}
          colspan=${colspan} tabindex=${tab} aria-current=${chosen}
          data-row=${place.row} data-column=${place.column}
          data-from=${place.start ?? nothing} data-gap=${gap?.kind ?? nothing}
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
      chosenAdded === undefined &&
      (choosing.cell?.via ?? choosing.cell)?.row === row.number
        ? "current-row"
        : "",
      marks.gaps.has(row.number) ? "gap" : "",
      row.closes ? "head-end" : "",
    ].filter(Boolean);
    return html`<tr class=${named.join(" ")}
      data-kind=${marks.lines.get(row.number) ?? nothing}
      data-row=${row.number}>${row.places.map(cell)}${note(row.number)}</tr>`;
  };

  /** What a column is headed, as a heading that was changed says it now.
   * @param {number} column */
  const heading = (column) =>
    columnName(
      table,
      column,
      (cell) => changes?.cells.get(`${cell.row},${cell.column}`)?.now ?? cell.text,
    ) || `column ${column}`;

  /**
   * The cells of a row added before `before`: one in each column but those of a
   * cell that runs through it from above. A table shown in part may not draw that
   * cell above the new row, and then its column is left empty in it.
   *
   * @param {number} before
   * @returns {{ column: number, filler: boolean }[]}
   */
  const columnsAt = (before) => {
    const free = new Set(freeColumns(table, before));
    return Array.from({ length: table.columns }, (_, at) => at + 1)
      .filter((column) => {
        // Not where a cell drawn above reaches into the new row.
        const above = free.has(column) ? undefined : covering(rows, before, column);
        return !above || (above.start ?? above.row) >= before;
      })
      .map((column) => ({ column, filler: !free.has(column) }));
  };
  const empty = html`<td class="carried" aria-hidden="true"></td>`;

  /** @param {import("../types.js").RowAdded} entry */
  const addedLine = (entry) => {
    const { id, before } = entry.row_added;
    const at = columnsAt(before);
    const first = at.find((one) => !one.filler)?.column;
    return html`<tr class="added" data-added=${id} data-kind="corrected">${at.map(
      ({ column, filler }) => {
        if (filler) return empty;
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
          tabindex=${choosing.stop && chosen ? "0" : "-1"}
          aria-current=${chosen ? "true" : nothing} data-row=${before}
          data-column=${column} data-added=${id}>${
            typing && editing
              ? field(editing, 0, `What the page says, new row, ${heading(column)}`)
              : [
                  column === first
                    ? html`${sign("corrected")}<span class="away">${
                        changes?.checked
                          ? "Added by you. Checked again with its table. "
                          : "Added by you. Not checked since you changed it. "
                      }</span>`
                    : nothing,
                  markedUpTo(text, LIMITS.cell),
                ]
          }</td>`;
      },
    )}</tr>`;
  };

  const newLine = () => {
    const added = editing?.row;
    if (!editing || !added) return nothing;
    const what = added.missing ? "Missing row" : "New row";
    return html`<tr class="added editing" data-kind="corrected">${columnsAt(
      added.before,
    ).map(({ column, filler }) =>
      filler
        ? empty
        : html`<td class=${figures.has(column) ? "figures" : ""}>${field(
            editing,
            column - 1,
            `${what}, ${heading(column)}`,
          )}</td>`,
    )}</tr>`;
  };

  /** The rows added before `number`, with the one that is being typed where it
   * will stand: beside the added row it was asked for next to, else last.
   * @param {number} number */
  const addedAt = (number) => {
    const added = (changes?.rows ?? []).filter(
      (entry) => entry.row_added.before === number,
    );
    const lines = /** @type {unknown[]} */ (added.map(addedLine));
    const typed = editing?.row;
    if (typed?.before !== number) return lines;
    const beside = added.findIndex(
      (entry) => entry.row_added.id === (typed.ahead ?? typed.behind),
    );
    const at = beside < 0 ? lines.length : beside + (typed.behind ? 1 : 0);
    lines.splice(at, 0, newLine());
    return lines;
  };

  /** A row with those added before it. @param {Row} row */
  const lines = (row) =>
    befores.length ? [...addedAt(row.number), line(row)] : line(row);

  /** Those added after the last row. */
  const after = () => {
    const last = table.rows + 1;
    if (!befores.includes(last) || rows.at(-1)?.number !== table.rows) return nothing;
    return addedAt(last);
  };

  /** The rows added that are drawn, in order, with the columns of their cells. */
  const drawnAdded = () => {
    const last = rows.at(-1)?.number === table.rows ? [table.rows + 1] : [];
    return [...rows.map((row) => row.number), ...last].flatMap((number) =>
      (changes?.rows ?? [])
        .filter((entry) => entry.row_added.before === number)
        .map((entry) => ({
          id: entry.row_added.id,
          before: number,
          columns: columnsAt(number)
            .filter((one) => !one.filler)
            .map((one) => one.column),
        })),
    );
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
  /** The place that pressing a cell asks for. Of a cell that begins above the rows
   * that are shown, it is in the first of them: that is the row the person is in.
   * @param {HTMLTableCellElement} node */
  const askedOf = (node) =>
    node.dataset.from
      ? { row: Number(node.dataset.from), column: Number(node.dataset.column) }
      : startOf(node);

  const click = (/** @type {MouseEvent} */ event) => {
    const node = aimed(event);
    if (!node?.dataset.column) return;
    event.stopPropagation();
    choosing.choose(askedOf(node), "click");
  };

  const keydown = (/** @type {KeyboardEvent} */ event) => {
    const node = aimed(event);
    if (!node || event.altKey) return;
    // With Control or Command, only Home and End are the table's: the arrows are
    // the browser's, such as for going back.
    const whole = event.ctrlKey || event.metaKey;
    if (whole && event.key !== "Home" && event.key !== "End") return;
    const at = startOf(node);
    // Where the arrows are in the grid: the chosen place, if this is its cell, and
    // else where the cell starts.
    const held = choosing.cell;
    const here = /** @type {Spot} */ (
      held &&
      held.added === at.added &&
      held.row === at.row &&
      held.column === at.column
        ? (held.via ?? held)
        : askedOf(node)
    );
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
        here.added === undefined && here.column > table.columns && down
          ? covering(rows, here.row + down, table.columns) && {
              row: here.row + down,
              column: table.columns,
            }
          : stepped(rows, drawnAdded(), here, key, whole);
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
        ${head.length ? html`<thead>${head.map(lines)}</thead>` : nothing}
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

/** The last row, of those that were read, that a drawn cell reaches: the rows
 * added inside it are none of them. @param {HTMLTableCellElement} cell */
function lastRowOf(cell) {
  let line = cell.parentElement;
  let last = Number(cell.dataset.row);
  for (let down = 1; down < cell.rowSpan && line?.nextElementSibling; down += 1) {
    line = /** @type {HTMLElement} */ (line.nextElementSibling);
    last = Number(/** @type {HTMLElement} */ (line).dataset.row ?? last);
  }
  return last;
}

/**
 * The cell of a part's block that covers a row and column, or null.
 *
 * @param {Element} part
 * @param {{ block: number, row: number, column: number, added?: string }} place
 * @returns {HTMLTableCellElement | null}
 */
export function cellNode(part, { block, row, column, added }) {
  const found = blockIn(part, block);
  if (added !== undefined) {
    const id = CSS.escape(added);
    return (
      found?.querySelector(`td[data-added="${id}"][data-column="${column}"]`) ?? null
    );
  }
  // By the name of the place, which a chosen cell has; else by what covers it.
  const place = `[data-row="${row}"][data-column="${column}"]`;
  const named = found?.querySelector(`:is(td, th)${place}:not([data-added])`);
  if (named) return /** @type {HTMLTableCellElement} */ (named);
  const cells = /** @type {Iterable<HTMLTableCellElement>} */ (
    found?.querySelectorAll("td[data-row], th[data-row]") ?? []
  );
  for (const cell of cells) {
    if (cell.dataset.added !== undefined) continue;
    const [down, across] = [Number(cell.dataset.row), Number(cell.dataset.column)];
    if (down <= row && row <= lastRowOf(cell)) {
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
