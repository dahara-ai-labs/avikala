// Saving at once, without a button, and a clear word if it fails (14.8).

import assert from "node:assert/strict";
import { test } from "node:test";
import { saver } from "../../src/slm_ocr_app/web/corrections/save.js";

const entry = (now) => ({
  place: { element: "p1-3", block: 1 },
  read: "",
  now,
  at: "2027-01-05T10:12:00Z",
});
const FILE = {
  schema_version: "1.0.0",
  document: `sha256:${"1".repeat(64)}`,
  result: `sha256:${"2".repeat(64)}`,
  revision: 1,
  corrections: [],
};

const answer = (status, body) => new Response(JSON.stringify(body), { status });

/** A server that gives these answers in turn, and keeps what was sent. */
function served(...answers) {
  const sent = [];
  const send = async (path, init) => {
    sent.push({ path, init, body: init.body && JSON.parse(init.body) });
    const next = answers.shift();
    if (next instanceof Error) throw next;
    return typeof next === "function" ? next() : next;
  };
  return { send, sent };
}

const made = (server) =>
  saver({ send: server.send, key: "k", id: "statement", changed: () => {} });

test("a change is sent whole, with the key and the revision last seen", async () => {
  const server = served(answer(200, FILE), answer(200, { revision: 2 }));
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  const [, put] = server.sent;
  assert.equal(put.path, "/api/documents/statement/corrections");
  assert.equal(put.init.method, "PUT");
  assert.equal(put.init.headers.Authorization, "Bearer k");
  assert.equal(put.init.headers["Content-Type"], "application/json");
  const { sends, ...sent } = put.body;
  assert.deepEqual(sent, { ...FILE, corrections: [entry("a")] });
  assert.equal(sends.length, 1, "the save names itself");
  assert.equal(kept.state.status, "saved");
  assert.equal(kept.state.unsaved, false);
});

test("one is sent at a time, and then only the latest", async () => {
  let release;
  const held = new Promise((done) => {
    release = done;
  });
  const server = served(
    answer(200, FILE),
    () => held.then(() => answer(200, { revision: 2 })),
    answer(200, { revision: 3 }),
  );
  const kept = made(server);
  await kept.load();
  const first = kept.keep([entry("a")]);
  kept.keep([entry("b")]);
  const last = kept.keep([entry("c")]);
  assert.equal(kept.state.status, "saving");
  assert.equal(kept.state.unsaved, true);
  release();
  await Promise.all([first, last]);

  assert.equal(server.sent.length, 3);
  assert.equal(server.sent[2].body.revision, 2);
  assert.deepEqual(server.sent[2].body.corrections, [entry("c")]);
  assert.equal(kept.state.unsaved, false);
});

test("what could not be saved is said in the app's words, and kept", async () => {
  const server = served(
    answer(200, FILE),
    answer(507, { error: "The change was not saved: the disk is full." }),
    new TypeError("no answer"),
    answer(200, FILE),
    answer(200, { revision: 2 }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  assert.equal(kept.state.status, "failed");
  assert.equal(kept.state.message, "The change was not saved: the disk is full.");
  assert.equal(kept.state.unsaved, true);
  assert.deepEqual(kept.state.entries, [entry("a")]);

  await kept.retry();
  assert.match(kept.state.message, /does not answer/);
  await kept.retry();
  assert.equal(kept.state.status, "saved");
  // The file was asked first, as it was not known what it holds.
  assert.equal(server.sent[3].init.method, undefined);
  assert.deepEqual(server.sent[4].body.corrections, [entry("a")]);
});

test("a save another window made first is not overwritten", async () => {
  const theirs = { ...FILE, revision: 5, corrections: [entry("theirs")] };
  const server = served(
    answer(200, FILE),
    answer(409, { error: "Saved from another window.", current: theirs }),
    answer(200, { revision: 6 }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("mine")]);

  assert.equal(kept.state.status, "conflict");
  assert.deepEqual(kept.state.theirs, [entry("theirs")]);
  assert.deepEqual(kept.state.entries, [entry("mine")]);
  // Nothing is sent over it until the person has said what to keep.
  await kept.keep([entry("mine too")]);
  await kept.retry();
  assert.equal(server.sent.length, 2);

  await kept.resolve([entry("both")]);
  assert.equal(server.sent[2].body.revision, 5);
  assert.equal(kept.state.status, "saved");
});

test("a file that cannot be read is said, and nothing is saved over it", async () => {
  const server = served(answer(500, { error: "The corrections cannot be read." }));
  const kept = made(server);
  await kept.load();

  assert.equal(kept.state.status, "unread");
  assert.equal(
    kept.state.message,
    "What you changed before could not be loaded, so it is not shown. The corrections cannot be read.",
  );
  await kept.keep([entry("a")]);
  assert.equal(server.sent.length, 1);
  assert.equal(kept.state.unsaved, true);
});

test("a document read again is said, and nothing of the old reading is sent", async () => {
  const other = { ...FILE, result: `sha256:${"3".repeat(64)}`, revision: 1 };
  const server = served(
    answer(200, FILE),
    answer(409, { error: "Read again.", current: other }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  assert.equal(kept.state.status, "stale");
  assert.equal(kept.state.message, "Read again.");
  await kept.resolve([entry("a")]);
  await kept.retry();
  assert.equal(server.sent.length, 2);
});

/** The file as it is after the save that was sent `at` in turn was written. */
const after = (server, at, corrections, more = []) =>
  answer(200, {
    ...FILE,
    revision: 2 + more.length,
    corrections,
    sends: [...server.sent[at].body.sends, ...more],
  });

test("a save whose answer was lost, and was written, is taken as saved", async () => {
  const server = served(answer(200, FILE), new TypeError("lost"), () =>
    after(server, 1, [entry("a")]),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);
  assert.equal(kept.state.status, "failed");
  assert.equal(kept.state.unsaved, true);

  await kept.retry();

  assert.equal(kept.state.status, "saved");
  assert.equal(kept.state.unsaved, false);
  assert.equal(server.sent.length, 3, "nothing more is sent");
});

test("after a lost answer, taking the change back is saved before it is said", async () => {
  const server = served(
    answer(200, FILE),
    new TypeError("lost"),
    () => after(server, 1, [entry("a")]),
    answer(200, { revision: 3 }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  // What stands here is what was kept before: the file may hold the change.
  const taken = kept.keep(kept.state.base);
  assert.equal(kept.state.unsaved, true);
  await taken;

  assert.equal(server.sent.length, 4);
  assert.deepEqual(server.sent[3].body.corrections, []);
  assert.equal(server.sent[3].body.revision, 2);
  assert.equal(kept.state.status, "saved");
});

test("after a lost answer that never arrived, taking it back sends once", async () => {
  const server = served(
    answer(200, FILE),
    new TypeError("lost"),
    answer(200, FILE),
    answer(200, { revision: 2 }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);
  await kept.keep(kept.state.base);

  // One more save, so that the late one can no longer be written.
  assert.equal(server.sent.length, 4);
  assert.deepEqual(server.sent[3].body.corrections, []);
  assert.equal(kept.state.status, "saved");
  assert.equal(kept.state.unsaved, false);
});

test("what another window saved after a lost answer is not written over", async () => {
  const server = served(answer(200, FILE), new TypeError("lost"), () =>
    after(server, 1, [entry("a"), entry("theirs")], ["another"]),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);
  await kept.keep(kept.state.base);

  assert.equal(server.sent.length, 3);
  assert.equal(kept.state.status, "conflict");
  assert.equal(kept.state.unsaved, true);
  // What was written from here is known to be in what the other saved.
  assert.deepEqual(kept.state.base, [entry("a")]);
});

test("what could not be loaded is loaded again, and then with the new key", async () => {
  const server = served(
    new TypeError("gone"),
    answer(200, { ...FILE, corrections: [entry("kept")] }),
    answer(200, { revision: 2 }),
  );
  const kept = made(server);
  await kept.load();
  assert.equal(kept.state.status, "unread");
  assert.equal(kept.state.silent, true);
  assert.match(kept.state.message, /could not be loaded/);

  kept.use("another");
  await kept.load();
  await kept.keep([entry("b")]);

  assert.equal(kept.state.status, "saved");
  assert.equal(server.sent.at(-1).init.headers.Authorization, "Bearer another");
});

test("a document of which nothing is read has nothing to correct, and no alarm", async () => {
  for (const status of [404, 409]) {
    const server = served(answer(status, { error: "Nothing to correct." }));
    const kept = made(server);
    await kept.load();

    assert.equal(kept.state.status, "none");
    await kept.keep([entry("a")]);
    assert.equal(server.sent.length, 1, "nothing is sent over what is not known");
  }
});

test("a save refused because the document is being read anew is not tried again", async () => {
  const server = served(
    answer(200, FILE),
    answer(409, { error: "This document is being read, so nothing was saved." }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  assert.equal(kept.state.status, "stale");
  assert.match(kept.state.message, /is being read/);
  assert.equal(kept.state.unsaved, true);
  await kept.retry();
  assert.equal(server.sent.length, 2);
});

test("a save of a document that is only not there is held, and can be sent again", async () => {
  const server = served(
    answer(200, FILE),
    answer(404, { error: "there is no such thing here" }),
    answer(200, { revision: 2 }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  assert.equal(kept.state.status, "failed");
  assert.match(kept.state.message, /not there just now/);
  assert.equal(kept.state.unsaved, true);
  await kept.retry();
  assert.equal(kept.state.status, "saved");
});

test("a save of a document that was deleted says so, and is not sent again", async () => {
  const server = served(
    answer(200, FILE),
    answer(410, { error: "This document was deleted." }),
  );
  const kept = made(server);
  await kept.load();
  await kept.keep([entry("a")]);

  assert.equal(kept.state.status, "deleted");
  assert.equal(kept.state.unsaved, true);
  await kept.retry();
  await kept.keep([entry("b")]);
  assert.equal(server.sent.length, 2);
});

test("a reading that is another is said where something is unsaved, else taken up", async () => {
  const other = { ...FILE, result: `sha256:${"3".repeat(64)}` };
  const clean = served(answer(200, FILE), answer(200, other));
  const first = made(clean);
  await first.load();
  assert.equal(await first.check(), true, "to be loaded anew");
  assert.equal(first.state.status, "loading");
  assert.deepEqual(first.state.entries, []);

  const dirty = served(
    answer(200, FILE),
    answer(507, { error: "Full." }),
    answer(200, other),
  );
  const second = made(dirty);
  await second.load();
  await second.keep([entry("a")]);
  assert.equal(await second.check(), false);
  assert.equal(second.state.status, "stale");
  assert.match(second.state.message, /read again/);
});

test("what is on its way can be waited for", async () => {
  let release;
  const held = new Promise((done) => {
    release = done;
  });
  const server = served(answer(200, FILE), () =>
    held.then(() => answer(200, { revision: 2 })),
  );
  const kept = made(server);
  await kept.load();
  await kept.settled();
  kept.keep([entry("a")]);
  let settled = false;
  const waited = kept.settled().then(() => {
    settled = true;
  });
  await Promise.resolve();
  assert.equal(settled, false);
  release();
  await waited;
  assert.equal(kept.state.unsaved, false);
});

test("an answer with nothing in it says that there is nothing to correct", async () => {
  const server = served(new Response(null, { status: 204 }));
  const kept = made(server);
  await kept.load();

  assert.equal(kept.state.status, "none");
});
