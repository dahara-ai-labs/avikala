// What an answer changes is drawn only once a press is over, and its click has
// come: after a tap the click follows the letting go in a task of its own.

import assert from "node:assert/strict";
import { test } from "node:test";
import { afterPress } from "../../src/avikala_app/web/press.js";

/** A page that hears of presses, and what was drawn and pressed on it, in order.
 * @param {import("node:test").TestContext} t */
function page(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const heard = new EventTarget();
  globalThis.addEventListener = heard.addEventListener.bind(heard);
  t.after(() => Reflect.deleteProperty(globalThis, "addEventListener"));
  /** @type {string[]} */
  const log = [];
  const draw = afterPress(() => log.push("drawn"), new AbortController().signal);
  heard.addEventListener("click", () => log.push("click"));
  /** @param {string} type */
  const event = (type) => heard.dispatchEvent(new Event(type));
  /** @param {number} ms */
  const pass = (ms) => t.mock.timers.tick(ms);
  return { log, draw, event, pass };
}

test("a tap's click comes before what was held is drawn", (t) => {
  const { log, draw, event, pass } = page(t);

  event("pointerdown");
  draw();
  event("pointerup");
  // Tasks of the browser's own may run before it dispatches the click.
  pass(50);
  assert.deepEqual(log, []);
  event("click");
  pass(1);

  assert.deepEqual(log, ["click", "drawn"]);
});

test("a press that ends without a click does not hold the drawing for long", (t) => {
  const { log, draw, event, pass } = page(t);

  event("pointerdown");
  draw();
  event("pointerup");
  pass(500);

  assert.deepEqual(log, ["drawn"]);
});

test("a press that is taken away, or never ends, does not hold it either", (t) => {
  const { log, draw, event, pass } = page(t);

  for (const end of ["pointercancel", "contextmenu", "dragend", "blur"]) {
    event("pointerdown");
    draw();
    event(end);
    pass(1);
    assert.deepEqual(log.splice(0), ["drawn"], end);
  }
  event("pointerdown");
  draw();
  pass(1600);
  assert.deepEqual(log, ["drawn"]);
});

test("with no pointer down it is drawn at once", (t) => {
  const { log, draw, event } = page(t);

  // As a key or a screen reader presses: a click alone.
  event("click");
  draw();

  assert.deepEqual(log, ["click", "drawn"]);
});
