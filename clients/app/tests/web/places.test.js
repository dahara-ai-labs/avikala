// One place (14.8): a cell has one name, the row and column where it starts in what
// was read, whatever of the table is shown, whatever it covers and whatever rows
// were added. Held over many tables made by chance, and by random moves.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  cellAt,
  covering,
  freeColumns,
  home,
  layout,
  move,
  placeIn,
  windowed,
} from "../../src/avikala_app/web/table/grid.js";
import { between, chance, madeTable } from "./tables_support.js";

const SEEDS = Array.from({ length: 400 }, (_, at) => at + 1);
const KEYS = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"];

const covers = (cell, row, column) =>
  cell.row <= row &&
  row < cell.row + (cell.row_span ?? 1) &&
  cell.column <= column &&
  column < cell.column + (cell.column_span ?? 1);

/** A table in full, or the part of it that "One at a time" draws. */
function drawn(table, next) {
  const { rows } = layout(table, Number.MAX_SAFE_INTEGER);
  if (next() < 0.5) return rows;
  const first = table.header_rows + 1;
  const from = between(next, first, Math.max(first, table.rows));
  return windowed(rows, table.header_rows, { from, to: from + 2 });
}

test("every place of a table is named by where its cell starts", () => {
  for (const seed of SEEDS) {
    const table = madeTable(chance(seed));
    for (let row = 1; row <= table.rows; row += 1) {
      for (let column = 1; column <= table.columns; column += 1) {
        const at = home(table, row, column);
        const found = table.cells.find((cell) => covers(cell, row, column));
        assert.deepEqual(
          at,
          found ? { row: found.row, column: found.column } : { row, column },
          `seed ${seed} at ${row},${column}`,
        );
        assert.equal(cellAt(table, row, column), found);
        // A name is its own name.
        assert.deepEqual(home(table, at.row, at.column), at);
      }
    }
  }
});

test("a table shown in part keeps each cell its own row, and finds it", () => {
  for (const seed of SEEDS) {
    const next = chance(seed);
    const table = madeTable(next);
    const rows = drawn(table, next);
    const numbers = rows.map((row) => row.number);
    const places = rows.flatMap((row) => row.places);
    for (const place of places) {
      if (place.absent) continue;
      assert.ok(cellAt(table, place.row, place.column), `seed ${seed}`);
      assert.deepEqual(home(table, place.row, place.column), {
        row: place.row,
        column: place.column,
      });
    }
    for (const number of numbers) {
      for (let column = 1; column <= table.columns; column += 1) {
        const found = covering(rows, number, column);
        assert.deepEqual(
          found && { row: found.row, column: found.column },
          home(table, number, column),
          `seed ${seed} at ${number},${column} of ${numbers}`,
        );
      }
    }
  }
});

/** What a browser would draw: which of a row's columns each shown row holds. */
function grid(rows) {
  const taken = new Set();
  return rows.map((row, at) => {
    const own = [];
    for (const place of row.places) {
      let column = 1;
      while (taken.has(`${at} ${column}`)) column += 1;
      own.push([column, place.column]);
      for (let down = 0; down < (place.drawn ?? place.rowSpan); down += 1)
        for (let across = 0; across < place.columnSpan; across += 1)
          taken.add(`${at + down} ${column + across}`);
    }
    return own;
  });
}

test("a cell shown in part stands in its own column, over the rows it covers", () => {
  for (const seed of SEEDS) {
    const next = chance(seed);
    const table = madeTable(next);
    const rows = drawn(table, next);
    for (const [at, own] of grid(rows).entries()) {
      for (const [stands, column] of own)
        assert.equal(stands, column, `seed ${seed}, row ${rows[at].number}`);
    }
  }
});

test("any run of arrow keys stays on places that are shown", () => {
  for (const seed of SEEDS) {
    const next = chance(seed);
    const table = madeTable(next);
    const rows = drawn(table, next);
    const numbers = new Set(rows.map((row) => row.number));
    let chosen = placeIn(table, { block: 1, row: rows[0].number, column: 1 }, []);
    for (let step = 0; step < 30; step += 1) {
      const key = KEYS[between(next, 0, KEYS.length - 1)];
      const to = move(rows, chosen.via ?? chosen, key, next() < 0.1);
      assert.ok(to, key);
      assert.ok(numbers.has(to.row) || covering(rows, to.row, to.column), key);
      chosen = placeIn(table, { block: 1, ...to }, []);
      assert.deepEqual(home(table, chosen.row, chosen.column), {
        row: chosen.row,
        column: chosen.column,
      });
      // The cell that is named is one of those drawn.
      const here = covering(
        rows,
        (chosen.via ?? chosen).row,
        (chosen.via ?? chosen).column,
      );
      assert.equal(here?.row, chosen.row, `seed ${seed} ${key}`);
      assert.equal(here?.column, chosen.column, `seed ${seed} ${key}`);
    }
  }
});

test("down and up lead to the next shown row, past what one cell covers", () => {
  const table = {
    rows: 14,
    columns: 2,
    header_rows: 1,
    cells: [
      { row: 1, column: 1, text: "Group", header: true },
      { row: 1, column: 2, text: "Amount", header: true },
      { row: 2, column: 1, text: "Housing", row_span: 12 },
      ...Array.from({ length: 13 }, (_, at) => ({
        row: at + 2,
        column: 2,
        text: `${at + 2}.00`,
      })),
    ],
  };
  const rows = windowed(layout(table).rows, 1, { from: 9, to: 11 });

  assert.deepEqual(move(rows, { row: 9, column: 2 }, "ArrowUp"), { row: 1, column: 2 });
  assert.deepEqual(move(rows, { row: 9, column: 2 }, "ArrowDown"), {
    row: 10,
    column: 2,
  });
  // From the cell that began above the part, by its own name.
  assert.deepEqual(move(rows, { row: 2, column: 1 }, "ArrowRight"), {
    row: 9,
    column: 2,
  });
  assert.deepEqual(move(rows, { row: 2, column: 1 }, "ArrowUp"), { row: 1, column: 1 });
});

test("an added row is named by its own cells, and one taken out by where it stood", () => {
  const table = {
    rows: 3,
    columns: 2,
    header_rows: 1,
    cells: [
      { row: 1, column: 1, text: "Group", header: true },
      { row: 1, column: 2, text: "Item", header: true },
      { row: 2, column: 1, text: "Housing", row_span: 2 },
      { row: 2, column: 2, text: "a" },
      { row: 3, column: 2, text: "b" },
    ],
  };
  const added = [{ id: "r1", before: 3 }];
  const chosen = { block: 1, row: 3, column: 1, added: "r1" };

  assert.deepEqual(freeColumns(table, 3), [2]);
  assert.deepEqual(freeColumns(table, 4), [1, 2]);
  // The first column of the new row is a cell's from above: it has none there.
  assert.deepEqual(placeIn(table, chosen, added), {
    block: 1,
    row: 3,
    column: 2,
    added: "r1",
  });
  // Taken out, what was chosen is the row it stood before.
  assert.deepEqual(placeIn(table, { ...chosen, column: 2 }, []), {
    block: 1,
    row: 3,
    column: 2,
  });
});

test("free columns are those the server takes a text in", () => {
  for (const seed of SEEDS) {
    const table = madeTable(chance(seed));
    for (let before = table.header_rows + 1; before <= table.rows + 1; before += 1) {
      const through = new Set(
        table.cells
          .filter((c) => c.row_span && c.row < before && before < c.row + c.row_span)
          .flatMap((c) =>
            Array.from({ length: c.column_span ?? 1 }, (_, at) => c.column + at),
          ),
      );
      assert.deepEqual(
        freeColumns(table, before),
        Array.from({ length: table.columns }, (_, at) => at + 1).filter(
          (column) => !through.has(column),
        ),
      );
    }
  }
});
