// An entry that the app will not keep (C317) holds up nothing: it is set aside
// with a word, and the rest is saved. Nothing is set aside that the app did not
// name.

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
const { anyNote, forget, noteOf, notKept, notSaved, take } = await import(
  "../../src/avikala_app/web/corrections/held.js"
);
const { lookAt, put } = await import("../../src/avikala_app/web/corrections/model.js");
const { session } = await import("../../src/avikala_app/web/corrections/session.js");

const AT = "2027-01-05T10:12:00Z";
const place = (row) => ({ element: "t", block: 1, row, column: 2 });
const changed = (entries, row, now) => put(entries, place(row), "read", now, AT);

/** A server that keeps one file and refuses, by name, what `unfit` says. */
function server() {
  const made = {
    file: {
      schema_version: "1.0.0",
      document: `sha256:${"1".repeat(64)}`,
      result: `sha256:${"2".repeat(64)}`,
      revision: 1,
      corrections: [],
    },
    /** @type {(entry: any) => boolean} */
    unfit: (entry) => entry.now === "bad",
    /** @type {null | { status: number, body: object }} In place of an answer. */
    instead: null,
    puts: 0,
  };
  made.send = async (_url, init) => {
    const answer = (status, body) => ({ status, json: async () => body });
    if (!init.body) return answer(200, structuredClone(made.file));
    made.puts += 1;
    assert.ok(made.puts < 100, "sending never ends");
    if (made.instead) return answer(made.instead.status, made.instead.body);
    const sent = JSON.parse(init.body);
    if (sent.revision !== made.file.revision)
      return answer(409, { error: "Another saved.", current: made.file });
    const refused = sent.corrections.flatMap((entry, at) =>
      made.unfit(entry) ? [{ at, why: "It is not right." }] : [],
    );
    if (refused.length) return answer(422, { error: "Some of it is unfit.", refused });
    made.file = { ...sent, revision: made.file.revision + 1 };
    return answer(200, { revision: made.file.revision });
  };
  return made;
}

const now = (entries) => entries.map((entry) => entry.now ?? entry.finding);

async function opened(id) {
  forget(id);
  const app = server();
  const kept = session({ send: app.send, key: "k", id, changed: () => {} });
  await kept.load();
  return { app, kept };
}

test("what is refused is set aside and noted, and the rest is saved", async () => {
  const { app, kept } = await opened("rest");
  await kept.change(changed(kept.entries, 1, "one"));
  await kept.change(changed(kept.entries, 2, "bad"));
  await kept.change(changed(kept.entries, 3, "three"));

  assert.deepEqual(now(app.file.corrections), ["one", "three"]);
  assert.deepEqual(now(kept.entries), ["one", "three"]);
  assert.equal(kept.state.status, "saved");
  assert.equal(kept.state.unsaved, false);
  assert.deepEqual(
    noteOf("rest").refused.map(({ text, why }) => [text, why]),
    [["bad", "It is not right."]],
  );
  assert.deepEqual(notKept(), ["rest"]);
  assert.ok(anyNote(), "the window asks before it is closed");
});

test("neither undo nor redo brings back what was set aside", async () => {
  const { app, kept } = await opened("steps");
  await kept.change(changed(kept.entries, 1, "one"));
  await kept.change(changed(kept.entries, 1, "bad"));
  await kept.change(changed(kept.entries, 2, "two"));

  // The place shows again what is kept of it.
  assert.deepEqual(now(kept.entries), ["one", "two"]);
  for (let step = 0; step < 6; step += 1) {
    await kept.undo();
    assert.ok(!now(kept.entries).includes("bad"));
  }
  for (let step = 0; step < 6; step += 1) {
    await kept.redo();
    assert.ok(!now(kept.entries).includes("bad"));
  }
  assert.deepEqual(now(app.file.corrections), ["one", "two"]);
  assert.equal(noteOf("steps").refused.length, 1);
});

test("an answer and a change refused together are each noted", async () => {
  const { app, kept } = await opened("both");
  app.unfit = (entry) => entry.now === "bad" || "finding" in entry;
  app.instead = { status: 507, body: { error: "The disk is full." } };
  await kept.change(changed(kept.entries, 1, "bad"));
  await kept.change(lookAt(kept.entries, "f", AT));
  await kept.change(changed(kept.entries, 2, "two"));
  // A refusal that names none holds it all.
  assert.deepEqual(now(kept.entries), ["bad", "f", "two"]);
  assert.equal(kept.state.message, "The disk is full.");
  assert.equal(noteOf("both"), undefined);

  app.instead = null;
  await kept.retry();

  assert.deepEqual(now(app.file.corrections), ["two"]);
  assert.deepEqual(
    noteOf("both").refused.map(({ text }) => text),
    ["bad", ""],
  );
});

test("a refusal that names none, or one that was not sent, sets nothing aside", async () => {
  const { app, kept } = await opened("none");
  for (const body of [
    { error: "Unreadable." },
    { error: "Unreadable.", refused: [] },
    { error: "Unreadable.", refused: [{ at: 7, why: "w" }] },
  ]) {
    app.instead = { status: 422, body };
    app.puts = 0;
    await kept.change(changed(kept.entries, 1, `${app.file.revision}${body.error}`));
    await kept.retry();
    assert.equal(kept.state.status, "failed");
    assert.equal(kept.entries.length, 1);
    assert.equal(kept.state.unsaved, true);
    assert.equal(noteOf("none"), undefined);
  }
});

test("what the file holds and is named all the same is not sent for ever", async () => {
  const { app, kept } = await opened("kept");
  await kept.change(changed(kept.entries, 1, "one"));
  app.unfit = (entry) => entry.now === "one";
  await kept.change(changed(kept.entries, 2, "two"));

  assert.equal(kept.state.status, "failed");
  assert.deepEqual(now(kept.entries), ["one", "two"]);
});

/** The words of a template in the order in which they are read. */
function said(template) {
  if (Array.isArray(template)) return template.map(said).join("");
  if (template?.strings)
    return template.strings
      .map((text, at) => text + said(template.values[at]))
      .join("");
  return typeof template === "string" ? template : "";
}
const words = (template) =>
  said(template)
    .replace(/<[^>]*>/g, "")
    .replace(/\s+/g, " ");

const ELEMENT = {
  id: "q",
  type: "paragraph",
  status: "succeeded",
  blocks: [{ kind: "text", runs: [{ text: "Some words" }] }],
};
const FINDING = { id: "f", page: 1, element: "q", rows: [3], columns: [2] };

test("the note says the place, what was put there and why, also in a view opened later", async () => {
  forget("view");
  const app = server();
  app.unfit = () => true;
  const window = { current: null };
  const host = {
    chosen: () => ({ page: 1, at: 0 }),
    choose() {},
    elementAt: () => ELEMENT,
    current: () => window.current,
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
  const view = () => correcting({ send: app.send, key: "k", id: "view", host });
  const settle = () => new Promise((done) => setImmediate(done));
  const first = view();
  first.load();
  await settle();
  first.change();
  first.editing(ELEMENT).typed(0, "Typed words");
  // Left before the answer is here.
  first.close();
  await settle();
  await settle();
  assert.equal(notSaved().length, 0);
  take("view");

  const second = view();
  second.load();
  await settle();
  window.current = FINDING;
  second.right();
  await settle();
  await settle();

  const note = words(second.trouble());
  assert.match(note, /Page 1, paragraph: you had put Typed words\. It is not right\./);
  assert.match(
    note,
    /Page 1, row 3, column 2: your answer, “Right as read”, was not kept\./,
  );
  assert.match(note, /Copy/);
  assert.doesNotMatch(note, /Correction|finding|other changes are saved/i);
  assert.equal(second.atRisk(), true);
});
