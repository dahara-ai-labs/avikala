// Nothing typed is lost without a word (14.8). Two windows on one document change,
// add, take out, answer, undo and redo in random order, over a server that fails,
// loses its answers and hands them out late and in any order. At the end all that
// was typed is in the file, or was shown as a clash, or was thrown away by an
// action that says so: and no window's undo takes another's work.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addRow,
  changeRow,
  lookAt,
  put,
  removeRow,
} from "../../src/slm_ocr_app/web/corrections/model.js";
import { session } from "../../src/slm_ocr_app/web/corrections/session.js";
import { between, chance } from "./tables_support.js";

const AT = "2027-01-05T10:12:00Z";
const HASHES = {
  document: `sha256:${"1".repeat(64)}`,
  result: `sha256:${"2".repeat(64)}`,
};

/** The app's rule for the file: a save from one that did not see the latest is
 * refused with what is kept. */
function server(next) {
  let file = { schema_version: "1.0.0", ...HASHES, revision: 1, corrections: [] };
  /** @type {(() => void)[]} */
  const waiting = [];
  const faults = { on: true };
  const answer = (status, body) => new Response(JSON.stringify(body), { status });

  function handle(init) {
    if (!init.body) return answer(200, file);
    const sent = JSON.parse(init.body);
    if (sent.revision !== file.revision)
      return answer(409, { error: "Saved from another window.", current: file });
    file = { ...sent, revision: file.revision + 1 };
    return answer(200, { revision: file.revision });
  }

  const send = (_, init) =>
    new Promise((resolve, reject) => {
      const fault = faults.on ? next() : 1;
      waiting.push(() => {
        if (fault < 0.08) return reject(new TypeError("no answer"));
        if (fault < 0.14)
          return resolve(answer(507, { error: "The change was not saved." }));
        const answered = handle(init);
        // Written, and the answer lost on its way.
        if (fault < 0.2 && init.body) return reject(new TypeError("no answer"));
        resolve(answered);
      });
    });

  return {
    send,
    faults,
    get file() {
      return file;
    },
    /** Let one request that waits be answered, any of them. */
    step() {
      if (!waiting.length) return false;
      const [one] = waiting.splice(between(next, 0, waiting.length - 1), 1);
      one();
      return true;
    },
  };
}

const settle = () => new Promise((done) => setImmediate(done));

/** What is in a list of entries: each text and answer, by itself. */
const held = (entries) =>
  new Set(
    entries.flatMap((entry) => {
      if ("finding" in entry) return [entry.finding];
      return "now" in entry ? [entry.now].flat().filter(Boolean) : [];
    }),
  );

async function run(seed) {
  const next = chance(seed);
  const app = server(next);
  app.faults.on = false;
  const windows = [0, 1].map(() => ({
    kept: session({ send: app.send, key: "k", id: "d", changed: () => {} }),
    /** What this window typed, and what it wrote over: these it may take back
     * and make again. */
    typed: new Set(),
    over: new Set(),
  }));
  for (const window of windows) {
    const loading = window.kept.load();
    app.step();
    await loading;
  }
  app.faults.on = true;
  const typed = new Set();
  /** What an action that says so has thrown away, or a clash has shown. */
  const gone = new Set();
  let number = 0;
  const value = (window) => {
    number += 1;
    const made = `v${seed}-${number}`;
    typed.add(made);
    window.typed.add(made);
    return made;
  };

  function act(window) {
    const { kept } = window;
    if (kept.state.status === "loading") return;
    const before = held(kept.entries);
    const what = between(next, 0, 9);
    const place = { element: "t", block: 1, row: between(next, 1, 3), column: 1 };
    const rows = kept.entries.filter((entry) => "row_added" in entry);
    const row = rows.length ? rows[between(next, 0, rows.length - 1)] : null;
    let undone = false;
    if (what <= 2) void kept.change(put(kept.entries, place, "", value(window), AT));
    else if (what === 3) {
      const added = { element: "t", block: 1, before: between(next, 2, 4) };
      void kept.change(addRow(kept.entries, added, [value(window)], AT).entries);
    } else if (what === 4 && row) {
      const id = row.row_added.id;
      if (next() < 0.5)
        void kept.change(changeRow(kept.entries, id, [value(window)], AT));
      else void kept.change(removeRow(kept.entries, id));
    } else if (what === 5) {
      const finding = `f${seed}-${between(next, 1, 3)}`;
      typed.add(finding);
      window.typed.add(finding);
      void kept.change(lookAt(kept.entries, finding, AT));
    } else if (what === 6 && kept.canUndo) {
      undone = true;
      void kept.undo();
    } else if (what === 7 && kept.canRedo) {
      undone = true;
      void kept.redo();
    } else if (what === 8) void kept.retry();
    else if (what === 9) return resolve(window);
    const after = held(kept.entries);
    for (const lost of before) {
      if (after.has(lost)) continue;
      // Taking back and making again touches only what was done here.
      if (undone)
        assert.ok(
          window.typed.has(lost) || window.over.has(lost),
          `seed ${seed}: undo took ${lost}`,
        );
      else window.over.add(lost);
      gone.add(lost);
    }
  }

  async function resolve(window) {
    const { kept } = window;
    if (kept.state.status !== "conflict") return;
    if (next() < 0.8) {
      const clashes = kept.keepBoth();
      // Those it shows.
      void clashes.then((found) => {
        for (const text of held(found.map((clash) => clash.entry))) gone.add(text);
      });
    } else {
      // Asked for in so many words: what only this window had is thrown away.
      const before = held(kept.entries);
      void kept.useTheirs();
      for (const text of before) if (!held(kept.entries).has(text)) gone.add(text);
    }
  }

  for (let step = 0; step < 60; step += 1) {
    const turn = next();
    if (turn < 0.55) act(windows[between(next, 0, 1)]);
    else app.step();
    await settle();
  }

  // The app answers again, and each window is brought to its end.
  app.faults.on = false;
  for (let round = 0; round < 200; round += 1) {
    while (app.step()) await settle();
    let open = false;
    for (const window of windows) {
      const { status, unsaved } = window.kept.state;
      if (status === "conflict") {
        const clashes = window.kept.keepBoth();
        void clashes.then((found) => {
          for (const text of held(found.map((clash) => clash.entry))) gone.add(text);
        });
        open = true;
      } else if (status === "failed") {
        void window.kept.retry();
        open = true;
      } else if (unsaved) open = true;
    }
    await settle();
    if (!open && !app.step()) break;
  }

  const inFile = held(app.file.corrections);
  for (const window of windows) {
    assert.equal(window.kept.state.unsaved, false, `seed ${seed}: not saved`);
  }
  for (const text of typed)
    assert.ok(inFile.has(text) || gone.has(text), `seed ${seed}: ${text} was lost`);
}

test("nothing typed in two windows is lost unseen, whatever the server does", async () => {
  for (let seed = 1; seed <= 600; seed += 1) await run(seed);
});
