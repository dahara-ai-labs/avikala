// What a person has done with a mark, as every part of the screen is told of it
// (14.8): it has a word of its own, and is no longer counted among what needs a
// look. Nothing is claimed about a change: it was not checked.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  allChecked,
  changesOf,
  dealt,
  openCounts,
  someChecked,
} from "../../src/avikala_app/web/corrections/dealt.js";
import {
  announcement,
  kindOf,
  places,
  sinceWords,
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
    lost: 0,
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

// The checks on corrected figures (14.9): the table check runs again on what was
// changed, and says what becomes of each of its findings. What it did not look at
// stays as it was.

const total = {
  id: "s",
  kind: "does_not_add_up",
  check: "tables",
  page: 1,
  element: "t",
  block: 1,
  rows: [6],
  columns: [4],
};
const shape = { ...total, id: "h", kind: "doubtful", rows: [2], columns: undefined };
const figure = {
  place: { element: "t", block: 1, row: 4, column: 4 },
  read: "43",
  now: "48",
  at: AT,
};
const table = { tables: [{ element: "t", block: 1 }], findings: [] };
const none = {
  failed: 0,
  doubtful: 0,
  does_not_add_up: 0,
  could_not_be_judged: 0,
};

const holds = { replaces: "s", was: "does_not_add_up", outcome: "holds" };

test("a sum judged again that holds adds up now, and is not counted", () => {
  const again = { ...table, findings: [holds] };
  const [told] = dealt([total], [figure], undefined, again, 1);

  assert.equal(told.state, "holds");
  assert.equal(kindOf(told), "corrected");
  assert.equal(wordOf(told), "Adds up now");
  assert.equal(
    sinceWords(told),
    "Checked again: with your change, the figures add up.",
  );
  assert.deepEqual(places([told]), [told]);
  const counts = { failed: 0, doubtful: 0, does_not_add_up: 1, could_not_be_judged: 0 };
  const open = openCounts(counts, [told], again);
  assert.equal(open.counts.does_not_add_up, 0);
  assert.equal(open.changed, 1);
});

test("a sum that still fails keeps its ID, with what is found now", () => {
  const now = { ...total, reason: "With your changes, 572, not 568." };
  const again = {
    ...table,
    findings: [
      { replaces: "s", was: "does_not_add_up", outcome: "found", finding: now },
    ],
  };
  const [told] = dealt([total], [figure], undefined, again, 1);

  assert.equal(told.reason, now.reason);
  assert.equal(told.state, undefined);
  assert.equal(told.since, undefined, "it was worked out after the change");
  assert.equal(sinceWords(told), "Checked again since you changed the figures.");
});

test("what is found anew stands after the part's other marks, and is counted", () => {
  const added = { ...total, id: "n", rows: [3] };
  const elsewhere = { id: "z", kind: "failed", element: "y", page: 1 };
  const again = {
    ...table,
    findings: [
      { outcome: "new", finding: added },
      { outcome: "new", finding: { ...added, id: "far", page: 2 } },
    ],
  };
  const told = dealt([total, elsewhere], [figure], undefined, again, 1);

  assert.deepEqual(
    told.map((one) => one.id),
    ["s", "n", "z"],
  );
  const counts = { failed: 1, doubtful: 0, does_not_add_up: 1, could_not_be_judged: 0 };
  const open = openCounts(counts, told, again);
  // The one on another page is counted before that page is here.
  assert.equal(open.counts.does_not_add_up, 3);
});

test("nothing but the outcome says that a sum holds", () => {
  const silent = { replaces: "s", was: "does_not_add_up" };
  for (const said of [silent, { ...silent, outcome: "not_checked" }]) {
    const again = { ...table, findings: [said] };
    const told = dealt([total], [figure], undefined, again, 1);

    // It stays as it was.
    assert.equal(told[0].state, undefined);
    assert.equal(wordOf(told[0]), "Does not add up");
    const counts = { ...none, does_not_add_up: 1 };
    assert.equal(openCounts(counts, [], again).counts.does_not_add_up, 1);
  }
});

test("a mark that nothing shows to be settled stays open, and says so", () => {
  const kept = { ...shape, id: "s", columns: [3] };
  const again = {
    ...table,
    findings: [{ replaces: "s", was: "doubtful", outcome: "kept", finding: kept }],
  };
  const [told] = dealt([kept], [figure], undefined, again, 1);

  assert.equal(told.state, undefined);
  assert.equal(told.again, undefined);
  assert.equal(wordOf(told), "Doubtful");
  assert.equal(sinceWords(told), "Checked again: your change does not settle this.");
  const counts = { ...none, doubtful: 1 };
  assert.deepEqual(openCounts(counts, [told], again).counts, counts);
});

test("a mark whose every place was changed is still open where it was kept", () => {
  const mark = { ...total, id: "h", kind: "doubtful", rows: [4] };
  const again = {
    ...table,
    findings: [{ replaces: "h", was: "doubtful", outcome: "kept", finding: mark }],
  };
  const [told] = dealt([mark], [figure], undefined, again, 1);

  // Not "Changed by you": the check did not find the change to settle it.
  assert.equal(told.state, undefined);
  assert.equal(wordOf(told), "Doubtful");
});

test("a fault of shape that is no longer found is said to be that, not a sum", () => {
  const again = {
    ...table,
    findings: [{ replaces: "h", was: "doubtful", outcome: "gone" }],
  };
  const [told] = dealt([shape], [figure], undefined, again, 1);

  assert.equal(told.state, "gone");
  assert.equal(wordOf(told), "No longer found");
  assert.equal(kindOf(told), "corrected");
});

test("what another check found of the table stays as a person left it", () => {
  const balance = { ...total, id: "b", check: "statement" };
  const [told] = dealt([balance], [figure], undefined, table, 1);

  assert.equal(told.since, true);
  assert.equal(told.state, undefined);
  assert.equal(sinceWords(told), "");
});

test("a sum that can no longer be judged is open, and not every mark is dealt with", () => {
  const unjudged = { ...total, kind: "could_not_be_judged", reason: "No longer." };
  const again = {
    ...table,
    findings: [
      {
        replaces: "s",
        was: "does_not_add_up",
        outcome: "not_judged",
        finding: unjudged,
      },
    ],
  };
  const told = dealt([total], [figure], undefined, again, 1);
  const counts = { failed: 0, doubtful: 0, does_not_add_up: 1, could_not_be_judged: 0 };
  const open = openCounts(counts, told, again);

  assert.equal(open.counts.does_not_add_up, 0);
  assert.equal(open.counts.could_not_be_judged, 1);
  assert.equal(open.changed, 0);
  assert.equal(open.lost, 1);
  const checks = [{ id: "r", name: "Every part found was read", state: "done" }];
  const said = verdict({
    state: "finished",
    findings: open.counts,
    checks,
    dealt: { changed: 1, left: 0, lost: open.lost },
  });
  assert.equal(said.head, "One place could not be judged");
  assert.match(said.text, /^1 changed/);
});

test("what could not be judged and now is, is neither shown nor counted", () => {
  const unjudged = { ...shape, id: "u", kind: "could_not_be_judged" };
  const again = {
    ...table,
    findings: [{ replaces: "u", was: "could_not_be_judged", outcome: "gone" }],
  };

  assert.deepEqual(dealt([unjudged], [figure], undefined, again, 1), []);
  const counts = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 1 };
  assert.equal(openCounts(counts, [], again).counts.could_not_be_judged, 0);
});

test("a sum looked at before a change that now holds adds up, and is not left", () => {
  const again = { ...table, findings: [holds] };
  const said = { finding: "s", looked_at: true, at: AT };
  const [told] = dealt([total], [figure, said], undefined, again, 1);

  assert.equal(told.state, "holds");
  assert.equal(wordOf(told), "Adds up now");
});

test("a change is checked where its table was looked at again, and only there", () => {
  const cell = { place: { element: "t", block: 1, row: 2, column: 1 }, at: AT };
  const row = { row_added: { id: "r", element: "t", block: 1, before: 3 }, at: AT };
  const caption = { place: { element: "t", block: 1 }, at: AT };
  const text = { place: { element: "x", block: 1 }, at: AT };

  assert.equal(allChecked([cell, row], table), true);
  assert.equal(allChecked([cell, caption], table), false);
  assert.equal(allChecked([cell, text], table), false);
  assert.equal(someChecked([cell, text], table), true);
  assert.equal(someChecked([row, caption], table), true);
  assert.equal(someChecked([caption, text], table), false);
  assert.equal(someChecked([cell], undefined), false);
  assert.equal(allChecked([cell], undefined), false);
  assert.deepEqual([...changesOf([cell, row], "t", table).checked], [1]);
  assert.deepEqual([...changesOf([cell], "t", undefined).checked], []);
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
