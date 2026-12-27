// What a person puts in place of what was read, as the browser holds it (C317).

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addedRows,
  addRow,
  changeRow,
  correctionAt,
  history,
  lookAt,
  merge,
  put,
  removeRow,
  stateOf,
} from "../../src/slm_ocr_app/web/corrections/model.js";

const AT = "2027-01-05T10:12:00Z";
const LATER = "2027-01-05T10:13:00Z";
const CELL = { element: "p1-3", block: 1, row: 4, column: 3 };
const TABLE = { element: "p1-3", block: 1 };

test("a change keeps what was read beside what was put", () => {
  assert.deepEqual(put([], CELL, "964.50", "874.50", AT), [
    { place: CELL, read: "964.50", now: "874.50", at: AT },
  ]);
});

test("a place changed again has one entry, with what was first read", () => {
  const once = put([], CELL, "964.50", "874.50", AT);
  // What is passed as read the second time is what is shown, which is not it.
  const twice = put(once, CELL, "874.50", "847.50", LATER);

  assert.deepEqual(twice, [{ place: CELL, read: "964.50", now: "847.50", at: LATER }]);
  assert.equal(correctionAt(twice, CELL).now, "847.50");
  assert.equal(once[0].now, "874.50", "the entries given are left as they were");
});

test("putting back what was read takes the entry out", () => {
  const once = put([], CELL, "964.50", "874.50", AT);

  assert.deepEqual(put(once, CELL, "874.50", "964.50", LATER), []);
  assert.deepEqual(put([], CELL, "964.50", "964.50", AT), []);
});

test("a place without a row is another place than a cell", () => {
  const both = put(put([], TABLE, "", "Typed.", AT), CELL, "1", "2", AT);

  assert.equal(both.length, 2);
  assert.equal(correctionAt(both, TABLE).now, "Typed.");
});

test("a row is added under an ID of its own, changed and taken out", () => {
  const before = { ...TABLE, before: 4 };
  const one = addRow([], before, ["12 March", "Ink", "18.20"], AT);
  const two = addRow(one.entries, before, ["12 March", "Pens", "2.00"], AT);

  assert.notEqual(one.id, two.id);
  assert.match(two.id, /^[A-Za-z0-9_-]{1,40}$/);
  // Rows before the same one stand in the order of the file.
  assert.deepEqual(
    addedRows(two.entries, "p1-3", 1).map((entry) => entry.now[1]),
    ["Ink", "Pens"],
  );

  const changed = changeRow(two.entries, one.id, ["12 March", "Ink", "18.25"], LATER);
  assert.equal(changed[0].now[2], "18.25");
  assert.equal(changed[0].row_added.id, one.id);
  assert.deepEqual(
    removeRow(changed, one.id).map((entry) => entry.row_added.id),
    [two.id],
  );
});

test("an ID is not used again while the row that has it is there", () => {
  const before = { ...TABLE, before: 4 };
  const one = addRow([], before, ["a"], AT);
  const two = addRow(one.entries, before, ["b"], AT);
  const after = addRow(removeRow(two.entries, one.id), before, ["c"], AT);

  assert.notEqual(after.id, two.id);
});

test("changes are taken back and made again, one at a time", () => {
  const done = history([]);
  const first = put([], CELL, "964.50", "874.50", AT);
  const second = put(first, TABLE, "", "Typed.", AT);
  done.change(first);
  done.change(second);

  assert.deepEqual(done.undo(), first);
  assert.deepEqual(done.undo(), []);
  assert.equal(done.canUndo, false);
  assert.deepEqual(done.redo(), first);
  assert.equal(done.canRedo, true);
  // A new change ends what could be made again.
  done.change(second);
  assert.equal(done.canRedo, false);
  assert.deepEqual(done.entries, second);
  // What changes nothing is no step.
  done.change(second);
  assert.deepEqual(done.undo(), first);
});

const finding = (more) => ({
  id: "f",
  kind: "does_not_add_up",
  page: 1,
  element: "p1-3",
  block: 1,
  rows: [4],
  columns: [3],
  ...more,
});

test("a mark is open until a person has changed its place or left it", () => {
  assert.equal(stateOf(finding(), []), "open");
  assert.equal(stateOf(finding(), put([], CELL, "1", "2", AT)), "changed");
  assert.equal(stateOf(finding(), lookAt([], "f", AT)), "looked_at");
  // A change elsewhere settles nothing here.
  const other = put([], { ...CELL, column: 2 }, "1", "2", AT);
  assert.equal(stateOf(finding(), other), "open");
  assert.equal(stateOf(finding({ columns: undefined }), other), "changed");
  assert.equal(stateOf(finding({ element: "p1-4" }), other), "open");
});

test("a lost row is dealt with by a row added where it was missing", () => {
  const lost = finding({ columns: undefined, missing_above: true, rows: [7, 8] });
  const at = (before) => addRow([], { ...TABLE, before }, ["x"], AT).entries;

  assert.equal(stateOf(lost, at(7)), "changed");
  assert.equal(stateOf(lost, at(5)), "open");
  // Without the word of a row missing above, an added row changes nothing of it.
  assert.equal(stateOf(finding({ columns: undefined, rows: [7] }), at(7)), "open");
});

test("a finding about a part is dealt with by any change of it, a page's by none", () => {
  const part = finding({ block: undefined, rows: undefined, columns: undefined });
  const typed = put([], TABLE, "", "Typed.", AT);

  assert.equal(stateOf(part, typed), "changed");
  assert.equal(stateOf(finding({ element: undefined }), typed), "open");
});

test("a finding is looked at once", () => {
  assert.equal(lookAt(lookAt([], "f", AT), "f", LATER).length, 1);
});

test("what two windows changed is put together, and a clash is said", () => {
  const base = put([], CELL, "964.50", "874.50", AT);
  const mine = put(base, TABLE, "", "Mine.", LATER);
  const theirs = lookAt(base, "f", LATER);

  const together = merge(base, mine, theirs);
  assert.deepEqual(together.clashes, []);
  assert.equal(together.entries.length, 3);

  const both = merge(
    base,
    put(base, CELL, "874.50", "1.00", LATER),
    put(base, CELL, "874.50", "2.00", LATER),
  );
  // The other window's stays, and mine is given back to be asked about.
  assert.equal(correctionAt(both.entries, CELL).now, "2.00");
  assert.deepEqual(
    both.clashes.map((entry) => entry.now),
    ["1.00"],
  );
});

test("what I took out stays out, unless the other window changed it", () => {
  const base = put([], CELL, "964.50", "874.50", AT);

  assert.deepEqual(merge(base, [], base).entries, []);
  const theirs = put(base, CELL, "874.50", "3.00", LATER);
  const kept = merge(base, [], theirs);
  assert.equal(correctionAt(kept.entries, CELL).now, "3.00");
  assert.equal(kept.clashes.length, 1);
});
