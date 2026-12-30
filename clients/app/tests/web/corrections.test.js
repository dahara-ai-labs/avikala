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
} from "../../src/avikala_app/web/corrections/model.js";
import { between, chance } from "./tables_support.js";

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
    both.clashes.map((clash) => clash.entry.now),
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

test("rows added in two windows that knew nothing of each other are both kept", () => {
  const before = { ...TABLE, before: 4 };
  const ids = new Set(
    Array.from({ length: 500 }, () => addRow([], before, ["x"], AT).id),
  );
  assert.equal(ids.size, 500);

  const mine = addRow([], before, ["one"], AT).entries;
  const theirs = addRow([], { ...before, before: 2 }, ["two"], AT).entries;
  const together = merge([], mine, theirs);

  assert.deepEqual(together.clashes, []);
  assert.deepEqual(
    together.entries.map((entry) => entry.now[0]),
    ["two", "one"],
  );
});

test("only a row added there, or a word, answers a row that is missing", () => {
  const lost = finding({ columns: undefined, missing_above: true, rows: [7] });
  const reworded = put([], { ...CELL, row: 7, column: 2 }, "1", "2", AT);

  assert.equal(stateOf(lost, reworded), "open");
  assert.equal(stateOf(lost, lookAt(reworded, "f", AT)), "looked_at");
  const added = addRow(reworded, { ...TABLE, before: 7 }, ["x"], AT).entries;
  assert.equal(stateOf(lost, added), "changed");
});

test("a mark that names several places is answered when all of them are changed", () => {
  const two = finding({ rows: [4, 5] });
  const first = put([], CELL, "1", "2", AT);

  assert.equal(stateOf(two, first), "open");
  assert.equal(stateOf(two, put(first, { ...CELL, row: 5 }, "1", "2", AT)), "changed");
  const wide = finding({ columns: [2, 3] });
  assert.equal(stateOf(wide, first), "open");
  assert.equal(
    stateOf(wide, put(first, { ...CELL, column: 2 }, "1", "2", AT)),
    "changed",
  );
});

test("a place that a cell covers is changed where the cell is", () => {
  const spanning = () => ({
    rows: 9,
    columns: 3,
    header_rows: 1,
    cells: [{ row: 2, column: 3, text: "a", row_span: 6 }],
  });
  const at = put([], { ...CELL, row: 2 }, "a", "b", AT);

  assert.equal(stateOf(finding(), at, spanning), "changed");
  assert.equal(stateOf(finding({ columns: undefined }), at, spanning), "changed");
});

test("nothing answers what could not be judged, as nothing is claimed of it", () => {
  const unjudged = finding({ kind: "could_not_be_judged" });
  const changed = put([], CELL, "1", "2", AT);

  assert.equal(stateOf(unjudged, changed), "open");
  assert.equal(stateOf(unjudged, lookAt([], "f", AT)), "open");
});

test("a mark on a table as a whole is not answered by one of its cells", () => {
  const whole = finding({ rows: undefined, columns: undefined, kind: "doubtful" });
  const table = () => ({ rows: 9, columns: 3, header_rows: 1, cells: [] });
  const cell = put([], CELL, "1", "2", AT);
  const caption = put([], TABLE, "Sales", "Sale", AT);

  assert.equal(stateOf(whole, cell, table), "open");
  assert.equal(stateOf(whole, caption, table), "open");
  assert.equal(stateOf(whole, lookAt(caption, "f", AT), table), "looked_at");
  // On a text, a change of it is a change of what the mark is on.
  assert.equal(
    stateOf(whole, caption, () => undefined),
    "changed",
  );
});

test("a mark is changed only where all that it names was, whatever was changed", () => {
  const next = chance(7);
  const table = () => ({ rows: 4, columns: 3, header_rows: 0, cells: [] });
  const some = (most) =>
    next() < 0.3
      ? undefined
      : [
          ...new Set(
            Array.from({ length: between(next, 1, 2) }, () => between(next, 1, most)),
          ),
        ];
  for (let round = 0; round < 3000; round += 1) {
    const found = finding({
      rows: some(4),
      columns: some(3),
      missing_above: next() < 0.2 ? true : undefined,
    });
    let entries = [];
    for (let at = between(next, 0, 6); at > 0; at -= 1) {
      const place = { ...CELL, row: between(next, 1, 4), column: between(next, 1, 3) };
      if (next() < 0.2)
        entries = addRow(entries, { ...TABLE, before: place.row }, ["x"], AT).entries;
      else entries = put(entries, place, "1", "2", AT);
    }
    if (stateOf(found, entries, table) !== "changed") continue;
    const cells = entries.filter((entry) => "place" in entry);
    const said = `round ${round}`;
    if (found.missing_above && found.rows) {
      const before = Math.min(...found.rows);
      assert.ok(
        entries.some((entry) => entry.row_added?.before === before),
        said,
      );
      continue;
    }
    assert.ok(found.rows || found.columns, said);
    for (const row of found.rows ?? [null]) {
      for (const column of found.columns ?? [null]) {
        assert.ok(
          cells.some(
            ({ place }) =>
              (row === null || place.row === row) &&
              (column === null || place.column === column),
          ),
          said,
        );
      }
    }
  }
});

test("undo after putting two windows together takes back only what was done here", () => {
  const one = put([], CELL, "964.50", "874.50", AT);
  const two = put(one, TABLE, "", "Mine.", LATER);
  const done = history([]);
  done.change(one);
  done.change(two);
  const theirs = put([], { ...CELL, row: 5 }, "3", "4", LATER);

  // What the other window saved is put into every step.
  done.change(merge([], two, theirs).entries);
  done.rebase((step) => merge([], step, theirs).entries);

  const texts = () => done.entries.map((entry) => entry.now).sort();
  done.undo();
  assert.deepEqual(texts(), ["4", "874.50"]);
  done.undo();
  assert.deepEqual(texts(), ["4"]);
  assert.equal(done.canUndo, false);
});

test("a row is added next to an added one, on the side that is asked for", () => {
  const place = { ...TABLE, before: 4 };
  const names = (entries) => entries.map((entry) => entry.now?.[0]);
  const one = addRow([], place, ["b"], AT);
  const two = addRow(one.entries, place, ["d"], AT);

  const ahead = addRow(two.entries, place, ["a"], AT, { ahead: one.id });
  const between = addRow(ahead.entries, place, ["c"], AT, { behind: one.id });

  assert.deepEqual(names(between.entries), ["a", "b", "c", "d"]);
  assert.equal(between.entries[2].row_added.ahead, undefined);
  assert.equal(between.entries[2].row_added.behind, undefined);
});

test("a row added here keeps its side where another window saved meanwhile", () => {
  const place = { ...TABLE, before: 4 };
  const base = addRow([], place, ["b"], AT);
  const mine = addRow(base.entries, place, ["a"], AT, { ahead: base.id }).entries;
  const theirs = addRow(base.entries, place, ["c"], AT).entries;

  const { entries } = merge(base.entries, mine, theirs);

  assert.deepEqual(
    entries.map((entry) => entry.now[0]),
    ["a", "b", "c"],
  );
});
