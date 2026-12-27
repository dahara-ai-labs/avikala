// What the app makes of findings: their order, where each stands on a page, what a row
// is called, and what is said of them. Nothing here touches the page.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  announcement,
  beyond,
  gapAbove,
  kindOf,
  lookFirst,
  marksOf,
  neighbour,
  places,
  position,
  rowName,
  summary,
  targetOf,
  worst,
} from "../../src/slm_ocr_app/web/marks/model.js";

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

test("a row is said to lack one above it only where a balance leads to it", () => {
  const lost = { check: "statement", kind: "does_not_add_up", rows: [7] };

  assert.equal(gapAbove(lost), true);
  assert.equal(gapAbove({ ...lost, columns: [3] }), false);
  assert.equal(gapAbove({ ...lost, check: "tables" }), false);
  assert.equal(gapAbove({ ...lost, kind: "doubtful" }), false);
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
