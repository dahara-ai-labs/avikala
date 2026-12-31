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
const { forget, hold } = await import("../../src/avikala_app/web/corrections/held.js");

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
  /** What the window has said, what is chosen, and the move that it is on. */
  const window = { words: [], chosen: { page: 1, at: 0 }, move: null };
  /** @type {Promise<void> | undefined} */
  let held;
  const send = async (url) => {
    // What is kept is fetched by the path itself; the looks carry a question.
    if (held && url.endsWith("/corrections")) await held;
    return { status: 200, json: async () => fileOf(server.reading) };
  };
  const host = {
    chosen: () => window.chosen,
    choose() {},
    elementAt: () => ELEMENT,
    current: () => null,
    step() {},
    redraw() {},
    say: (words) => window.words.push(words),
    announceNext() {},
    focus() {},
    showText() {},
    name: () => "d.pdf",
    find: () => ({ page: 1, element: ELEMENT }),
    lost() {},
    ended: () => false,
    reopen() {},
    stay() {},
    going: () => window.move,
  };
  forget(id);
  const fixes = correcting({ send, key: "k", id, host });
  fixes.load();
  await settle();
  /** Hold back what is fetched from here on; the way to let it through. */
  const hold = () => {
    let release = () => {};
    held = new Promise((done) => {
      release = () => {
        held = undefined;
        done();
      };
    });
    return release;
  };
  /** Set the window on its way; the way to bring it there. */
  const move = () => {
    let arrive = () => {};
    window.move = new Promise((done) => {
      arrive = () => {
        window.move = null;
        done(true);
      };
    });
    return arrive;
  };
  return { fixes, server, hold, window, move };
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

test("what is entered while another reading's changes are fetched is noted, with its place and a button to copy it", async () => {
  const { fixes, server, hold } = await opened("six");
  fixes.change();
  fixes.editing(ELEMENT).typed(0, "Entered too late to be kept.");

  server.reading = 2;
  const release = hold();
  fixes.check();
  await settle();
  // Still being fetched: Enter, then leaving.
  fixes.save();
  fixes.close();
  release();
  await settle();
  await settle();

  const note = said(fixes.trouble());
  assert.match(note, /Page 1, paragraph/);
  assert.match(note, /Entered too late to be kept\./);
  assert.match(note, /Copy/);
  assert.equal(fixes.typing(), false);
  assert.deepEqual(fixes.entries(), []);
  assert.equal(fixes.unsaved(), false, "nothing is left to be saved");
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

test("what a key waits for is let go of with a word when the document is read anew", async () => {
  const { fixes, hold, window, server } = await opened("seven");
  server.reading = 2;
  const release = hold();
  fixes.check();
  await settle();
  fixes.change();
  assert.equal(fixes.waiting(), true);

  fixes.reset();

  assert.equal(fixes.waiting(), false);
  assert.match(window.words.join(" "), /while the document is read/);
  release();
  await settle();
  await settle();
  assert.equal(fixes.typing(), false, "no field is opened later");
});

test("what a key waits for is not done on another reading than it was pressed on", async () => {
  const { fixes, server, window, move } = await opened("eight");
  // Nothing is shown yet: the window is on its way to the first place.
  window.chosen = null;
  const arrive = move();
  fixes.change();

  server.reading = 2;
  fixes.check();
  await settle();
  await settle();
  window.chosen = { page: 1, at: 0 };
  arrive();
  await settle();

  assert.equal(fixes.typing(), false);
  assert.equal(fixes.waiting(), false);
  assert.match(window.words.join(" "), /was read again/);
});

const CHANGE = {
  place: { element: "q", block: 1 },
  read: "Some words",
  now: "Put right in the first reading.",
  at: "2026-11-15T00:00:00Z",
};

/**
 * A view whose first fetch of what is kept is answered with what there was when
 * it was asked for, and arrives when it is let through; a look is answered at
 * once. The first reading has one change.
 */
function openedLate(id, first = 200) {
  const server = { reading: 1 };
  const said = [];
  let release = () => {};
  let fetched = 0;
  const send = async (url) => {
    const reading = server.reading;
    const kept = { ...fileOf(reading), corrections: reading === 1 ? [CHANGE] : [] };
    let status = 200;
    if (url.endsWith("/corrections")) {
      fetched += 1;
      if (fetched === 1) {
        status = first;
        await new Promise((done) => {
          release = () => done(undefined);
        });
      }
    }
    return { status, json: async () => (status === 200 ? kept : {}) };
  };
  const host = {
    chosen: () => ({ page: 1, at: 0 }),
    choose() {},
    elementAt: () => ELEMENT,
    current: () => null,
    step() {},
    redraw() {},
    say: (words) => said.push(words),
    announceNext() {},
    focus() {},
    showText() {},
    name: () => "d.pdf",
    find: () => ({ page: 1, element: ELEMENT }),
    lost() {},
    ended: () => false,
    reopen() {},
    stay() {},
    going: () => null,
  };
  forget(id);
  const fixes = correcting({ send, key: "k", id, host });
  fixes.load();
  /** Another reading ends, the window learns of it, and then the answer comes. */
  const overtaken = async () => {
    fixes.check();
    await settle();
    release();
    for (let turn = 0; turn < 6; turn += 1) await settle();
  };
  return { fixes, server, said, overtaken };
}

test("what was fetched of the reading before is not left on the new one", async () => {
  const { fixes, server, overtaken } = openedLate("ten");

  server.reading = 2;
  await overtaken();

  assert.deepEqual(fixes.entries(), []);
});

test("what a key waits for is let go of where another reading ended meanwhile", async () => {
  const { fixes, server, said, overtaken } = openedLate("eleven");
  fixes.change();

  server.reading = 2;
  await overtaken();

  assert.equal(fixes.typing(), false);
  assert.equal(fixes.waiting(), false);
  assert.match(said.join(" "), /was read again/);
});

test("a look at the same reading while it is fetched takes nothing from a key", async () => {
  const { fixes, overtaken } = openedLate("twelve");
  fixes.change();

  await overtaken();

  assert.equal(fixes.typing(), true);
  assert.equal(fixes.entries().length, 1);
});

test("what was asked for while the document was read is fetched again once it is", async () => {
  const { fixes, server, overtaken } = openedLate("thirteen", 409);

  server.reading = 2;
  await overtaken();

  fixes.change();
  assert.equal(fixes.typing(), true, "it can be corrected");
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
    ended: () => false,
    reopen() {},
    stay() {},
    going: () => null,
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

test("a key acts on what is shown, though the window is on its way elsewhere", async () => {
  const { fixes, move } = await opened("nine");
  move();

  fixes.change();

  assert.equal(fixes.typing(), true);
  assert.equal(fixes.waiting(), false);
});

test("of an app that keeps nothing and has stopped, what is held is not said to be saved later", () => {
  const kept = { state: { unsaved: true }, use() {} };
  for (const [ended, words] of [
    [false, /What you changed before is not saved yet/],
    [true, /What you changed before is not saved, and cannot be\./],
  ]) {
    hold("held-one", "d.pdf", "k", kept);
    const host = {
      chosen: () => null,
      redraw() {},
      say() {},
      name: () => "d.pdf",
      ended: () => ended,
    };
    const fixes = correcting({
      send: async () => ({}),
      key: "k",
      id: "held-one",
      host,
    });

    assert.match(said(fixes.trouble()), words);
    if (ended) assert.doesNotMatch(said(fixes.trouble()), /not saved yet/);
    forget("held-one");
  }
});
