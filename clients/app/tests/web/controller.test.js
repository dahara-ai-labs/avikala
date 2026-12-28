// Correcting as the document view drives it (14.8), where the reading that is
// corrected is replaced: nothing typed goes without a word.

import assert from "node:assert/strict";
import { test } from "node:test";

// What the templates of the controller need of a browser to be made.
globalThis.document = /** @type {Document} */ (
  /** @type {unknown} */ ({
    createTreeWalker: () => ({}),
    createComment: () => ({}),
  })
);
const { correcting } = await import(
  "../../src/avikala_app/web/corrections/controller.js"
);
const { forget } = await import("../../src/avikala_app/web/corrections/held.js");

const ELEMENT = {
  id: "q",
  type: "paragraph",
  status: "succeeded",
  blocks: [{ kind: "text", runs: [{ text: "Some words" }] }],
};
const fileOf = (reading) => ({
  schema_version: "1.0.0",
  document: `sha256:${"1".repeat(64)}`,
  result: `sha256:${String(reading).padStart(64, "0")}`,
  revision: 1,
  corrections: [],
});

const settle = () => new Promise((done) => setImmediate(done));

/** The words of a template, its parts run together. */
function said(template) {
  if (Array.isArray(template)) return template.map(said).join(" ");
  if (template?.strings)
    return [template.strings.join(" "), ...template.values.map(said)].join(" ");
  return typeof template === "string" ? template : "";
}

/** A view with one part that is chosen, over a server of one reading at a time. */
async function opened(id) {
  const server = { reading: 1 };
  const send = async () => ({
    status: 200,
    json: async () => fileOf(server.reading),
  });
  const host = {
    chosen: () => ({ page: 1, at: 0 }),
    choose() {},
    elementAt: () => ELEMENT,
    current: () => null,
    step() {},
    redraw() {},
    say() {},
    announceNext() {},
    focus() {},
    showText() {},
    name: () => "d.pdf",
    find: () => ({ page: 1, element: ELEMENT }),
    lost() {},
    stay() {},
  };
  forget(id);
  const fixes = correcting({ send, key: "k", id, host });
  fixes.load();
  await settle();
  return { fixes, server };
}

test("what is being typed when another reading is found is said, not carried over", async () => {
  const { fixes, server } = await opened("one");
  fixes.change();
  fixes.editing(ELEMENT).typed(0, "Typed for the first reading.");

  server.reading = 2;
  fixes.check();
  await settle();
  await settle();

  assert.equal(fixes.typing(), false, "the field is of the reading that is gone");
  assert.match(said(fixes.trouble()), /Typed for the first reading\./);
  assert.deepEqual(fixes.entries(), []);
});

test("a look that finds the same reading leaves the field as it is", async () => {
  const { fixes } = await opened("two");
  fixes.change();
  fixes.editing(ELEMENT).typed(0, "Still being typed.");

  fixes.check();
  await settle();

  assert.equal(fixes.typing(), true);
  assert.doesNotMatch(said(fixes.trouble()), /Still being typed/);
});

/** A view over a server that answers each save as `saves` says. */
async function saving(id, saves) {
  const server = { puts: 0 };
  const send = async (_, init) => {
    if (!init.body) return { status: 200, json: async () => fileOf(1) };
    server.puts += 1;
    return saves(server.puts);
  };
  const host = {
    chosen: () => ({ page: 1, at: 0 }),
    choose() {},
    elementAt: () => ELEMENT,
    current: () => null,
    step() {},
    redraw() {},
    say() {},
    announceNext() {},
    focus() {},
    showText() {},
    name: () => "d.pdf",
    find: () => ({ page: 1, element: ELEMENT }),
    lost() {},
    stay() {},
  };
  forget(id);
  const fixes = correcting({ send, key: "k", id, host });
  fixes.load();
  await settle();
  return { fixes, server };
}

const type = (fixes, value) => {
  fixes.change();
  fixes.editing(ELEMENT).typed(0, value);
  fixes.save();
};

test("what could not be saved is sent once more before it is asked about", async () => {
  const { fixes, server } = await saving("three", (put) =>
    put === 1
      ? { status: 507, json: async () => ({ error: "Full." }) }
      : { status: 200, json: async () => ({ revision: 2 }) },
  );
  type(fixes, "Typed once.");
  await settle();

  const found = await fixes.settled();

  assert.equal(found.unsaved, false);
  assert.equal(found.changes, 1);
  assert.equal(server.puts, 2);
});

test("what was taken back while it was on its way is named as not saved", async () => {
  const { fixes } = await saving("four", () => new Promise(() => {}));
  type(fixes, "On its way.");
  fixes.undo();

  fixes.reset();

  assert.match(said(fixes.trouble()), /you had put back what was read/);
});

test("what is let go of with its reading is not sent again", async () => {
  let answer;
  const { fixes, server } = await saving(
    "five",
    () =>
      new Promise((done) => {
        answer = done;
      }),
  );
  type(fixes, "First.");
  type(fixes, "Second.");

  fixes.reset();
  answer({ status: 200, json: async () => ({ revision: 2 }) });
  await settle();

  assert.equal(server.puts, 1);
});
