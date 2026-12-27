// What the shell says for each thing it can know, and when it asks again.

import assert from "node:assert/strict";
import { test } from "node:test";
import { askAgainIn, headline, screen } from "../../src/slm_ocr_app/web/state.js";

function engine(state, more = {}) {
  return {
    kind: "state",
    state: {
      engine: { state, host: "127.0.0.1:18080", on_this_computer: true, ...more },
    },
  };
}

const ELSEWHERE = { host: "gpu.example:443", on_this_computer: false };

/** Every word of a screen. */
function words(known) {
  const { status, remote, cover } = screen(known);
  const title = cover?.title.map((line) => line.join("")).join(" ");
  return [status?.words, remote, title, cover?.lead, cover?.note]
    .filter(Boolean)
    .join(" ");
}

test("with an engine here, nothing leaves the computer", () => {
  const { status, remote, cover } = screen(engine("ready"));

  assert.deepEqual(status, {
    sign: "here",
    words: "Everything is read on this computer, and nothing leaves it.",
  });
  assert.equal(remote, null);
  assert.equal(cover.command, undefined);
});

for (const state of ["ready", "not_answering"]) {
  test(`an engine elsewhere that is ${state} is always named`, () => {
    const found = screen(engine(state, ELSEWHERE));

    assert.equal(
      found.remote,
      "Pictures of the regions of a document go to gpu.example:443.",
    );
    assert.doesNotMatch(words(engine(state, ELSEWHERE)), /nothing leaves/);
  });
}

test("with no engine it shows the command that starts one", () => {
  const known = engine("none", { command: "just mac-engine glm-ocr" });
  const { status, cover } = screen(known);

  assert.equal(status.words, "No engine is running.");
  assert.equal(cover.command, "just mac-engine glm-ocr");
  assert.match(cover.note, /2\.3 GB/);
  assert.match(cover.lead, /this page will notice/);
});

test("where no command starts one, it says how to name an engine", () => {
  const { cover } = screen(engine("none"));

  assert.equal(cover.command, undefined);
  assert.equal(cover.note, undefined);
  assert.match(cover.lead, /--engine-url/);
});

test("an engine that does not answer is said, with where it was looked for", () => {
  const { status, cover } = screen(engine("not_answering"));

  assert.equal(status.words, "The engine does not answer.");
  assert.match(cover.lead, /127\.0\.0\.1:18080/);
});

test("a page with no key says where to get one", () => {
  const { status, cover } = screen({ kind: "no_key" });

  assert.equal(status, null);
  assert.match(cover.lead, /terminal/);
});

test("a server that is gone is said", () => {
  assert.match(screen({ kind: "gone" }).cover.lead, /slm-ocr app/);
});

test("nothing is said before anything is known", () => {
  assert.deepEqual(screen({ kind: "asking" }), {
    status: null,
    remote: null,
    cover: null,
  });
});

test("nothing is ever said to be correct", () => {
  const all = [
    engine("ready"),
    engine("none"),
    engine("not_answering"),
    engine("ready", ELSEWHERE),
    { kind: "no_key" },
    { kind: "gone" },
  ];

  for (const known of all) assert.doesNotMatch(words(known), /\bcorrect\b/i);
});

test("it asks again only while an engine here is not ready", () => {
  assert.equal(askAgainIn(engine("none")), 2000);
  assert.equal(askAgainIn(engine("not_answering")), 2000);
  assert.equal(askAgainIn(engine("ready")), null);
  // Asking an engine elsewhere can start a machine that costs money.
  assert.equal(askAgainIn(engine("not_answering", ELSEWHERE)), null);
  for (const kind of ["asking", "no_key", "gone"]) {
    assert.equal(askAgainIn({ kind }), null);
  }
});

test("each headline reads as words, however it is broken into lines", () => {
  const headlines = [
    engine("ready"),
    engine("none"),
    engine("not_answering"),
    { kind: "no_key" },
    { kind: "gone" },
  ].map((known) => headline(screen(known).cover.title));

  assert.deepEqual(headlines, [
    "Engine ready.",
    "No engine yet.",
    "No answer.",
    "No key here.",
    "Stopped.",
  ]);
});
