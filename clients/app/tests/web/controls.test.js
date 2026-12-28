// Characters that reorder text are shown, not obeyed: they can make a number look
// like another (C310).

import assert from "node:assert/strict";
import { test } from "node:test";
import { pieces } from "../../src/slm_ocr_app/web/text/controls.js";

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
