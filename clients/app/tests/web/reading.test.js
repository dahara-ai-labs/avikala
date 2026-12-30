// What the page says of a document that is being read, or was not read to its end.

import assert from "node:assert/strict";
import { test } from "node:test";
import { intake } from "../../src/avikala_app/web/reading/intake.js";
import {
  announcement,
  panel,
  progressWords,
  readAt,
  sentWords,
  tooLarge,
} from "../../src/avikala_app/web/reading/words.js";
import { listedWords } from "../../src/avikala_app/web/state.js";

/**
 * A document of pages in these states, as the app tells it. A page "in part" is
 * one that was not read to its end, though some of it was.
 *
 * @param {string} state
 * @param {string[]} pages
 * @param {object} [more]
 */
const document = (state, pages, more = {}) =>
  /** @type {any} */ ({
    name: "statement.pdf",
    state,
    pages: pages.map((page, at) =>
      page === "in part"
        ? { number: at + 1, state: "failed", in_part: true }
        : { number: at + 1, state: page },
    ),
    findings: { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 },
    checks: [],
    ...more,
  });

test("while it is read, it says which page, and how many can be looked at", () => {
  const one = document("reading", ["done", "reading", "waiting"]);

  assert.equal(progressWords(one), "Reading page 2 of 3");
  assert.deepEqual(panel(one), {
    head: "Reading page 2 of 3",
    text: "One page is done and can be looked at.",
    action: "stop",
  });
});

test("before the first page is done, each can be looked at as it appears", () => {
  const found = panel(document("reading", ["reading", "waiting"]));

  assert.equal(found?.head, "Reading page 1 of 2");
  assert.equal(found?.text, "You can look at each page as soon as it appears.");
});

test("a document of one page says that its parts fill as they are read", () => {
  const one = document("reading", ["reading"]);

  assert.equal(progressWords(one), "Reading");
  assert.equal(panel(one)?.head, "Reading it");
  assert.match(panel(one)?.text ?? "", /parts appear on the page/);
});

test("one that waits says for what, and can be taken out of the queue", () => {
  const one = document("waiting", ["waiting", "waiting"]);

  assert.equal(progressWords(one), "Waiting");
  assert.deepEqual(panel(one, "invoice.pdf"), {
    head: "Waiting for its turn",
    text: "One document is read at a time. invoice.pdf is being read now.",
    action: "cancel",
  });
  assert.match(panel(one)?.text ?? "", /Another is being read now\./);
});

test("one that the person stopped says what was read and is kept", () => {
  const one = document("stopped", ["done", "failed", "failed"], {
    stopped_by: "person",
  });

  assert.equal(progressWords(one), "Stopped");
  assert.deepEqual(panel(one), {
    head: "You stopped the reading",
    text: "Page 1 was read and is kept. Pages 2 and 3 were not.",
    action: "read",
  });
});

test("one that stopped with the app says so", () => {
  const read = panel(
    document("stopped", ["done", "done", "failed"], { stopped_by: "app" }),
  );
  const none = panel(document("stopped", ["failed", "failed"], { stopped_by: "app" }));

  assert.equal(read?.head, "The app was closed while it was read");
  assert.equal(
    read?.text,
    "The reading stopped with it. Pages 1 and 2 were read and are kept. Page 3 was not.",
  );
  assert.equal(none?.text, "The reading stopped with it. Nothing of it had been read.");
});

test("of a long document the pages read are counted, not named", () => {
  const states = Array.from({ length: 500 }, (_, at) => (at < 40 ? "done" : "failed"));

  const found = panel(document("stopped", states, { stopped_by: "person" }));

  assert.equal(found?.text, "40 of 500 pages were read and are kept.");
});

/** What the panel says of one that the person stopped. */
const stopped = (pages, parts) =>
  panel(document("stopped", pages, { stopped_by: "person", parts_not_read: parts }))
    ?.text;

test("one stopped in the middle of a page says that part of it was read", () => {
  assert.equal(
    stopped(["in part"], 8),
    "Part of page 1 was read and is kept. The rest was not. Eight parts that were found were not read.",
  );
});

test("with more pages: those read, the one read in part, those not read", () => {
  assert.equal(
    stopped(["done", "in part", "failed"], 1),
    "Page 1 was read and is kept. Part of page 2 was read and is kept. Page 3 was not. One part that was found was not read.",
  );
  assert.equal(
    stopped(["in part", "in part", "done"]),
    "Page 3 was read and is kept. Parts of pages 1 and 2 were read and are kept.",
  );
  assert.equal(
    stopped(["failed", "in part"]),
    "Part of page 2 was read and is kept. Page 1 was not.",
  );
});

test("of a long document those read in part are counted too", () => {
  const states = (whole, part) =>
    Array.from({ length: 500 }, (_, at) =>
      at < whole ? "done" : at < whole + part ? "in part" : "failed",
    );

  assert.equal(
    stopped(states(40, 2)),
    "40 of 500 pages were read and are kept, and part of 2 more.",
  );
  assert.equal(
    stopped(states(0, 2)),
    "Parts of 2 of 500 pages were read and are kept.",
  );
});

test("parts that were found and not read are counted where nothing was read", () => {
  assert.equal(
    stopped(["failed"], 14),
    "Nothing of it had been read. 14 parts that were found were not read.",
  );
});

test("an engine that stops part-way says why, and what was and was not read", () => {
  const error = { code: "engine_stopped", message: "The engine stopped." };

  const found = panel(document("failed", ["in part"], { error, parts_not_read: 6 }));
  const none = panel(document("failed", ["failed"], { error }));

  assert.equal(found?.text, "The engine stopped.");
  assert.equal(
    found?.also,
    "Part of page 1 was read and is kept. The rest was not. Six parts that were found were not read.",
  );
  assert.equal(none?.also, undefined);
});

test("one that failed says why, and what to run", () => {
  const error = {
    code: "no_engine",
    message:
      "No engine is running at 127.0.0.1:18080. Start one, then read the document again.",
    command: "uv run avikala setup",
  };
  const one = document("failed", ["failed"], { error });

  assert.equal(progressWords(one), "Not all read");
  assert.deepEqual(panel(one), {
    head: "No engine is running",
    text: error.message,
    command: "uv run avikala setup",
    action: "read",
  });
});

test("each way of failing has a headline of its own", () => {
  const heads = [
    "engine_not_answering",
    "engine_stopped",
    "engine_wrong_model",
    "layout_model_missing",
    "unreadable_document",
    "processing_failed",
  ].map(
    (code) =>
      panel(document("failed", ["failed"], { error: { code, message: "Why." } }))?.head,
  );

  assert.deepEqual(heads, [
    "The engine does not answer",
    "The engine stopped",
    "The engine serves another model",
    "The layout model is not here",
    "It could not all be read",
    "The reading stopped",
  ]);
});

test("one that was read to its end has no panel of its own", () => {
  assert.equal(panel(document("finished", ["done"])), null);
  assert.equal(progressWords(document("finished", ["done"])), "");
});

test("what is told to a screen reader is little: the start, pages, the end", () => {
  const start = document("reading", ["reading", "waiting"]);
  const first = document("reading", ["done", "reading"]);
  const end = document("finished", ["done", "done"]);

  assert.equal(
    announcement(document("waiting", ["waiting", "waiting"]), start),
    "Reading statement.pdf, 2 pages.",
  );
  assert.equal(announcement(start, start), null);
  assert.equal(announcement(start, first), "Page 1 of 2 read.");
  assert.equal(announcement(first, end), "Read to the end. No problem found.");
  assert.equal(
    announcement(
      first,
      document("stopped", ["done", "failed"], { stopped_by: "person" }),
    ),
    "You stopped the reading.",
  );
});

test("of a long document only each quarter is told", () => {
  const read = (done) =>
    document(
      "reading",
      Array.from({ length: 100 }, (_, at) => (at < done ? "done" : "waiting")),
    );

  assert.equal(announcement(read(1), read(2)), null);
  assert.equal(announcement(read(24), read(26)), "26 of 100 pages read.");
  assert.equal(announcement(read(26), read(49)), null);
});

test("a document too large is refused in the words the app uses", () => {
  assert.equal(
    tooLarge(184_000_000, 104_857_600),
    "It has 184.0 MB, and the app takes documents of up to 100 MB. A copy saved " +
      "with smaller pictures, or in parts, may fit.",
  );
});

test("one that is a byte over is not said to be at the limit", () => {
  assert.match(tooLarge(104_857_601, 104_857_600), /^It has 104\.9 MB,/);
});

test("a file just over 100 MB is under the limit, and is sent", async () => {
  const sent = [];
  const send = async (path) => {
    sent.push(path);
    return new Response(JSON.stringify({ id: "abc" }), { status: 201 });
  };
  const opened = new Promise((open) => {
    const taking = intake({
      key: () => "key",
      send,
      limit: async () => 104_857_600,
      changed: () => {},
      open,
      unsaved: () => [],
      again: async () => undefined,
      noKey: () => {},
    });
    taking.give([/** @type {any} */ ({ name: "scan.pdf", size: 101_000_000 })]);
  });

  assert.equal(await opened, "abc");
  assert.deepEqual(sent, ["/api/documents"]);
});

test("a document given again is asked about, and a refused reading is said", async () => {
  const sent = [];
  const send = async (_, init) => {
    sent.push(init.headers["X-Document-Unsaved"]);
    const held = { changed: 0, left: 0 };
    return new Response(JSON.stringify({ id: "abc", held }), { status: 201 });
  };
  const asked = [];
  const opened = [];
  const state = await new Promise((done, late) => {
    setTimeout(late, 2000, new Error("nothing was refused")).unref();
    const taking = intake({
      key: () => "key",
      send,
      limit: async () => 100,
      changed: (state) => {
        if (state.notice) done(state);
      },
      open: (id) => opened.push(id),
      unsaved: () => ["abc", "def"],
      again: async (id, held, unsaved) => {
        asked.push([id, held, unsaved]);
        return "Another copy of the app on this computer is reading it.";
      },
      noKey: () => {},
    });
    taking.give([/** @type {any} */ ({ name: "scan.pdf", size: 10 })]);
  });

  assert.deepEqual(sent, ["abc,def"]);
  assert.deepEqual(asked, [["abc", { changed: 0, left: 0 }, true]]);
  assert.equal(
    state.notice,
    "scan.pdf was not read again. Another copy of the app on this computer is reading it.",
  );
  assert.deepEqual(opened, []);
});

test("the list says where each document stands", () => {
  const listed = (state, more = {}) =>
    listedWords(
      /** @type {any} */ ({
        state,
        pages: 3,
        pages_read: 1,
        findings: { failed: 0, doubtful: 0, does_not_add_up: 0 },
        checks: [],
        ...more,
      }),
    );

  assert.equal(listed("opening", { pages: 0 }), "Opening");
  assert.equal(listed("waiting"), "Waiting for its turn");
  assert.equal(listed("reading"), "Being read, 1 of 3 pages");
  assert.equal(listed("stopped"), "Stopped, 1 of 3 pages read");
  assert.equal(listed("failed"), "The reading stopped, 1 of 3 pages read");
  assert.equal(listed("failed", { pages: 0 }), "Not opened");
  const one = { pages: 1, pages_read: 0, pages_in_part: 1 };
  assert.equal(listed("stopped", one), "Stopped, part of 1 page read");
  assert.equal(listed("failed", one), "The reading stopped, part of 1 page read");
  assert.equal(
    listed("stopped", { pages_in_part: 1 }),
    "Stopped, 1 of 3 pages read, 1 in part",
  );
});

const HERE = { host: "127.0.0.1:8080", on_this_computer: true };
const THERE = { host: "engine.example:9", on_this_computer: false };

test("where pictures go is said of the engine of this start", () => {
  const stopped = document("stopped", ["done", "failed"], {
    source: "library",
    findings: { failed: 0 },
  });
  const sent = { ...stopped, sent_to: "old.example:1" };
  const sound = { ...sent, state: "finished" };
  const unsound = { ...sound, findings: { failed: 1 } };

  assert.deepEqual(sentWords(stopped, THERE), { goes: THERE.host, went: null });
  assert.deepEqual(sentWords(stopped, HERE), { goes: null, went: null });
  assert.deepEqual(sentWords(sent, HERE), { goes: null, went: "old.example:1" });
  assert.deepEqual(sentWords(sent, THERE), { goes: THERE.host, went: "old.example:1" });
  // Read to the end, it can still be read again.
  assert.deepEqual(sentWords(sound, THERE), {
    goes: THERE.host,
    went: "old.example:1",
  });
  assert.deepEqual(sentWords(sound, HERE), { goes: null, went: "old.example:1" });
  assert.deepEqual(sentWords(unsound, THERE).goes, THERE.host);
  // A sample is never read.
  assert.deepEqual(sentWords({ ...stopped, source: "recording" }, THERE), {
    goes: null,
    went: null,
  });
});

test("a reading under way says where it goes, whichever app runs it", () => {
  const read = (sent_to) =>
    document("reading", ["reading", "waiting"], {
      source: "library",
      findings: { failed: 0 },
      ...(sent_to ? { sent_to } : {}),
    });

  // Another app on the folder reads it, with an engine elsewhere, or with one here.
  assert.deepEqual(sentWords(read("other.example:1"), HERE), {
    goes: "other.example:1",
    went: null,
  });
  assert.deepEqual(sentWords(read("other.example:1"), THERE), {
    goes: "other.example:1",
    went: null,
  });
  assert.deepEqual(sentWords(read(undefined), THERE), { goes: null, went: null });
});

test("while the app starts its engine the panel, the masthead and the voice say so", () => {
  const before = document("waiting", ["waiting", "waiting"]);
  const starting = document("reading", ["waiting", "waiting"], {
    engine_starting: true,
  });
  const reading = document("reading", ["reading", "waiting"]);
  const said = "Starting the engine. The first time after a start this takes a moment.";

  assert.equal(progressWords(starting), "Starting the engine");
  assert.deepEqual(panel(starting), {
    head: "Starting the engine",
    text: "The first time after a start this takes a moment.",
    action: "stop",
  });
  assert.equal(announcement(before, starting), said);
  assert.equal(announcement(starting, starting), null);
  assert.equal(announcement(starting, reading), "Reading statement.pdf, 2 pages.");
});

test("an engine that does not start says why, and what to run where there is that", () => {
  const failed = document("failed", ["failed"], {
    error: {
      code: "engine_not_started",
      message: "The local engine stopped while it started.",
      command: "avikala setup",
    },
  });

  const said = panel(failed);

  assert.equal(said.head, "The engine did not start");
  assert.equal(said.text, "The local engine stopped while it started.");
  assert.equal(said.command, "avikala setup");
});

test("an engine that the app did not start is named where it read something", () => {
  const read_by = { recogniser: "a/model", shape: "two-stage", engine_at: "here:1" };
  const error = { code: "no_engine", message: "No engine." };

  assert.equal(readAt(document("finished", ["done"], { read_by })), "here:1");
  assert.equal(readAt(document("reading", ["reading"], { read_by })), "here:1");
  assert.equal(
    readAt(document("failed", ["done", "waiting"], { read_by, error })),
    "here:1",
  );
  // Nothing was read, so it was read by none.
  assert.equal(readAt(document("failed", ["waiting"], { read_by, error })), null);
  assert.equal(readAt(document("finished", ["done"])), null);
});
