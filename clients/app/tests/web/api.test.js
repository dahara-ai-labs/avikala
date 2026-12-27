// The key of this start of the app, and the one call the shell makes (C313).

import assert from "node:assert/strict";
import { test } from "node:test";
import { askState, takeKey } from "../../src/slm_ocr_app/web/api.js";

/** The parts of a browser tab that `takeKey` uses. */
function tab(address) {
  const location = new URL(address);
  const kept = new Map();
  const replaced = [];
  return {
    location,
    replaced,
    history: {
      state: null,
      replaceState: (_state, _title, to) => {
        replaced.push(to);
        location.href = new URL(to, location).href;
      },
    },
    storage: {
      getItem: (name) => kept.get(name) ?? null,
      setItem: (name, value) => kept.set(name, value),
    },
  };
}

test("the key is taken out of the address bar and kept for the tab", () => {
  const app = tab("http://127.0.0.1:5000/#token=abc-_123");

  assert.equal(takeKey(app.location, app.history, app.storage), "abc-_123");
  assert.equal(app.location.href, "http://127.0.0.1:5000/");
  assert.deepEqual(app.replaced, ["/"]);
  // Loaded again, the address has none.
  assert.equal(takeKey(app.location, app.history, app.storage), "abc-_123");
  assert.equal(app.replaced.length, 1);
});

test("a key in the address takes the place of the one that was kept", () => {
  const app = tab("http://127.0.0.1:5000/#token=old");
  takeKey(app.location, app.history, app.storage);
  app.location.hash = "token=new";

  assert.equal(takeKey(app.location, app.history, app.storage), "new");
  assert.equal(app.location.hash, "");
});

test("a tab that was never given a key has none", () => {
  const app = tab("http://127.0.0.1:5000/#somewhere");

  assert.equal(takeKey(app.location, app.history, app.storage), null);
  assert.deepEqual(app.replaced, []);
});

const STATE = { version: "1", engine: { state: "ready" } };

/** A `fetch` that keeps what it was asked and answers as told. */
function answering(status, body = STATE) {
  const asked = [];
  const fetch = async (path, options) => {
    asked.push({ path, options });
    return new Response(JSON.stringify(body), { status });
  };
  return { asked, fetch };
}

test("the state is asked for with the key in a header and nowhere else", async () => {
  const server = answering(200);

  assert.deepEqual(await askState("secret", server.fetch), {
    kind: "state",
    state: STATE,
  });
  const [{ path, options }] = server.asked;
  assert.equal(path, "/api/state");
  assert.equal(options.headers.Authorization, "Bearer secret");
  assert.equal(options.referrerPolicy, "no-referrer");
});

test("with no key nothing is asked", async () => {
  const server = answering(200);

  assert.deepEqual(await askState(null, server.fetch), { kind: "no_key" });
  assert.deepEqual(server.asked, []);
});

test("a key the server refuses is no key", async () => {
  const server = answering(401);

  assert.deepEqual(await askState("old", server.fetch), { kind: "no_key" });
});

test("a server that does not answer, or answers with an error, is gone", async () => {
  const unreachable = async () => {
    throw new TypeError("Failed to fetch");
  };

  assert.deepEqual(await askState("key", unreachable), { kind: "gone" });
  assert.deepEqual(await askState("key", answering(500).fetch), { kind: "gone" });
  const garbled = async () => new Response("<html>", { status: 200 });
  assert.deepEqual(await askState("key", garbled), { kind: "gone" });
});
