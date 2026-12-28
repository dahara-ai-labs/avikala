// A table's grid as the browser draws it: each row's places in order, the figures
// that stand to the right, the cut of a very large table, and the cell that an
// arrow key leads to.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  columnName,
  covering,
  figureColumns,
  figureText,
  freeColumns,
  isFigure,
  layout,
  move,
  spoken,
  stepped,
  windowed,
} from "../../src/avikala_app/web/table/grid.js";
import { between, chance, madeTable } from "./tables_support.js";

/** @param {number} row @param {number} column @param {string} text */
const cell = (row, column, text, more = {}) => ({ row, column, text, ...more });

const TABLE = {
  rows: 3,
  columns: 3,
  header_rows: 1,
  cells: [
    cell(1, 1, "Item", { header: true }),
    cell(1, 2, "Count", { header: true, column_span: 2 }),
    cell(2, 1, "Crates", { header: true, row_span: 2 }),
    cell(2, 2, "3"),
    cell(3, 2, "4"),
  ],
};

/** Each row as `column:text`, a place that nothing was read for as `column:-`. */
const said = (rows) =>
  rows.map((row) =>
    row.places.map((place) => `${place.column}:${place.absent ? "-" : place.text}`),
  );

test("each row holds its cells, and a place that nothing was read for", () => {
  const { rows, cut } = layout(TABLE);

  assert.deepEqual(said(rows), [
    ["1:Item", "2:Count"],
    ["1:Crates", "2:3", "3:-"],
    ["2:4", "3:-"],
  ]);
  assert.equal(cut, 0);
});

test("a header cell is scoped by where it is and what it covers", () => {
  const { rows } = layout(TABLE);

  assert.deepEqual(
    rows.map((row) => row.places.filter((p) => p.header).map((p) => p.scope)),
    [["col", "colgroup"], ["rowgroup"], []],
  );
  assert.deepEqual(
    rows.map((row) => row.head),
    [true, false, false],
  );
});

test("a table with a cell that reaches past its header rows has no head", () => {
  const { rows } = layout({
    rows: 2,
    columns: 2,
    header_rows: 1,
    cells: [
      cell(1, 1, "Item", { header: true, row_span: 2 }),
      cell(1, 2, "2025", { header: true }),
      cell(2, 2, "5.00"),
    ],
  });

  assert.deepEqual(
    rows.map((row) => [row.head, row.closes]),
    [
      [false, true],
      [false, false],
    ],
  );
});

test("a cell that does not fit the table is left out, and none covers another", () => {
  const { rows } = layout({
    rows: 2,
    columns: 2,
    header_rows: 0,
    cells: [
      cell(1, 1, "a", { row_span: 5, column_span: 5 }),
      cell(1, 2, "b"),
      cell(3, 1, "c"),
      cell(1, 3, "d"),
    ],
  });

  assert.deepEqual(said(rows), [["1:a"], []]);
  assert.equal(rows[0].places[0].rowSpan, 2);
  assert.equal(rows[0].places[0].columnSpan, 2);
});

test("a very large table is cut at whole rows, by its places", () => {
  const cells = Array.from({ length: 2000 }, (_, at) => cell(at + 1, 1, "x"));

  const { rows, cut } = layout(
    { rows: 2000, columns: 200, header_rows: 0, cells },
    1000,
  );

  assert.equal(rows.length, 5);
  assert.equal(cut, 1995);
});

test("the columns of figures are found, headers and empty cells aside", () => {
  const rows = [
    ["Date", "Paid", "Note"],
    ["2 Mar", "1,284.70", "ok"],
    ["3 Mar", "", "3"],
    ["4 Mar", "(12.00)", "late"],
  ];
  const cells = rows.flatMap((row, r) =>
    row.map((text, c) => cell(r + 1, c + 1, text, r === 0 ? { header: true } : {})),
  );

  const found = figureColumns({ rows: 4, columns: 3, header_rows: 1, cells });

  assert.deepEqual([...found], [2]);
});

test("figures are told apart from words", () => {
  for (const text of [
    "0",
    "1,284.70",
    "1.265,30",
    "1 265,30",
    "1'265.30",
    "−5",
    "-5.00",
    "(120.00)",
    "€ 0,05",
    "12 %",
    "250.00 CR",
    "EUR 4.00",
    "£1,000",
  ]) {
    assert.ok(isFigure(text), text);
  }
  const not = ["", "2 Mar", "a1", "Week 9", "1.2.x", "3 March 2026 to 4"];
  // Two figures in one cell: a space in a figure parts thousands only.
  for (const text of [...not, "61.20 6,953.72", "12 4"]) {
    assert.ok(!isFigure(text), text);
  }
  // A very long run of digits and marks costs no more than a short one.
  const long = `${"1 ".repeat(100_000)}x`;
  const start = performance.now();
  assert.ok(!isFigure(long));
  assert.ok(performance.now() - start < 100);
});

test("a place in the grid is covered by the cell that spans it", () => {
  const found = covering(layout(TABLE).rows, 3, 1);

  assert.equal(found?.text, "Crates");
  assert.equal(covering(layout(TABLE).rows, 1, 3)?.text, "Count");
  assert.equal(covering(layout(TABLE).rows, 2, 3)?.absent, true);
  assert.equal(covering(layout(TABLE).rows, 4, 1), undefined);
});

test("the arrows go from cell to cell, past what a cell covers", () => {
  const { rows } = layout(TABLE);
  const go = (row, column, key, ctrl = false) => move(rows, { row, column }, key, ctrl);

  assert.deepEqual(go(1, 1, "ArrowRight"), { row: 1, column: 2 });
  // Past both columns that "Count" covers: there is no more, so it stays.
  assert.deepEqual(go(1, 2, "ArrowRight"), { row: 1, column: 2 });
  assert.deepEqual(go(2, 1, "ArrowDown"), { row: 2, column: 1 });
  assert.deepEqual(go(1, 2, "ArrowDown"), { row: 2, column: 2 });
  // Into the cell that spans, the row kept, so that the way back is the same.
  assert.deepEqual(go(3, 2, "ArrowLeft"), { row: 3, column: 1 });
  assert.deepEqual(go(3, 1, "ArrowRight"), { row: 3, column: 2 });
  assert.deepEqual(go(3, 1, "ArrowUp"), { row: 1, column: 1 });
  assert.deepEqual(go(2, 3, "Home"), { row: 2, column: 1 });
  assert.deepEqual(go(2, 1, "End"), { row: 2, column: 3 });
  assert.deepEqual(go(2, 2, "Home", true), { row: 1, column: 1 });
  assert.deepEqual(go(1, 1, "End", true), { row: 3, column: 3 });
  assert.equal(go(1, 1, "a"), null);
});

test("a table shown in part keeps its headings, and what reaches into its rows", () => {
  const { rows } = layout({
    rows: 6,
    columns: 2,
    header_rows: 1,
    cells: [
      { row: 1, column: 1, text: "Date", header: true },
      { row: 1, column: 2, text: "Entry", header: true },
      { row: 2, column: 1, text: "March", row_span: 3 },
      { row: 2, column: 2, text: "Rent" },
      { row: 3, column: 2, text: "Water" },
      { row: 4, column: 2, text: "Wages" },
      { row: 5, column: 1, text: "April", row_span: 2 },
      { row: 5, column: 2, text: "Paper" },
      { row: 6, column: 2, text: "Ink" },
    ],
  });

  const shown = windowed(rows, 1, { from: 3, to: 5 });

  assert.deepEqual(
    shown.map((row) => [
      row.number,
      row.places.map((p) => `${p.text}:${p.drawn ?? p.rowSpan}`),
    ]),
    [
      [1, ["Date:1", "Entry:1"]],
      [3, ["March:2", "Water:1"]],
      [4, ["Wages:1"]],
      [5, ["April:1", "Paper:1"]],
    ],
  );
});

test("the arrows reach every cell of every added row, and the way back", () => {
  for (let seed = 1; seed <= 400; seed += 1) {
    const next = chance(seed);
    const table = madeTable(next);
    const { rows } = layout(table);
    // Rows added anywhere below the headings, two at one place now and then.
    const added = Array.from({ length: between(next, 1, 4) }, (_, at) => {
      const before = between(next, table.header_rows + 1, table.rows + 1);
      return { id: `a${at}`, before, columns: freeColumns(table, before) };
    })
      .filter((one) => one.columns.length)
      .sort((a, b) => a.before - b.before);

    const name = (at) => `${at.added ?? ""} ${at.row},${at.column}`;
    const start = { row: 1, column: rows[0].places[0]?.column ?? 1 };
    const seen = new Map([[name(start), start]]);
    const queue = [start];
    for (const from of queue) {
      for (const key of ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]) {
        const to = stepped(rows, added, from, key);
        assert.ok(to, key);
        assert.ok(Number.isInteger(to.row), `seed ${seed}: ${name(to)}`);
        if (seen.has(name(to))) continue;
        seen.set(name(to), to);
        queue.push(to);
      }
    }
    for (const one of added) {
      for (const column of one.columns) {
        const at = { row: one.before, column, added: one.id };
        assert.ok(seen.has(name(at)), `seed ${seed}: ${name(at)} is not reached`);
        // Down from it and up again comes back, and the other way about.
        for (const [there, back] of [
          ["ArrowDown", "ArrowUp"],
          ["ArrowUp", "ArrowDown"],
        ]) {
          const to = stepped(rows, added, at, there);
          if (name(to) === name(at)) continue;
          const again = stepped(rows, added, to, back);
          if (to.added !== undefined)
            assert.deepEqual(again, at, `seed ${seed}: ${there} and back`);
        }
      }
    }
    for (const row of rows) {
      for (const place of row.places) {
        const reached = [...seen.values()].some(
          (at) =>
            at.added === undefined &&
            covering(rows, at.row, at.column) ===
              covering(rows, place.row, place.column),
        );
        assert.ok(reached, `seed ${seed}: ${place.row},${place.column} is not reached`);
      }
    }
  }
});

test("a column is named by all its heading rows, and by no title over the table", () => {
  const table = {
    rows: 4,
    columns: 3,
    header_rows: 3,
    cells: [
      cell(1, 1, "Fixed assets", { header: true, column_span: 3 }),
      cell(2, 1, "Item", { header: true, row_span: 2 }),
      cell(2, 2, "2026", { header: true, column_span: 2 }),
      cell(3, 2, "£000", { header: true }),
      cell(3, 3, "", { header: true }),
      cell(4, 1, "Vans"),
      cell(4, 2, "12"),
      cell(4, 3, "14"),
    ],
  };
  assert.deepEqual(
    [1, 2, 3].map((column) => columnName(table, column)),
    ["Item", "2026 £000", "2026"],
  );
  // As a person put it, where they did.
  const put = (/** @type {{ row: number, text: string }} */ one) =>
    one.row === 2 ? `${one.text}!` : one.text;
  assert.equal(columnName(table, 2, put), "2026! £000");
  assert.equal(columnName({ ...table, header_rows: 0 }, 2), "");
});

test("a column's name is the words of the heading cells over it, over made tables", () => {
  const next = chance(347);
  for (let made = 0; made < 300; made += 1) {
    const table = madeTable(next);
    for (let column = 1; column <= table.columns; column += 1) {
      const over = table.cells.filter(
        (one) =>
          one.row <= table.header_rows &&
          (one.column_span ?? 1) < Math.max(2, table.columns) &&
          one.column <= column &&
          column < one.column + (one.column_span ?? 1),
      );
      assert.equal(
        columnName(table, column),
        [...new Set(over.map((one) => one.text))].join(" "),
        JSON.stringify([column, table]),
      );
    }
  }
});

/** What a screen reader is told of the pieces, as one line. */
const told = (/** @type {ReturnType<typeof spoken>} */ { pieces }) =>
  pieces
    .map(({ before, text, after }) => `${before}${text}${after}`)
    .join("")
    .replace(/ +/g, " ")
    .trim();

test("raised, lowered and struck text is said as what it is", () => {
  const said = (
    /** @type {import("../../src/avikala_app/web/types.js").CellPart[]} */ p,
  ) => told(spoken(p, 100));
  assert.equal(
    said([{ text: "10" }, { text: "6", position: "raised" }]),
    "10 raised 6",
  );
  assert.equal(
    said([{ text: "H" }, { text: "2", position: "lowered" }, { text: "O" }]),
    "H lowered 2O",
  );
  assert.equal(
    said([{ text: "850.00", struck: true }, { text: " 900.00" }]),
    "struck out 850.00 end of struck text 900.00",
  );
  assert.equal(said([{ text: "5", struck: true }]), "struck out 5");
  assert.equal(
    said([
      { text: "1", struck: true },
      { text: "2", struck: true, position: "raised" },
    ]),
    "struck out 1 raised 2",
  );
  // A figure after a raised one is told apart from it.
  assert.equal(
    said([{ text: "x" }, { text: "2", position: "raised" }, { text: "5" }]),
    "x raised 2 then 5",
  );
});

test("every character of the parts is shown, or counted as cut", () => {
  const next = chance(3470);
  for (let made = 0; made < 300; made += 1) {
    const parts = Array.from({ length: between(next, 1, 6) }, () => ({
      text: "abc 12".slice(0, between(next, 1, 6)),
      ...(next() < 0.4 ? { position: /** @type {const} */ ("raised") } : {}),
      ...(next() < 0.4 ? { struck: /** @type {const} */ (true) } : {}),
    }));
    const all = parts.map((part) => part.text).join("");
    const most = between(next, 0, 30);
    const { pieces, left } = spoken(parts, most);
    const shown = pieces.map((piece) => piece.text).join("");
    assert.ok(all.startsWith(shown));
    assert.equal(shown.length + left, all.length);
    assert.ok(shown.length <= most);
    for (const piece of pieces) {
      const part = parts[pieces.indexOf(piece)];
      assert.equal(piece.position, part.position);
      assert.equal(piece.struck, part.struck === true);
    }
  }
});

test("a column of figures is told by what is printed in the line of each cell", () => {
  const cellOf = (/** @type {string} */ text, parts) => ({
    row: 1,
    column: 1,
    text,
    ...(parts ? { parts } : {}),
  });
  assert.equal(figureText(cellOf("1,200.00")), "1,200.00");
  assert.equal(
    figureText(
      cellOf("1,200^2", [{ text: "1,200" }, { text: "2", position: "raised" }]),
    ),
    "1,200",
  );
  assert.equal(
    figureText(
      cellOf("~~850.00~~ 900.00", [
        { text: "850.00", struck: true },
        { text: " 900.00" },
      ]),
    ),
    "900.00",
  );
  // All of it struck or raised: there is nothing else to go by.
  assert.equal(figureText(cellOf("~~5~~", [{ text: "5", struck: true }])), "5");
});
