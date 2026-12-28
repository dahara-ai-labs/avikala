// The changes of one document in the browser: taken back and made again, saved as
// they are made, and put together with another window's (14.8).

import assert from "node:assert/strict";
import { test } from "node:test";
import { put } from "../../src/slm_ocr_app/web/corrections/model.js";
import { session } from "../../src/slm_ocr_app/web/corrections/session.js";

const AT = "2027-01-05T10:12:00Z";
const FILE = {
  schema_version: "1.0.0",
  document: `sha256:${"1".repeat(64)}`,
  result: `sha256:${"2".repeat(64)}`,
  revision: 1,
  corrections: [],
};
const answer = (status, body) => new Response(JSON.stringify(body), { status });
const place = (block) => ({ element: "p", block });
const typed = (entries, block, now) => put(entries, place(block), "", now, AT);

function served(...answers) {
  const sent = [];
  const send = async (_, init) => {
    sent.push(init.body && JSON.parse(init.body));
    return answers.shift() ?? answer(200, { revision: sent.length + 1 });
  };
  return { send, sent };
}

async function started(server) {
  const kept = session({ send: server.send, key: "k", id: "d", changed: () => {} });
  await kept.load();
  return kept;
}

test("a change is saved as it is made, and taken back and made again", async () => {
  const server = served(answer(200, FILE));
  const kept = await started(server);
  await kept.change(typed(kept.entries, 1, "a"));
  assert.equal(kept.canUndo, true);
  await kept.undo();
  assert.deepEqual(server.sent.at(-1).corrections, []);
  await kept.redo();
  assert.equal(server.sent.at(-1).corrections[0].now, "a");
  assert.equal(kept.state.status, "saved");
});

test("what is kept already stands when the page is opened", async () => {
  const before = typed([], 1, "kept");
  const server = served(answer(200, { ...FILE, corrections: before }));
  const kept = await started(server);

  assert.deepEqual(kept.entries, before);
  assert.equal(kept.canUndo, false);
});

test("both windows' changes are kept, and where they clash it is said", async () => {
  const theirs = typed(typed([], 1, "theirs"), 2, "theirs too");
  const server = served(
    answer(200, FILE),
    answer(409, {
      error: "Saved from another window.",
      current: { ...FILE, revision: 4, corrections: theirs },
    }),
  );
  const kept = await started(server);
  await kept.change(typed(typed([], 1, "mine"), 3, "mine alone"));
  assert.equal(kept.state.status, "conflict");

  const clashes = await kept.keepBoth();

  assert.deepEqual(
    kept.entries.map((entry) => entry.now),
    ["theirs", "theirs too", "mine alone"],
  );
  assert.deepEqual(
    clashes.map((clash) => clash.entry.now),
    ["mine"],
  );
  assert.equal(server.sent.at(-1).revision, 4);
  assert.equal(kept.state.status, "saved");
});

test("or the other window's alone, which is then sent nowhere", async () => {
  const theirs = typed([], 1, "theirs");
  const server = served(
    answer(200, FILE),
    answer(409, { current: { ...FILE, revision: 4, corrections: theirs } }),
  );
  const kept = await started(server);
  await kept.change(typed([], 1, "mine"));
  await kept.useTheirs();

  assert.deepEqual(kept.entries, theirs);
  assert.equal(kept.state.status, "saved");
  assert.equal(server.sent.length, 2);
});

test("after both were kept, undo takes back only what was done here", async () => {
  const theirs = typed([], 2, "theirs");
  const server = served(
    answer(200, FILE),
    answer(409, {
      error: "Saved from another window.",
      current: { ...FILE, revision: 4, corrections: theirs },
    }),
  );
  const kept = await started(server);
  await kept.change(typed(kept.entries, 1, "mine"));
  await kept.keepBoth();

  await kept.undo();

  assert.deepEqual(
    server.sent.at(-1).corrections.map((entry) => entry.now),
    ["theirs"],
  );
  assert.equal(kept.canUndo, false);
});

test("a second look while the first is loading wipes nothing done since", async () => {
  const another = { ...FILE, result: `sha256:${"3".repeat(64)}` };
  /** The requests that wait, each answered when the test says. */
  const waiting = [];
  const send = (_, init) =>
    new Promise((done) => {
      waiting.push({ init, done: (body) => done(answer(200, body)) });
    });
  const settle = () => new Promise((done) => setImmediate(done));
  /** Answer every request there is that `which` picks. */
  const answered = async (body, which = () => true) => {
    for (const one of waiting.filter(which)) {
      waiting.splice(waiting.indexOf(one), 1);
      one.done(body);
    }
    await settle();
  };
  const kept = session({ send, key: "k", id: "d", changed: () => {} });
  kept.load();
  await answered(FILE);

  // The pages of another reading arrive one by one, and each has a look.
  kept.check();
  kept.check();
  const [first, second] = waiting.splice(0, 2);
  first.done(another);
  await settle();
  // The first look found it and loads it, and the second is answered before
  // that is done.
  second.done(another);
  await settle();
  const [load, ...more] = waiting.splice(0);
  load.done(another);
  await settle();
  kept.change(typed(kept.entries, 1, "a"));
  for (const late of more) late.done(another);
  await settle();
  await answered({ revision: 2 });

  assert.deepEqual(
    kept.entries.map((entry) => entry.now),
    ["a"],
  );
});
