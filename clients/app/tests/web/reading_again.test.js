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
const { beforeReading } = await import("../../src/avikala_app/web/reading/acts.js");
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
