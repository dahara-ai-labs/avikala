// What the shell says for each thing it can know, and when it asks again.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  askAgainIn,
  headline,
  listedWords,
  refusal,
  screen,
  verdict,
} from "../../src/slm_ocr_app/web/state.js";

function engine(state, more = {}) {
  return {
    kind: "state",
    state: {
      engine: { state, host: "127.0.0.1:18080", on_this_computer: true, ...more },
      limits: { document_bytes: 104_857_600, pages: 500, result_bytes: 67_108_864 },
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
  // No engine has to be started: what is left is to give it a document.
  assert.equal(cover.choose, true);
  assert.equal(cover.command, undefined);
  assert.equal(cover.note, "PDF, PNG or JPEG, up to 100 MB and 500 pages.");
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

test("an engine that is loading its model is said to be starting", () => {
  const known = engine("starting");

  const { status, cover } = screen(known);

  assert.deepEqual(status, { sign: "none", words: "The engine is starting." });
  assert.equal(headline(cover.title), "The engine is starting.");
  assert.match(cover.lead, /goes on by itself/);
  assert.equal(cover.command, undefined);
  // It is asked again until it is ready.
  assert.equal(askAgainIn(known), 2000);
});

test("with no engine it shows the command that sets one up", () => {
  const known = engine("none", {
    command: "uv run slm-ocr setup",
    command_download_bytes: 2_288_081_786,
  });
  const { status, cover } = screen(known);

  assert.equal(status.words, "No engine is running.");
  assert.equal(cover.command, "uv run slm-ocr setup");
  assert.match(cover.note, /2\.3 GB/);
  assert.match(cover.lead, /this page will notice/);
});

test("with an engine set up here a document can be given, and the app starts it", () => {
  const known = engine("none", { starts_itself: true });
  const { status, cover } = screen(known);

  assert.match(status.words, /The engine starts with your first document\./);
  assert.equal(cover.choose, true);
  assert.equal(cover.command, undefined);
  assert.equal(askAgainIn(known), null);
});

test("what the command downloads is the size the app was told", () => {
  const of = (bytes) =>
    screen(
      engine("none", {
        command: "uv run slm-ocr setup --profile another",
        command_download_bytes: bytes,
      }),
    ).cover.note;

  assert.match(of(9_117_963_138), /downloads about 9\.1 GB\./);
  assert.match(of(640_000_000), /downloads about 640 MB\./);
});

test("where no command starts one, it says how to name an engine", () => {
  const { cover } = screen(engine("none"));

  assert.equal(cover.command, undefined);
  assert.equal(cover.note, undefined);
  assert.match(cover.lead, /--engine-url/);
});

test("what else listens there is named as that, with what to run", () => {
  const screenShown = screen(engine("other", { command: "slm-ocr setup" }));
  const without = screen(engine("other"));

  assert.equal(screenShown.status?.words, "No engine is running.");
  assert.match(screenShown.cover?.lead ?? "", /^Something else listens at /);
  assert.match(screenShown.cover?.lead ?? "", /nothing is sent to it/);
  assert.equal(screenShown.cover?.command, "slm-ocr setup");
  assert.match(without.cover?.lead ?? "", /^Something else listens at /);
  assert.match(without.cover?.lead ?? "", /--engine-url/);
  assert.equal(without.cover?.command, undefined);
  assert.equal(askAgainIn(engine("other")), 2000);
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
    "Drop a document here.",
    "No engine yet.",
    "No answer.",
    "No key here.",
    "Stopped.",
  ]);
});

const NONE = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 };
const READ = { id: "reading", name: "Every part was read", state: "done" };
const NOT_RUN = {
  id: "tables",
  name: "Shape and stated totals of tables",
  state: "could_not_run",
  why: "The page was read whole.",
};

function read(findings = {}, checks = [READ]) {
  return { state: "finished", findings: { ...NONE, ...findings }, checks };
}

test("with nothing found it says so, and what was checked", () => {
  const { head, text, first } = verdict(read());

  assert.equal(head, "No problem found");
  assert.equal(
    text,
    "What was checked: every part was read. A mistake that these checks cannot see is still possible.",
  );
  assert.equal(first, false);
});

test("where a check could not run, that is said first", () => {
  const { head, text } = verdict(read({}, [READ, NOT_RUN]));

  assert.equal(head, "Not everything was checked");
  assert.equal(
    text,
    "What was checked: every part was read. Not checked: shape and stated totals of tables. The page was read whole.",
  );
});

test("parts that were not read are counted in words", () => {
  assert.equal(verdict(read({ failed: 1 })).head, "One part was not read");
  const three = verdict(read({ failed: 3 }));
  assert.equal(three.head, "Three parts were not read");
  assert.equal(three.first, true);
});

test("what could not be judged is not counted as a place to look at", () => {
  assert.equal(verdict(read({ could_not_be_judged: 2 })).head, "No problem found");
});

test("marks that are not drawn yet are counted and said to be so", () => {
  const found = verdict(read({ failed: 1, doubtful: 1, does_not_add_up: 2 }));

  assert.equal(found.head, "Four places need a look");
  assert.match(found.text, /not yet/);
});

test("a document of the list says where it stands", () => {
  const listed = (more) => ({
    state: "finished",
    findings: NONE,
    checks: [READ],
    ...more,
  });

  assert.equal(listedWords(listed()), "No problem found");
  assert.equal(
    listedWords(listed({ checks: [READ, NOT_RUN] })),
    "Not everything was checked",
  );
  assert.equal(
    listedWords(listed({ findings: { ...NONE, failed: 1 } })),
    "1 place needs a look",
  );
  assert.equal(listedWords(listed({ state: "failed" })), "Not opened");
  assert.equal(listedWords(listed({ state: "opening" })), "Opening");
});

test("a document that is refused is named, with why", () => {
  const codes = {
    document_too_large: "a.pdf is too large",
    unsupported_document_type: "a.pdf is not a PDF or a picture",
    unreadable_document: "a.pdf cannot be opened",
    too_many_pages: "a.pdf has too many pages",
    processing_failed: "a.pdf could not be opened",
    result_too_large: "The result of a.pdf is too large",
    result_invalid: "a.pdf has no result",
    result_mismatch: "The result is not of a.pdf",
  };

  for (const [code, title] of Object.entries(codes)) {
    assert.deepEqual(refusal("a.pdf", { code, message: "Why." }), {
      title,
      lead: "Why.",
    });
  }
});

test("no verdict, list or refusal says that anything is correct", () => {
  const all = [
    verdict(read()),
    verdict(read({}, [READ, NOT_RUN])),
    verdict(read({ failed: 2, doubtful: 1 })),
  ];

  for (const words of all)
    assert.doesNotMatch(Object.values(words).join(" "), /\bcorrect\b/i);
});

test("a server that is gone is to be started as the page was told", () => {
  const { cover } = screen({ kind: "gone" }, "uv run slm-ocr app");

  assert.match(cover.lead, /Run uv run slm-ocr app again/);
});
