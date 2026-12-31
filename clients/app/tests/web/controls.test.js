// Characters that reorder text are shown, not obeyed: they can make a number look
// like another (C310).

import assert from "node:assert/strict";
import { test } from "node:test";
import { pieces } from "../../src/avikala_app/web/text/controls.js";

test("each character that reorders text is named where it stands", () => {
  assert.deepEqual(pieces("12\u202e043\u202c €"), [
    "12",
    { mark: "RLO" },
    "043",
    { mark: "PDF" },
    " €",
  ]);
  assert.deepEqual(pieces("\u2066a\u2069"), [{ mark: "LRI" }, "a", { mark: "PDI" }]);
});

test("text from right to left is left as it is", () => {
  const arabic = "\u0645\u062e\u0628\u0632\u200f 12\u200e";

  assert.deepEqual(pieces(arabic), [arabic]);
  assert.deepEqual(pieces(""), []);
});

test("what is not seen is named by its number: no width, and tags", () => {
  assert.deepEqual(pieces("12\u200b,000\u2060\ufeff"), [
    "12",
    { mark: "U+200B" },
    ",000",
    { mark: "U+2060" },
    { mark: "U+FEFF" },
  ]);
  assert.deepEqual(pieces("ok\u{e0041}\u{e007f}"), [
    "ok",
    { mark: "U+E0041" },
    { mark: "U+E007F" },
  ]);
  assert.deepEqual(pieces("\u2062"), [{ mark: "U+2062" }]);
});

test("the joiners that words are written with, and the flags, are left", () => {
  // Hindi and Bengali are written with the two joiners.
  const joined = "\u0915\u094d\u200d\u0937 \u09b0\u200c\u09cd\u09af";
  const wales = "\u{1f3f4}\u{e0067}\u{e0062}\u{e0077}\u{e006c}\u{e0073}\u{e007f}";

  assert.deepEqual(pieces(joined), [joined]);
  assert.deepEqual(pieces(`a ${wales} b`).join(""), `a ${wales} b`);
  assert.ok(pieces(wales).every((piece) => typeof piece === "string"));
});
