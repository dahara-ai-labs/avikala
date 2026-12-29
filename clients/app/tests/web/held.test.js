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
  stillThere,
  unanswered,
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

test("a delete that got no answer is forgotten once the app has the document again", () => {
  holding("lost");
  ordering(["lost"]);
  unanswered(["lost"]);
  stillThere(["lost"]);

  assert.deepEqual(forgetDeleted(["lost"]), ["lost.pdf"]);
  closeWent("lost");
});

test("one that got no answer and is gone went on the person's word", () => {
  holding("done");
  ordering(["done"]);
  unanswered(["done"]);

  assert.deepEqual(forgetDeleted(["done"]), []);
});

test("the document that is listed while its delete is unanswered is still to go", () => {
  holding("way");
  ordering(["way"]);
  stillThere(["way"]);

  assert.deepEqual(forgetDeleted(["way"]), []);
});
