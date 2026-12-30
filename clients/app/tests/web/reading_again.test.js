// What is asked before a document is read again, and what the list of documents
// says while changes of an earlier reading are not on the one shown (14.8).

import assert from "node:assert/strict";
import { test } from "node:test";

globalThis.document = /** @type {Document} */ (
  /** @type {unknown} */ ({
    createTreeWalker: () => ({}),
    createComment: () => ({}),
  })
);
const { beforeReading, whyNot } = await import(
  "../../src/avikala_app/web/reading/acts.js"
);
const { listedWords } = await import("../../src/avikala_app/web/state.js");

const found = (more) => ({
  changes: 0,
  left: 0,
  unsaved: false,
  unknown: false,
  ...more,
});

test("nothing is asked where nothing was changed", () => {
  assert.equal(beforeReading(found({})), undefined);
});

test("what a new reading starts without is asked with its number", () => {
  const start = "A new reading starts without";
  const one = "It is listed for you afterwards.";
  const many = "They are listed for you afterwards.";
  const said = (more) => beforeReading(found(more));
  assert.equal(said({ changes: 1 }), `${start} your 1 change. ${one}`);
  assert.equal(said({ changes: 3 }), `${start} your 3 changes. ${many}`);
  assert.equal(said({ left: 1 }), `${start} the 1 mark you left as read. ${one}`);
  assert.equal(
    said({ changes: 2, left: 2 }),
    `${start} your 2 changes and 2 marks you left as read. ${many}`,
  );
  assert.match(said({ changes: 1, unsaved: true }), /Not all of this is saved/);
  assert.match(said({ unsaved: true }), /have not saved/);
});

test("what cannot be counted is said not to be", () => {
  assert.match(beforeReading(found({ unknown: true })), /is not counted here/);
});

const REPLACES = "The new reading takes this one’s place.";
const PART_WAY = "If it stops part way, only what it had read by then is there.";
const SAME = "Unless it reads exactly as this one does, it starts without";

test("a whole reading is not given up without a question", () => {
  assert.equal(beforeReading(found({}), "whole"), `${REPLACES} ${PART_WAY}`);
});

test("of one with parts that were not read, it is asked where something is lost", () => {
  assert.equal(beforeReading(found({}), "in_part"), undefined);
  assert.equal(
    beforeReading(found({ changes: 1 }), "in_part"),
    beforeReading(found({ changes: 1 }), "whole"),
  );
});

test("of a finished reading, changes are kept only by one that reads the same", () => {
  const said = (more) => beforeReading(found(more), "whole");
  const listed = (many) =>
    `which ${many ? "are" : "is"} then listed for you beside it. ${PART_WAY}`;
  assert.equal(
    said({ changes: 1 }),
    `${REPLACES} ${SAME} your 1 change, ${listed(false)}`,
  );
  assert.equal(
    said({ changes: 2, left: 1 }),
    `${REPLACES} ${SAME} your 2 changes and 1 mark you left as read, ${listed(true)}`,
  );
  assert.equal(
    said({ left: 3 }),
    `${REPLACES} ${SAME} the 3 marks you left as read, ${listed(true)}`,
  );
  assert.match(said({ changes: 1, unsaved: true }), /Not all of this is saved/);
  assert.match(said({ unsaved: true }), /have not saved.*part way/s);
  assert.match(said({ unknown: true }), /is not counted here.*part way/s);
});

test("the list calls no document clean while earlier changes are not shown", () => {
  const listed = {
    state: "finished",
    findings: { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 },
    checks: [],
  };
  assert.equal(listedWords(listed), "No problem found");
  assert.equal(
    listedWords({ ...listed, earlier: true }),
    "Changes of an earlier reading are not on this one",
  );
});

test("one who asked from a reading that was replaced is told so", () => {
  assert.equal(
    whyNot({ kind: "stale" }),
    "It was read anew meanwhile: what stands now is shown.",
  );
});

test("what is not saved is not said to come back with the same reading", () => {
  const said = beforeReading({ changes: 1, left: 0, unsaved: true }, "whole");
  const short = beforeReading({ changes: 1, left: 0, unsaved: true });

  assert.match(
    said,
    /Not all of this is saved.*not put back even where it reads the same/,
  );
  assert.doesNotMatch(short, /reads the same/);
});
