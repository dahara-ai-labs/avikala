// What a person has done with a mark, as every part of the screen is told of it
// (14.8): it has a word of its own, and is no longer counted among what needs a
// look. Nothing is claimed about a change: it was not checked.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  changesOf,
  dealt,
  openCounts,
} from "../../src/avikala_app/web/corrections/dealt.js";
import {
  announcement,
  kindOf,
  places,
  wordOf,
  worst,
} from "../../src/avikala_app/web/marks/model.js";
import { verdict } from "../../src/avikala_app/web/state.js";

const AT = "2027-01-05T10:12:00Z";
const place = { element: "t", block: 1, row: 2, column: 1 };
const changed = { place, read: "1", now: "2", at: AT };
const left = { finding: "b", looked_at: true, at: AT };
const found = [
  { id: "a", kind: "does_not_add_up", element: "t", block: 1, rows: [2] },
  { id: "b", kind: "failed", element: "x" },
  { id: "c", kind: "doubtful", element: "t", block: 1, rows: [3] },
];

test("a finding that was answered says so, and the others are as they were", () => {
  const told = dealt(found, [changed, left]);

  assert.deepEqual(
    told.map((one) => one.state),
    ["changed", "looked_at", undefined],
  );
  // Another row of the changed table: open still, and what it says is from
  // before the change.
  assert.deepEqual(told[2], { ...found[2], since: true });
  assert.match(
    announcement({ ...told[2], reason: "A total." }, "page 1", undefined),
    /Worked out before your change/,
  );
  const elsewhere = { id: "d", kind: "doubtful", element: "y" };
  assert.equal(dealt([elsewhere], [changed])[0], elsewhere);
  assert.equal(found[0].state, undefined, "what was read is left as it was");
  // Where nothing was done, nothing is made anew.
  assert.equal(dealt(found, []), found);
});

test("said to be right after part of it was changed, a mark is not left as read", () => {
  const both = { ...found[0], rows: [2, 3] };
  const said = { finding: both.id, looked_at: true, at: AT };
  const [one] = dealt([both], [changed, said]);

  assert.equal(one.state, "changed");
  assert.equal(one.rest, true);
  assert.equal(wordOf(one), "Changed by you");
  assert.match(
    announcement({ ...one, reason: "A total." }, "page 1", undefined),
    /said the rest is right as read/,
  );
});

test("an answered mark has its own meaning and word, and is stepped through", () => {
  const [a, b, c] = dealt(found, [changed, left]);

  assert.deepEqual([a, b, c].map(kindOf), ["corrected", "settled", "doubtful"]);
  assert.deepEqual([a, b, c].map(wordOf), [
    "Changed by you",
    "Left unread",
    "Doubtful",
  ]);
  assert.equal(wordOf({ ...a, state: "looked_at" }), "Left as read");
  assert.equal(places([a, b, c]).length, 3);
  // What still needs a look is the more pressing.
  assert.equal(worst([a, c]), "doubtful");
});

test("what is answered is no longer counted as needing a look", () => {
  const counts = { failed: 1, doubtful: 1, does_not_add_up: 2, could_not_be_judged: 1 };

  assert.deepEqual(openCounts(counts, dealt(found, [changed, left])), {
    counts: { ...counts, failed: 0, does_not_add_up: 1 },
    changed: 1,
    left: 1,
  });
});

test("with every mark answered it says so, and never that nothing was found", () => {
  const none = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 };
  const checks = [{ id: "r", name: "Every part found was read", state: "done" }];
  const said = verdict({
    state: "finished",
    findings: none,
    checks,
    dealt: { changed: 2, left: 1 },
  });

  assert.equal(said.head, "Every mark is dealt with");
  assert.equal(said.text, "2 changed, 1 left as read.");
  const only = verdict({
    state: "finished",
    findings: none,
    checks,
    dealt: { changed: 0, left: 1 },
  });
  assert.equal(only.text, "1 left as read.");
  // With none answered, what was found is what is said.
  const unanswered = verdict({
    state: "finished",
    findings: none,
    checks,
    dealt: { changed: 0, left: 0 },
  });
  assert.equal(unanswered.head, "No problem found");
  // While the document is read, more marks may come.
  const reading = verdict({
    state: "reading",
    findings: none,
    checks,
    dealt: { changed: 1, left: 0 },
  });
  assert.equal(reading.head, "Still reading");
  assert.match(reading.text, /1 changed/);
});

test("what a part is drawn with is what was changed of it", () => {
  const block = { place: { element: "p", block: 1 }, read: "a", now: "b", at: AT };
  const row = {
    row_added: { id: "a1", element: "t", block: 1, before: 2 },
    now: ["x"],
    at: AT,
  };
  const entries = [changed, block, row, left];

  const table = changesOf(entries, "t");
  assert.equal(table.cells.get(1).get("2,1"), changed);
  assert.deepEqual(table.rows.get(1), [row]);
  assert.equal(changesOf(entries, "p").blocks.get(1), block);
  assert.equal(changesOf(entries, "q"), undefined);
});

test("a mark on a table as a whole is not changed by a change of one cell", () => {
  // Such as that a column may be missing: it names no cell, and a figure that was
  // put right is no column that was added.
  const whole = { id: "w", kind: "doubtful", element: "t", block: 1 };
  const table = () => ({ rows: 3, columns: 3, header_rows: 1, cells: [] });
  const said = { finding: "w", looked_at: true, at: AT };

  const [open] = dealt([whole], [changed], table);
  assert.equal(open.state, undefined);
  assert.equal(open.since, true, "it was worked out before the change");

  const [answered] = dealt([whole], [changed, said], table);
  assert.equal(answered.state, "looked_at");
  assert.equal(answered.rest, undefined);
  assert.equal(wordOf(answered), "Left as read");

  // A part that is no table is changed by a change of it.
  const [text] = dealt(
    [{ id: "w", kind: "doubtful", element: "x" }],
    [{ place: { element: "x", block: 1 }, read: "a", now: "b", at: AT }, said],
    () => undefined,
  );
  assert.equal(text.state, "changed");
});
