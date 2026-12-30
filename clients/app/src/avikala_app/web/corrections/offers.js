// What can be done at the place a person is at (14.8): change it, answer its mark,
// add a row or take an added one out, and put back what was read. Nothing is
// offered that would do nothing.

import { cellAt, freeColumns, home } from "../table/grid.js";
import { addedRows, correctionAt } from "./model.js";

/** @typedef {import("../types.js").Element} Element */
/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("../types.js").Place} Place */
/** @typedef {import("./model.js").Entry} Entry */

/**
 * The place a person is at: a part, and in it a block, a cell (of an added row
 * too) or a table's caption.
 *
 * @typedef {object} Chosen
 * @property {Element} element
 * @property {number} [block]
 * @property {number} [caption] The block whose caption is chosen.
 * @property {import("../table/grid.js").Chosen} [cell]
 *
 * @typedef {object} Change
 * @property {string} label
 * @property {Place} place
 * @property {string} read What was read there.
 * @property {string} now What stands there.
 * @property {string} [added] The added row, and the column of it.
 * @property {number} [column]
 *
 * @typedef {object} NewRow
 * @property {string} label
 * @property {boolean} missing Whether a finding says that a row is missing there.
 * @property {string} element
 * @property {number} block
 * @property {number} before
 * @property {number} columns
 * @property {string} [ahead] The added row that the new one stands above.
 * @property {string} [behind] The added row that it stands below.
 *
 * @typedef {object} Offers
 * @property {Change | null} change
 * @property {NewRow | null} row
 * @property {NewRow | null} below A row under the last of the table, or under one
 *   that was added.
 * @property {string | null} right The answer "Right as read", as it is called here.
 * @property {boolean} undo
 * @property {boolean} redo
 * @property {string | null} takeOut The added row that can be taken out.
 * @property {import("../types.js").Correction | null} putBack
 *
 * @typedef {object} Mark The finding at hand, with where a person has left it.
 * @property {string} id
 * @property {string} kind
 * @property {string} [state]
 * @property {number[]} [rows]
 * @property {boolean} [missing_above]
 */

/** @param {import("../types.js").TextBlock} block */
const source = (block) =>
  block.source ??
  block.runs.map((run) => ("math" in run ? `$${run.math}$` : run.text)).join("");

/** What was read at a block, in its source form; `null` where there is nothing to
 * correct as a whole. @param {Element} element @param {number} number */
export function readAt(element, number) {
  if (!element.blocks.length)
    return element.status === "failed" && number === 1 ? "" : null;
  const block = element.blocks[number - 1];
  if (!block) return null;
  if (block.kind === "text") return source(block);
  if (block.kind === "formula") return block.latex;
  return block.kind === "table" ? null : block.text;
}

/** @param {Table} table @param {number} row @param {number} column */
export const cellRead = (table, row, column) => cellAt(table, row, column)?.text ?? "";

/** @param {Entry[]} entries @param {string} label @param {Place} place
 * @param {string} read */
function change(entries, label, place, read) {
  return { label, place, read, now: correctionAt(entries, place)?.now ?? read };
}

/** @param {Chosen} chosen @param {Entry[]} entries @returns {Change | null} */
function changeAt({ element, block, caption, cell }, entries) {
  if (element.status === "waiting") return null;
  const id = element.id;
  if (caption !== undefined) {
    const found = element.blocks[caption - 1];
    if (found?.kind !== "table" || !found.table.caption) return null;
    const place = { element: id, block: caption };
    return change(entries, "Change it", place, found.table.caption);
  }
  if (cell?.added !== undefined) {
    const row = addedRows(entries, id, cell.block).find(
      (one) => one.row_added.id === cell.added,
    );
    if (!row) return null;
    return {
      label: "Change it",
      added: cell.added,
      column: cell.column,
      place: { element: id, block: cell.block },
      read: "",
      now: row.now[cell.column - 1] ?? "",
    };
  }
  if (cell) {
    const found = element.blocks[cell.block - 1];
    // After the last column stands only what says of a row that cells from above
    // fill what it is.
    if (found?.kind !== "table" || cell.column > found.table.columns) return null;
    const { row, column } = home(found.table, cell.row, cell.column);
    const place = { element: id, block: cell.block, row, column };
    return change(entries, "Change it", place, cellRead(found.table, row, column));
  }
  // A part of one block is that block; of more, the one that is chosen.
  const number = block ?? (element.blocks.length > 1 ? 0 : 1);
  const read = readAt(element, number);
  if (read === null) return null;
  const label = element.status === "failed" ? "Type what it says" : "Change it";
  return change(entries, label, { element: id, block: number }, read);
}

/** @param {Chosen} chosen @param {Mark | null} finding @param {Entry[]} entries
 * @returns {{ row: NewRow | null, below: NewRow | null }} */
function rowsAt({ element, cell }, finding, entries) {
  const none = { row: null, below: null };
  if (!cell) return none;
  const found = element.blocks[cell.block - 1];
  if (found?.kind !== "table") return none;
  const { header_rows: heads, columns, rows } = found.table;
  const made = (
    /** @type {string} */ label,
    /** @type {number} */ before,
    missing = false,
  ) => ({ label, missing, element: element.id, block: cell.block, before, columns });
  if (cell.added !== undefined) {
    const beside = addedRows(entries, element.id, cell.block).find(
      (one) => one.row_added.id === cell.added,
    );
    if (!beside) return none;
    const { before } = beside.row_added;
    return {
      row: { ...made("Add a row above", before), ahead: cell.added },
      below: { ...made("Add a row below", before), behind: cell.added },
    };
  }
  const missing = Boolean(finding?.missing_above && !finding.state);
  // In a cell over several rows, the row the person is in.
  const { row } = cell.via ?? cell;
  const before = missing ? Math.min(...(finding?.rows ?? [row])) : row;
  const label = missing ? "Add the missing row" : "Add a row above";
  // Where merged cells run through every column, a new row would have no cell.
  const above =
    before > heads && freeColumns(found.table, before).length
      ? made(label, before, missing)
      : null;
  const span = cell.via ? 1 : (cellAt(found.table, row, cell.column)?.row_span ?? 1);
  const last = row + span - 1 >= rows && rows >= heads;
  return { row: above, below: last ? made("Add a row below", rows + 1) : null };
}

/** What "Right as read" is called for a mark that is open, or nothing.
 * @param {Mark | null} finding */
function answerOf(finding) {
  if (!finding || finding.state || finding.kind === "could_not_be_judged") return null;
  return finding.kind === "failed" ? "Leave it unread" : "Right as read";
}

/**
 * @param {object} at
 * @param {Chosen | null} at.chosen
 * @param {Mark | null} at.finding The mark at hand.
 * @param {Entry[]} at.entries
 * @param {boolean} at.canUndo
 * @param {boolean} [at.canRedo]
 * @returns {Offers}
 */
export function offers({ chosen, finding, entries, canUndo, canRedo = false }) {
  const made = chosen ? changeAt(chosen, entries) : null;
  return {
    change: made,
    ...(chosen ? rowsAt(chosen, finding, entries) : { row: null, below: null }),
    right: answerOf(finding),
    undo: canUndo,
    redo: canRedo,
    // A row that was taken back is still what is chosen, and cannot be taken out.
    takeOut: made?.added ?? null,
    putBack:
      made && made.added === undefined
        ? (correctionAt(entries, made.place) ?? null)
        : null,
  };
}
