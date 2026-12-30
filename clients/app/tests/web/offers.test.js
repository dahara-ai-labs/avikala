// What a person is offered at the place they are at (14.8): "Change it", "Right as
// read", a row, and the way back. No button is offered that would do nothing.

import assert from "node:assert/strict";
import { test } from "node:test";
import { offers } from "../../src/avikala_app/web/corrections/offers.js";
import { home, placeIn } from "../../src/avikala_app/web/table/grid.js";
import { between, chance, madeTable } from "./tables_support.js";

const cells = (rows) =>
  rows.flatMap((texts, row) =>
    texts.map((text, column) => ({ row: row + 1, column: column + 1, text })),
  );
const TABLE = {
  id: "t",
  type: "table",
  status: "succeeded",
  blocks: [
    {
      kind: "table",
      table: {
        rows: 3,
        columns: 2,
        header_rows: 1,
        caption: "Sales",
        cells: cells([
          ["Date", "Paid"],
          ["2 Mar", "1.00"],
          ["3 Mar", "2.00"],
        ]),
      },
    },
  ],
};
const TEXT = {
  id: "p",
  type: "paragraph",
  status: "succeeded",
  blocks: [{ kind: "text", runs: [{ text: "Rent for Mrach" }] }],
};
const FAILED = { id: "x", type: "paragraph", status: "failed", blocks: [] };
const AT = "2027-01-05T10:12:00Z";

const at = (element, more = {}) => ({ element, ...more });
const offered = (chosen, finding, entries = []) =>
  offers({ chosen, finding: finding ?? null, entries, canUndo: false });

test("a cell can be changed, and a row added above it more quietly", () => {
  const found = offered(at(TABLE, { cell: { block: 1, row: 3, column: 2 } }));

  assert.deepEqual(found.change, {
    label: "Change it",
    place: { element: "t", block: 1, row: 3, column: 2 },
    read: "2.00",
    now: "2.00",
  });
  assert.deepEqual(found.row, {
    label: "Add a row above",
    missing: false,
    element: "t",
    block: 1,
    before: 3,
    columns: 2,
  });
  assert.equal(found.right, null);
  assert.equal(found.takeOut, null);
});

test("no row is added above a heading", () => {
  const found = offered(at(TABLE, { cell: { block: 1, row: 1, column: 2 } }));

  assert.equal(found.row, null);
  assert.equal(found.change.read, "Paid");
});

test("a row is missing only where the finding says so", () => {
  const chosen = at(TABLE, { cell: { block: 1, row: 3, column: 1 } });
  const said = { id: "f", kind: "does_not_add_up", rows: [3], missing_above: true };

  assert.equal(offered(chosen, said).row.label, "Add the missing row");
  assert.equal(offered(chosen, said).row.missing, true);
  assert.equal(
    offered(chosen, { ...said, missing_above: undefined }).row.label,
    "Add a row above",
  );
  // Once it is added, it is not missing.
  const changed = { ...said, state: "changed" };
  assert.equal(offered(chosen, changed).row.label, "Add a row above");
});

test("an open mark can be answered with Right as read, and only once", () => {
  const chosen = at(TABLE, { cell: { block: 1, row: 2, column: 2 } });
  const open = { id: "f", kind: "doubtful" };

  assert.equal(offered(chosen, open).right, "Right as read");
  assert.equal(offered(chosen, { ...open, state: "looked_at" }).right, null);
  assert.equal(offered(chosen, { ...open, state: "changed" }).right, null);
  // Nothing is claimed of what could not be judged, so there is nothing to answer.
  const unjudged = { id: "f", kind: "could_not_be_judged" };
  assert.equal(offered(chosen, unjudged).right, null);
});

test("a part that was not read is typed, or left unread", () => {
  const found = offered(at(FAILED), { id: "f", kind: "failed" });

  assert.equal(found.change.label, "Type what it says");
  assert.deepEqual(found.change.place, { element: "x", block: 1 });
  assert.equal(found.change.read, "");
  assert.equal(found.right, "Leave it unread");
});

test("a text is changed as a whole, and put back from what was put", () => {
  const entry = {
    place: { element: "p", block: 1 },
    read: "Rent for Mrach",
    now: "Rent for March",
    at: AT,
  };
  const found = offered(at(TEXT), undefined, [entry]);

  assert.equal(found.change.read, "Rent for Mrach");
  assert.equal(found.change.now, "Rent for March");
  assert.deepEqual(found.putBack, entry);
  assert.equal(offered(at(TEXT)).putBack, null);
});

test("a caption is changed as a text is", () => {
  const found = offered(at(TABLE, { caption: 1 }));

  assert.deepEqual(found.change.place, { element: "t", block: 1 });
  assert.equal(found.change.read, "Sales");
  assert.equal(found.row, null);
});

test("a block of a page read whole is the one that is chosen", () => {
  const whole = {
    id: "w",
    type: "other",
    status: "succeeded",
    whole_page: true,
    blocks: [
      { kind: "text", heading: 1, runs: [{ text: "Head" }], source: "# Head" },
      { kind: "formula", latex: "x^2" },
    ],
  };

  assert.equal(offered(at(whole)).change, null);
  assert.equal(offered(at(whole, { block: 1 })).change.read, "# Head");
  assert.equal(offered(at(whole, { block: 2 })).change.read, "x^2");
});

test("what has nothing to correct offers nothing", () => {
  // A table as a whole is corrected cell by cell.
  assert.equal(offered(at(TABLE)).change, null);
  const figure = { id: "g", type: "figure", status: "succeeded", blocks: [] };
  assert.equal(offered(at(figure)).change, null);
  const waiting = { id: "w", type: "paragraph", status: "waiting", blocks: [] };
  assert.equal(offered(at(waiting)).change, null);
  const none = offered(null, { id: "f", kind: "doubtful" });
  assert.equal(none.change, null);
  assert.equal(none.right, "Right as read");
});

test("an added row is changed or taken out", () => {
  const entry = {
    row_added: { id: "a1", element: "t", block: 1, before: 3 },
    now: ["2 Mar", "0.50"],
    at: AT,
  };
  const chosen = at(TABLE, { cell: { block: 1, row: 3, column: 2, added: "a1" } });
  const found = offered(chosen, undefined, [entry]);

  assert.deepEqual(found.change, {
    label: "Change it",
    added: "a1",
    column: 2,
    place: { element: "t", block: 1 },
    read: "",
    now: "0.50",
  });
  assert.equal(found.takeOut, "a1");
  assert.equal(found.row.ahead, "a1");
});

test("the cell that says what a covered row is offers no change", () => {
  const found = offered(at(TABLE, { cell: { block: 1, row: 3, column: 3 } }));

  assert.equal(found.change, null);
  assert.equal(found.row.before, 3);
});

test("an added row that was taken back is not offered to be taken out", () => {
  const chosen = at(TABLE, { cell: { block: 1, row: 3, column: 2, added: "a1" } });
  const found = offered(chosen, undefined, []);

  assert.equal(found.takeOut, null);
  assert.equal(found.change, null);
});

test("wherever a cell is chosen, what is sent is the name of its cell", () => {
  for (let seed = 1; seed <= 300; seed += 1) {
    const next = chance(seed);
    const table = madeTable(next);
    const element = {
      id: "t",
      type: "table",
      status: "succeeded",
      blocks: [{ kind: "table", table }],
    };
    for (let step = 0; step < 20; step += 1) {
      const row = between(next, 1, table.rows);
      const column = between(next, 1, table.columns);
      const cell = placeIn(table, { block: 1, row, column }, []);
      const found = offered(at(element, { cell }));
      const name = home(table, row, column);
      assert.deepEqual(found.change.place, { element: "t", block: 1, ...name });
      const starts = table.cells.find(
        (one) => one.row === name.row && one.column === name.column,
      );
      assert.equal(found.change.read, starts?.text ?? "", `seed ${seed}`);
      // A row is added above where the person is, which is what is highlighted.
      if (found.row) assert.equal(found.row.before, row, `seed ${seed}`);
    }
  }
});

test("no row is added where merged cells run through every column", () => {
  const table = {
    id: "m",
    type: "table",
    status: "succeeded",
    blocks: [
      {
        kind: "table",
        table: {
          rows: 4,
          columns: 2,
          header_rows: 1,
          cells: [
            { row: 1, column: 1, text: "Item" },
            { row: 2, column: 1, text: "Both", row_span: 3, column_span: 2 },
          ],
        },
      },
    ],
  };
  const cell = { block: 1, row: 2, column: 1 };

  // Above its first row there is room; inside it there is none.
  assert.equal(offered(at(table, { cell })).row.before, 2);
  const inside = { ...cell, via: { row: 3, column: 1 } };
  assert.equal(offered(at(table, { cell: inside })).row, null);
});

test("a row is added below the last row of a table, and below no other", () => {
  const last = offered(at(TABLE, { cell: { block: 1, row: 3, column: 2 } }));
  const other = offered(at(TABLE, { cell: { block: 1, row: 2, column: 2 } }));

  assert.deepEqual(last.below, {
    label: "Add a row below",
    missing: false,
    element: "t",
    block: 1,
    before: 4,
    columns: 2,
  });
  assert.equal(other.below, null);
});

test("a row is added above or below one that was added, next to it", () => {
  const entries = [
    {
      row_added: { id: "r1", element: "t", block: 1, before: 4 },
      now: ["4 Mar", "3.00"],
      at: AT,
    },
  ];
  const chosen = at(TABLE, { cell: { block: 1, row: 4, column: 1, added: "r1" } });
  const found = offered(chosen, undefined, entries);

  const next = { missing: false, element: "t", block: 1, before: 4, columns: 2 };
  assert.deepEqual(found.row, { label: "Add a row above", ...next, ahead: "r1" });
  assert.deepEqual(found.below, { label: "Add a row below", ...next, behind: "r1" });
  // One that was taken out is beside nothing.
  assert.equal(offered(chosen).row, null);
  assert.equal(offered(chosen).below, null);
});
