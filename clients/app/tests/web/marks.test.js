// What the app makes of findings: their order, where each stands on a page, what a row
// is called, and what is said of them. Nothing here touches the page.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  announcement,
  beyond,
  expectation,
  kindOf,
  linesOf,
  lookFirst,
  marksOf,
  needing,
  neighbour,
  places,
  position,
  rowName,
  summary,
  targetOf,
  worst,
} from "../../src/avikala_app/web/marks/model.js";

const LIMITS = { parts: 3, blocks: 3 };

function finding(id, kind, page, more = {}) {
  return { id, check: "tables", kind, page, reason: `Reason of ${id}.`, ...more };
}

const STATEMENT = {
  rows: 3,
  columns: 3,
  header_rows: 1,
  cells: [
    { row: 1, column: 1, text: "Date", header: true },
    { row: 1, column: 2, text: "Details", header: true },
    { row: 1, column: 3, text: "Paid out", header: true },
    { row: 2, column: 1, text: "9 Mar" },
    { row: 2, column: 2, text: "Water, Eastmere Supply" },
    { row: 2, column: 3, text: "178.60" },
    { row: 3, column: 3, text: "3,489.27" },
  ],
};

const table = (id) => ({
  id,
  type: "table",
  status: "succeeded",
  box: [0, 0, 1, 1],
  blocks: [{ kind: "table", table: STATEMENT }],
});
const text = (id) => ({
  id,
  type: "paragraph",
  status: "succeeded",
  box: [0, 0, 1, 1],
  blocks: [{ kind: "text", runs: [{ text: "Words." }] }],
});

const page = (elements, findings = []) => ({ number: 1, elements, findings });

test("the most pressing kind is that of what was not read, then of a sum", () => {
  const of = (...kinds) => worst(kinds.map((kind, at) => finding(at, kind, 1)));

  assert.equal(of("doubtful", "failed", "does_not_add_up"), "failed");
  assert.equal(
    of("could_not_be_judged", "doubtful", "does_not_add_up"),
    "does_not_add_up",
  );
  assert.equal(of("could_not_be_judged", "doubtful"), "doubtful");
  assert.equal(of("could_not_be_judged"), "could_not_be_judged");
  assert.equal(of(), undefined);
});

test("a kind the app does not know claims nothing", () => {
  assert.equal(kindOf(finding("a", "toString", 1)), "could_not_be_judged");
});

test("what could not be judged is no place to look at", () => {
  const found = [
    finding("a", "doubtful", 1),
    finding("b", "could_not_be_judged", 1),
    finding("c", "failed", 1),
  ];

  assert.deepEqual(
    places(found).map((one) => one.id),
    ["a", "c"],
  );
  assert.deepEqual(
    places(found, true).map((one) => one.id),
    ["a", "b", "c"],
  );
});

test("the next and the one before on a page, from a finding that is stepped over", () => {
  const found = [
    finding("a", "doubtful", 1),
    finding("b", "could_not_be_judged", 1),
    finding("c", "failed", 1),
  ];

  assert.equal(neighbour(found, null, 1).id, "a");
  assert.equal(neighbour(found, null, -1).id, "c");
  assert.equal(neighbour(found, "a", 1).id, "c");
  assert.equal(neighbour(found, "c", -1).id, "a");
  assert.equal(neighbour(found, "c", 1), undefined);
  // From what could not be judged, to the places around it.
  assert.equal(neighbour(found, "b", 1).id, "c");
  assert.equal(neighbour(found, "b", -1).id, "a");
  assert.equal(neighbour(found, "b", 1, true).id, "c");
  assert.equal(neighbour(found, "a", 1, true).id, "b");
});

test("where a mark stands among them is known once every page before it is here", () => {
  const pages = new Map([
    [2, [finding("b", "doubtful", 2), finding("c", "failed", 2)]],
  ]);
  const of = (number) => pages.get(number);

  assert.equal(position(of, "c", 2), undefined);
  pages.set(1, [finding("a", "failed", 1), finding("u", "could_not_be_judged", 1)]);
  assert.equal(position(of, "c", 2), 3);
  assert.equal(position(of, "c", 2, true), 4);
  // One that is not stepped through has no place among them.
  assert.equal(position(of, "u", 1), undefined);
});

test("a finding stands on its cell, row, block, part or page", () => {
  const data = page([table("t"), text("p")]);
  const at = (more) => targetOf(finding("f", "doubtful", 1, more), data, LIMITS);

  assert.deepEqual(at({ element: "t", block: 1, rows: [2], columns: [3] }), {
    level: "cell",
    at: 0,
    block: 1,
    row: 2,
    column: 3,
  });
  assert.deepEqual(at({ element: "t", block: 1, rows: [2] }), {
    level: "row",
    at: 0,
    block: 1,
    row: 2,
  });
  // A column alone is marked where it is named, at its head.
  assert.deepEqual(at({ element: "t", block: 1, columns: [2] }), {
    level: "cell",
    at: 0,
    block: 1,
    row: 1,
    column: 2,
  });
  assert.deepEqual(at({ element: "p", block: 1 }), { level: "block", at: 1, block: 1 });
  assert.deepEqual(at({ element: "p" }), { level: "part", at: 1 });
  assert.deepEqual(at({}), { level: "page" });
});

test("a finding that names what is not there keeps what is true of it", () => {
  const data = page([table("t"), text("p"), text("q"), text("beyond")]);
  const at = (more) => targetOf(finding("f", "doubtful", 1, more), data, LIMITS);

  assert.deepEqual(at({ element: "gone" }), { level: "page", why: "no_part" });
  assert.deepEqual(at({ element: "beyond" }), { level: "page", why: "undrawn" });
  assert.deepEqual(at({ element: "p", block: 7 }), {
    level: "part",
    at: 1,
    why: "no_block",
  });
  assert.deepEqual(at({ element: "t", block: 1, rows: [9] }), {
    level: "block",
    at: 0,
    block: 1,
    why: "no_row",
  });
  assert.deepEqual(at({ element: "t", block: 1, rows: [2], columns: [9] }), {
    level: "row",
    at: 0,
    block: 1,
    row: 2,
    why: "no_row",
  });
  // Rows of what is not a table name nothing.
  assert.deepEqual(at({ element: "p", block: 1, rows: [2] }), {
    level: "block",
    at: 1,
    block: 1,
    why: "no_row",
  });
});

test("the marks of a page are sorted by the part and the place each is on", () => {
  const data = page(
    [table("t"), text("p")],
    [
      finding("cell", "does_not_add_up", 1, {
        element: "t",
        block: 1,
        rows: [2, 3],
        columns: [3],
      }),
      finding("row", "doubtful", 1, { element: "t", block: 1, rows: [3] }),
      finding("part", "failed", 1, { element: "p" }),
      finding("page", "doubtful", 1),
      finding("gone", "doubtful", 1, { element: "x" }),
    ],
  );

  const marks = marksOf(data, LIMITS);

  const of = (list) => list.map((one) => one.finding.id);
  assert.deepEqual(of(marks.page), ["page", "gone"]);
  assert.deepEqual(of(marks.parts.get(0)), ["cell", "row"]);
  assert.deepEqual(of(marks.parts.get(1)), ["part"]);
  assert.equal(marks.parts.has(2), false);
});

test("a row is called by its own words, and by its number where it has none", () => {
  assert.equal(rowName(STATEMENT, [2], []), "9 Mar, Water, Eastmere Supply");
  assert.equal(rowName(STATEMENT, [3], []), "row 3");
  assert.equal(
    rowName(STATEMENT, [2, 3], []),
    "9 Mar, Water, Eastmere Supply and 1 more row",
  );
  assert.equal(rowName(STATEMENT, [], [3]), "the column “Paid out”");
  assert.equal(rowName(STATEMENT, [], []), undefined);
  assert.equal(rowName(STATEMENT, [44], []), undefined);
});

test("rows with the same words are told apart by their number", () => {
  const table = {
    ...STATEMENT,
    rows: 4,
    cells: [
      { row: 2, column: 1, text: "Fell" },
      { row: 3, column: 1, text: "Fell" },
      { row: 4, column: 1, text: "Corrie" },
    ],
  };

  assert.equal(rowName(table, [3], []), "Fell, row 3");
  assert.equal(rowName(table, [4], []), "Corrie");
});

test("a row's name is cut where its words run long", () => {
  const long = {
    ...STATEMENT,
    cells: [{ row: 2, column: 1, text: "Word ".repeat(100) }],
  };

  assert.ok(rowName(long, [2], []).length < 70);
});

test("the pages to look at first are those with most places, then the worse", () => {
  const found = [
    finding("a", "doubtful", 1),
    finding("b", "does_not_add_up", 2),
    finding("c", "doubtful", 3),
    finding("d", "doubtful", 3),
    finding("e", "could_not_be_judged", 4),
    finding("f", "failed", 5),
  ];

  assert.deepEqual(lookFirst(found), [
    { page: 3, places: 2, kind: "doubtful" },
    { page: 5, places: 1, kind: "failed" },
    { page: 2, places: 1, kind: "does_not_add_up" },
    { page: 1, places: 1, kind: "doubtful" },
  ]);
});

test("what was found is told by kind", () => {
  assert.equal(
    summary({ failed: 1, doubtful: 1, does_not_add_up: 2, could_not_be_judged: 1 }),
    "1 not read, 2 that do not add up, 1 doubtful",
  );
  assert.equal(
    summary({ failed: 0, doubtful: 3, does_not_add_up: 1, could_not_be_judged: 0 }),
    "1 that does not add up, 3 doubtful",
  );
});

test("a mark is announced with its kind, its place and its reason", () => {
  const found = finding("a", "does_not_add_up", 1, {
    rows: [2],
    columns: [3],
    found: "178.60",
    expected: "118.60",
  });

  assert.equal(
    announcement(found, "page 1, 9 Mar, Water", [1, 4]),
    "Does not add up, 1 of 4, page 1, 9 Mar, Water. Reason of a. " +
      "Read as 178.60, expected 118.60.",
  );
  assert.equal(
    announcement(finding("b", "failed", 2), "page 2, Paragraph", undefined),
    "Not read, page 2, Paragraph. Reason of b.",
  );
});

test("from a part with no mark, stepping goes on from where it is", () => {
  const data = page(
    [table("t"), text("p"), text("q")],
    [
      finding("page", "doubtful", 1),
      finding("row2", "doubtful", 1, { element: "t", block: 1, rows: [2] }),
      finding("row3", "could_not_be_judged", 1, { element: "t", block: 1, rows: [3] }),
      finding("q", "failed", 1, { element: "q" }),
    ],
  );
  const { all } = marksOf(data, LIMITS);
  const from = (at, row, by, unjudged) =>
    beyond(all, at, row, by, unjudged)?.finding.id;

  assert.equal(from(1, 0, 1), "q");
  assert.equal(from(1, 0, -1), "row2");
  assert.equal(from(0, 3, 1), "q");
  assert.equal(from(0, 3, 1, true), "q");
  assert.equal(from(0, 1, 1), "row2");
  assert.equal(from(0, 3, -1), "row2");
  assert.equal(from(0, 2, -1), "page");
  assert.equal(from(2, 0, 1), undefined);
});

// A finding that names a cell, with what was read there and what was expected.
const figure = (more) => ({
  ...finding("a", "does_not_add_up", 1),
  element: "t",
  block: 1,
  rows: [2],
  columns: [3],
  reason: "The balance falls by less on this row.",
  found: "178.60",
  expected: "118.60",
  ...more,
});

test("what was read and expected is said of a figure whose reason lacks them", () => {
  assert.equal(expectation(figure({})), "Read as 178.60, expected 118.60.");
  assert.equal(
    expectation(figure({ expected: undefined, found: "61.20 6,953.72" })),
    "Read as 61.20 6,953.72.",
  );
  // One of the two is not enough, and a longer figure is another figure.
  assert.notEqual(expectation(figure({ reason: "178.60 was read as paid out." })), "");
  assert.notEqual(
    expectation(figure({ reason: "1178.60 was read, and 2,118.60 expected." })),
    "",
  );
  assert.notEqual(expectation(figure({ reason: "178.605 and 118.60." })), "");
});

test("it is not said again, or of anything but a figure that was read", () => {
  const both = "178.60 was read as paid out, but it falls by 118.60.";
  assert.equal(expectation(figure({ reason: both })), "");
  assert.equal(expectation(figure({ reason: "Read 178.60; expected 118.60" })), "");
  assert.equal(
    expectation(figure({ expected: undefined, reason: "Read as 178.60." })),
    "",
  );
  // No cell is named: a row, a part, a page.
  assert.equal(expectation(figure({ columns: undefined })), "");
  assert.equal(expectation(figure({ rows: undefined, columns: undefined })), "");
  assert.equal(expectation(figure({ found: undefined, expected: undefined })), "");
  // A row may be missing: the figure that stands there was read as it is.
  assert.equal(expectation(figure({ missing_above: true })), "");
});

test("places that are all of what was not read are called so", () => {
  assert.equal(needing(1, 1), "1 place was not read");
  assert.equal(needing(3, 3), "3 places were not read");
  assert.equal(needing(1, 0), "1 place needs a look");
  assert.equal(needing(4, 1), "4 places need a look");
  assert.equal(needing(2, 2, "Two"), "Two places were not read");
});

test("a row that the reading lost is a line of the page's picture all the same", () => {
  const lost = { element: "t", block: 1, rows: [7], missing_above: true };
  const other = { element: "u", block: 1, rows: [2], missing_above: true };

  assert.deepEqual(linesOf([lost, other], "t", 1, 7, 21), { row: 8, rows: 22 });
  assert.deepEqual(linesOf([lost, other], "t", 1, 6, 21), { row: 6, rows: 22 });
  assert.deepEqual(linesOf([], "t", 1, 6, 21), { row: 6, rows: 21 });
});
