// A figure as the text shows it: its kind by its layout label, what was not read of
// it, the size its picture is shown at, and the width of page picture it needs.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  isPicture,
  kindWord,
  pictureWidth,
  sentence,
  shownWidth,
} from "../../src/avikala_app/web/figure/words.js";

const figure = (label, status = "succeeded", blocks = []) => ({
  id: "p1-1",
  type: "figure",
  label,
  box: [0.1, 0.1, 0.6, 0.4],
  status,
  blocks,
});
const lettering = [{ kind: "text", runs: [{ text: "Pages per second" }] }];
const A4 = { width: 595, height: 842, unit: "point" };

test("a chart and a seal are named, and any other picture is a picture", () => {
  assert.equal(kindWord(figure("chart")), "Chart");
  assert.equal(kindWord(figure("seal")), "Seal");
  assert.equal(kindWord(figure("image")), "Picture");
  assert.equal(kindWord(figure(undefined)), "Picture");
  assert.equal(kindWord(figure("<img src=x>")), "Picture");
});

test("what was not read of it is said", () => {
  assert.equal(sentence(figure("chart")), "What this chart shows was not read.");
  assert.equal(
    sentence(figure("seal", "succeeded", lettering)),
    "Only the lettering of this seal was read, not what it shows.",
  );
  assert.equal(sentence(figure("image", "failed")), "This picture could not be read.");
  assert.equal(sentence(figure("chart", "waiting")), "This chart is not read yet.");
});

test("it is shown at about its size on the page, and no larger", () => {
  // Half the width of an A4 page, at the page's true size on a screen.
  assert.equal(Math.round(shownWidth([0.1, 0, 0.6, 1], A4)), 397);
  // A logo of a twentieth of the page is small.
  assert.equal(Math.round(shownWidth([0.1, 0, 0.15, 1], A4)), 40);
  // A picture's page in pixels counts as at most 1000 wide, and a small one as it is.
  const photo = { width: 3000, height: 4000, unit: "pixel" };
  assert.equal(shownWidth([0, 0, 0.5, 1], photo), 500);
  assert.equal(shownWidth([0, 0, 0.5, 1], { ...photo, width: 400 }), 200);
  // Never nothing.
  assert.equal(shownWidth([0.5, 0, 0.5001, 1], A4), 12);
});

test("the page's picture is asked for wide enough for the screen", () => {
  assert.equal(pictureWidth(397, 0.5, 1), 800);
  assert.equal(pictureWidth(397, 0.5, 2), 1600);
  // Within what the pipeline draws.
  assert.equal(pictureWidth(397, 0.001, 2), 3500);
  assert.equal(pictureWidth(12, 1, 1), 200);
});

test("the picture of a header or footer is a picture as one of the body is", () => {
  const part = (type, label) => ({ ...figure(label), type });
  assert.ok(isPicture(part("figure", "image")));
  assert.ok(isPicture(part("figure", undefined)));
  assert.ok(isPicture(part("page_header", "header_image")));
  assert.ok(isPicture(part("page_footer", "footer_image")));
  // Its words are a header or footer, and a label mapped to the body is not one.
  assert.equal(isPicture(part("page_header", "header")), false);
  assert.equal(isPicture(part("page_footer", "footer")), false);
  assert.equal(isPicture(part("paragraph", "header_image")), false);
  assert.equal(isPicture(part("page_footer", undefined)), false);
});
