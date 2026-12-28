// What is cut for its size says so: a long text, and the characters that reorder
// text where there are very many of them.

import assert from "node:assert/strict";
import { test } from "node:test";
import { pieces } from "../../src/slm_ocr_app/web/text/controls.js";
import { cutText, told } from "../../src/slm_ocr_app/web/text/limits.js";

test("a text within the limit is left as it is", () => {
  assert.deepEqual(cutText("Rent", 4), { text: "Rent", left: 0 });
});

test("a longer one is cut, and says how much is left out", () => {
  assert.deepEqual(cutText("Rent for March", 4), { text: "Rent", left: 10 });
  // A character of two units is not cut in half.
  assert.deepEqual(cutText("ab😀cd", 3), { text: "ab", left: 4 });
});

test("counts are written with their thousands apart", () => {
  assert.equal(told(1_000_000), "1,000,000");
});

test("very many reordering characters are written out, and none is left", () => {
  const found = pieces("a‮b".repeat(10_000));

  assert.equal(found.length, 1);
  assert.equal(found[0], "a[RLO]b".repeat(10_000));
});

test("a few are each a mark of their own", () => {
  assert.deepEqual(pieces("a‮b"), ["a", { mark: "RLO" }, "b"]);
});
