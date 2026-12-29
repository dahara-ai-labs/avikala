// What is held of a document that could not be saved, when it is deleted (14.8):
// said where it was another's doing, and not where it was the person's own word.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  answered,
  closeWent,
  forgetDeleted,
  hold,
  notSaved,
  ordering,
} from "../../src/avikala_app/web/corrections/held.js";

const holding = (id) =>
  hold(
    id,
    `${id}.pdf`,
    "k",
    /** @type {any} */ ({ state: { unsaved: true }, use() {} }),
  );

test("what this window is deleting is let go of without a word", () => {
  holding("mine");
  ordering(["mine"]);

  assert.deepEqual(forgetDeleted(["mine"]), []);
  assert.deepEqual(notSaved(), []);
});

test("what was not deleted after all is said when another deletes it", () => {
  holding("theirs");
  ordering(["theirs"]);
  answered(["theirs"]);

  assert.deepEqual(forgetDeleted(["theirs"]), ["theirs.pdf"]);
  closeWent("theirs");
});
