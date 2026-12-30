// Rules B and C of correcting (14.8), held against a record of their own. Two
// windows drive the real controller in random order: they change cells and a
// text, add, change and take out rows, answer marks, undo and redo, keep both or
// take the other's, try again, leave the document and come back, have it read
// again and delete it. The server refuses, fails, loses its answers and answers
// late and out of order; a reading gives another result, or the same one.
//
// What was saved counts as much as what was typed: the question before a new
// reading gives the number of changes, the ones of an earlier reading are listed
// until the list is closed, and a change that was taken back and is not saved is
// named like any other that is not saved.
//
// What is typed has one owner at every moment: the open field, the changes that
// are kept or on their way, or the note of what could not be kept. So a field
// can stay open from one step to the next, and everything a person can do is done
// also while what is kept is being fetched, which takes as long as any answer.
//
// The server refuses what the app's does, and names each entry that it refuses:
// now and then a text is one that it will not keep. Of a corrected figure its
// check gives a mark that is none of those of what was read, which is answered
// like any other and is gone once the figure is another.
//
// A letter key is pressed at any of these moments, and while the window is still
// on its way to a place: it does its act, at once or later, or a word is said.
// Nothing is left waiting when all has come to rest.
//
// The record is kept apart from the app: what each window should hold follows
// from what its person did, worked out here and nowhere else. It is compared with
// the window after every step, with the file wherever a window says that nothing
// is unsaved, and with what the window says of the document and of the list.

import assert from "node:assert/strict";
import { test } from "node:test";
import { between, chance } from "./tables_support.js";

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
const { closeWent, forget, forgetDeleted, noteOf, notSaved } = await import(
  "../../src/avikala_app/web/corrections/held.js"
);
const { placeIn } = await import("../../src/avikala_app/web/table/grid.js");
const { listedWords, verdict } = await import("../../src/avikala_app/web/state.js");

// --- The document: a table with cells that span, a text, and marks on them ---

const cell = (row, column, text, more = {}) => ({ row, column, text, ...more });
const TABLE = {
  rows: 5,
  columns: 3,
  header_rows: 1,
  cells: [
    cell(1, 1, "Group", { header: true }),
    cell(1, 2, "Item", { header: true }),
    cell(1, 3, "Paid", { header: true }),
    cell(2, 1, "Housing", { row_span: 2 }),
    cell(2, 2, "Rent"),
    cell(2, 3, "10.00"),
    cell(3, 2, "Water"),
    cell(3, 3, "20.00"),
    cell(4, 1, "Fee", { column_span: 2 }),
    cell(4, 3, "5.00"),
    cell(5, 1, "Misc"),
    cell(5, 2, "Ink"),
    cell(5, 3, "7.00"),
  ],
};
const ELEMENTS = [
  {
    id: "t",
    type: "table",
    status: "succeeded",
    blocks: [{ kind: "table", table: TABLE }],
  },
  {
    id: "q",
    type: "paragraph",
    status: "succeeded",
    blocks: [{ kind: "text", runs: [{ text: "Some words" }] }],
  },
];
const mark = (id, more) => ({ id, check: "c", kind: "doubtful", page: 1, ...more });
const FINDINGS = [
  mark("f1", { element: "t", block: 1, rows: [2], columns: [3] }),
  mark("f2", { element: "t", block: 1, rows: [2, 3], columns: [2] }),
  mark("f3", {
    kind: "does_not_add_up",
    element: "t",
    block: 1,
    rows: [4],
    missing_above: true,
  }),
  mark("f4", { element: "q" }),
  // Names a place that the cell over two rows covers.
  mark("f5", { element: "t", block: 1, rows: [3], columns: [1] }),
];
const CHECK = { id: "c", name: "Sums", state: "done" };
const DOCUMENT = {
  id: "d",
  name: "d.pdf",
  state: "finished",
  pages: [{ number: 1 }],
  findings: { failed: 0, doubtful: 4, does_not_add_up: 1, could_not_be_judged: 0 },
  checks: [CHECK],
};
const PAGE = { number: 1, elements: ELEMENTS, findings: FINDINGS };

/** Where a cell starts, worked out from the cells themselves. */
function starts(row, column) {
  for (const one of TABLE.cells) {
    const down = row >= one.row && row < one.row + (one.row_span ?? 1);
    const across = column >= one.column && column < one.column + (one.column_span ?? 1);
    if (down && across) return { row: one.row, column: one.column, text: one.text };
  }
  return { row, column, text: "" };
}

// --- The record of what a window should hold ---
// A map from what an entry is about to what it says.

const cellKey = (row, column) => `cell ${row},${column}`;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** A file's or a window's entries, as the record writes them. */
function written(entries) {
  return new Map(
    entries.map((entry) => {
      if ("finding" in entry) return [`look ${entry.finding}`, true];
      if ("row_added" in entry) {
        const { id, before } = entry.row_added;
        return [`row ${id}`, [before, ...entry.now]];
      }
      const { element, row, column } = entry.place;
      return [element === "q" ? "text" : cellKey(row, column), entry.now];
    }),
  );
}

const equal = (a, b) =>
  a.size === b.size && [...a].every(([key, value]) => same(b.get(key), value));
const shown = (map) => JSON.stringify([...map]);

/** What was typed, of these. */
const typedOf = (map) =>
  [...map].flatMap(([key, value]) => {
    if (key.startsWith("look")) return [key];
    return (Array.isArray(value) ? value.slice(1) : [value]).filter((one) =>
      String(one).startsWith("v"),
    );
  });

/** What the other window saved with what was done here put into it: where both
 * changed one thing, theirs stands. */
function together(base, mine, theirs) {
  const made = new Map(theirs);
  const clashed = [];
  for (const key of new Set([...base.keys(), ...mine.keys()])) {
    const [from, my, their] = [base.get(key), mine.get(key), theirs.get(key)];
    if (same(my, from) || same(my, their)) continue;
    // Only what was put here is lost by it: what was taken out here was not.
    if (!same(their, from)) {
      if (my !== undefined) clashed.push([key, my]);
    } else if (my === undefined) made.delete(key);
    else made.set(key, my);
  }
  return { made, clashed };
}

/** Where each mark stands, by the record alone. */
function stands(view) {
  const changed = (row, column) => view.has(cellKey(row, column));
  const rows = [...view].filter(([key]) => key.startsWith("row "));
  const of = (id, all, any) => {
    if (all) return "changed";
    if (view.has(`look ${id}`)) return any ? "changed" : "looked_at";
    return "open";
  };
  return {
    f1: of("f1", changed(2, 3), changed(2, 3)),
    f2: of("f2", changed(2, 2) && changed(3, 2), changed(2, 2) || changed(3, 2)),
    f3: of(
      "f3",
      rows.some(([, value]) => value[0] === 4),
      changed(4, 1) || changed(4, 3),
    ),
    f4: of("f4", view.has("text"), view.has("text")),
    // The cell that covers the place named starts a row above it.
    f5: of("f5", changed(2, 1), changed(2, 1)),
  };
}

const changes = (view) => [...view.keys()].some((key) => !key.startsWith("look"));

// --- The server, which holds what is sent to the document as the app's does ---

const DOCUMENT_HASH = `sha256:${"1".repeat(64)}`;
/** The hash of the result of a reading. */
const resultOf = (reading) => `sha256:${String(reading).padStart(64, "0")}`;
const kept = (result) => ({
  schema_version: "1.0.0",
  document: DOCUMENT_HASH,
  result,
  revision: 1,
  corrections: [],
});

/** The ID of a mark of the corrected figures, which changes with the figure. */
function markOf(text) {
  let hash = 0x811c9dc5;
  for (const one of text) hash = Math.imul(hash ^ one.charCodeAt(0), 0x01000193) >>> 0;
  return `tables-${hash.toString(16).padStart(16, "0")}`;
}

/** What the check of tables newly finds with these changes: of each changed cell
 * of the last column, a total that does not add up. */
const foundAnew = (entries) =>
  entries.flatMap((entry) =>
    "place" in entry && entry.place.column === 3
      ? [
          {
            outcome: "new",
            table: { element: "t", block: 1 },
            finding: mark(markOf(entry.now), {
              check: "tables",
              kind: "does_not_add_up",
              element: "t",
              block: 1,
              rows: [5],
              columns: [3],
              found: entry.now,
            }),
          },
        ]
      : [],
  );

/** A text that the server will not keep ends in an x. */
const unfit = (entry) =>
  "now" in entry && [entry.now].flat().some((one) => /^v\d.*x$/.test(one));

function fits(entry) {
  if ("finding" in entry)
    return (
      FINDINGS.some((one) => one.id === entry.finding) ||
      /^tables-[0-9a-f]{16}$/.test(entry.finding)
    );
  if (unfit(entry)) return false;
  if ("row_added" in entry) return entry.now.length === 3 && entry.row_added.before > 1;
  const { element, row, column } = entry.place;
  if (element === "q") return entry.read === "Some words";
  // A place inside a merged cell is no place.
  const own = starts(row, column);
  return own.row === row && own.column === column && entry.read === own.text;
}

function server(next) {
  // A file for each result, as the app keeps them.
  const files = new Map([[resultOf(1), kept(resultOf(1))]]);
  const document = { result: resultOf(1), live: false, deleted: false, read: 1 };
  const waiting = [];
  const faults = { on: false };
  // Not a Response: reading one takes a number of turns that is not the same from
  // run to run, and the runs are to be.
  const answer = (status, body) => {
    const text = JSON.stringify(body);
    return { status, json: async () => JSON.parse(text) };
  };
  const hooks = { wrote: () => {}, told: () => {}, refused: () => {} };
  /** The revision at which the list of an earlier reading was closed. */
  const closed = new Map();

  /** The earlier readings with changes whose list has not been closed. */
  const earlier = () =>
    [...files.values()].filter(
      (file) =>
        file.result !== document.result &&
        file.corrections.length &&
        closed.get(file.result) !== file.revision,
    );

  /** What the server does with a request: its answer, and with it, where one says
   * what the file holds, what the window learns if the answer arrives. */
  function handle(who, path, init) {
    if (document.deleted) return answer(410, { error: "This document was deleted." });
    if (document.live) return answer(409, { error: "This document is being read." });
    if (path.endsWith("/earlier/close")) {
      for (const one of JSON.parse(init.body).readings)
        closed.set(one.result, one.revision);
      return answer(200, {});
    }
    if (path.endsWith("/earlier")) {
      const readings = earlier().map(({ result, revision, corrections }) => ({
        result,
        revision,
        items: corrections.map((change) => ({ change, page: 1 })),
      }));
      return answer(200, { readings, unread: [] });
    }
    const file = files.get(document.result);
    // The check of corrected tables (14.9) hands over nothing of the file, so a
    // window learns nothing of it by asking.
    if (path.endsWith("/checked"))
      return answer(200, {
        revision: file.revision,
        tables: [{ element: "t", block: 1 }],
        findings: foundAnew(file.corrections),
      });
    if (!init.body) {
      // What shows by itself again is not listed again until it is left again.
      closed.delete(document.result);
      // Asked for to be counted: nothing is taken up of it. Asked for to see
      // which reading it is of: it is taken up only where that is another.
      if (!path.endsWith("?count")) hooks.told(who, file, path.endsWith("?check"));
      return answer(200, file);
    }
    const sent = JSON.parse(init.body);
    const refused = (error) => ({
      ...answer(409, { error, current: file }),
      learnt: () => hooks.told(who, file),
    });
    if (sent.result !== file.result) return refused("Of another reading.");
    if (sent.revision !== file.revision) return refused("Saved from another window.");
    // What is kept already is taken as it is, as by the app.
    const held = new Set(file.corrections.map((one) => JSON.stringify(one)));
    const named = sent.corrections.flatMap((one, at) =>
      held.has(JSON.stringify(one)) || fits(one) ? [] : [{ at, why: "Unfit." }],
    );
    if (named.length)
      return {
        ...answer(422, { error: "Some of it is unfit.", refused: named }),
        learnt: () =>
          hooks.refused(
            who,
            named.map(({ at }) => sent.corrections[at]),
            file,
          ),
      };
    const stored = { ...sent, revision: file.revision + 1 };
    files.set(document.result, stored);
    hooks.wrote(who, stored);
    return answer(200, { revision: stored.revision });
  }

  const send = (path, init) =>
    new Promise((resolve, reject) => {
      const who = init.headers.Authorization.slice("Bearer ".length);
      const fault = faults.on ? next() : 1;
      waiting.push(() => {
        if (fault < 0.08) return reject(new TypeError("no answer"));
        if (fault < 0.13)
          return resolve(answer(507, { error: "The change was not saved." }));
        const answered = handle(who, path, init);
        // Written, and the answer lost on its way.
        if (fault < 0.24 && init.body) return reject(new TypeError("no answer"));
        answered.learnt?.();
        resolve(answered);
      });
    });

  return {
    send,
    faults,
    hooks,
    document,
    files,
    earlier,
    get file() {
      return files.get(document.result);
    },
    /** A reading that has ended: of another result, or of the same one. */
    readEnds(another) {
      document.live = false;
      if (!another) return;
      document.read += 1;
      document.result = resultOf(document.read);
      files.set(document.result, kept(document.result));
    },
    get waiting() {
      return waiting.length;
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

// --- A window, and what its person does ---

/** The words of a template, and the run of the button that has these words. */
function read(template, found = { words: [], buttons: new Map() }) {
  if (Array.isArray(template)) for (const one of template) read(one, found);
  else if (template?.strings) {
    const { strings, values } = template;
    const run = values.find((value) => typeof value === "function");
    const label = values.findLast((value) => typeof value === "string");
    if (run && label && strings[0].startsWith("<button")) found.buttons.set(label, run);
    found.words.push(strings.join(" "));
    for (const value of values) read(value, found);
  } else if (typeof template === "string") found.words.push(template);
  return found;
}

/** The text of a template, its parts run together. */
const said = (template) =>
  read(template)
    .words.join(" ")
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ");

/** What a window says of a change that was taken back. */
function takenBack([key, value]) {
  if (key.startsWith("look")) return "whose answer you took back";
  if (key.startsWith("row "))
    return `a row before row ${value[0]}: you had taken it out`;
  const [row, column] = key.slice(5).split(",");
  const where = key === "text" ? "paragraph" : `row ${row}, column ${column}`;
  return `${where}: you had put back what was read`;
}

/** The move under way is left for another. */
function overtaken(window) {
  const { move } = window;
  window.move = null;
  move?.end(false);
}

const addedOf = (window) =>
  window.fixes
    .entries()
    .filter((entry) => "row_added" in entry)
    .map((entry) => entry.row_added);

function opened(app, key) {
  const window = {
    key,
    chosen: null,
    current: null,
    // The record.
    view: new Map(),
    base: new Map(),
    theirs: new Map(),
    /** Of which result the record is. */
    hash: resultOf(1),
    /** Whether the window has seen the reading that is under way. */
    sawLive: false,
    /** Opened while the document is read, with changes that are held meanwhile. */
    parked: false,
    /** The document was deleted, and the window is left. */
    closed: false,
    /** A field left open: what was typed in it, and what the record makes of it
     * once it is among the changes. */
    field: null,
    /** Counts the records that were thrown away: what was asked under one is
     * told apart from what is asked under the next. */
    epoch: 0,
    undo: [],
    redo: [],
    inConflict: false,
    loading: true,
    /** What was stood over or thrown away and is still to be shown. */
    clashed: [],
    /** What the server would not keep, still to be shown. */
    refused: [],
    how: "",
    /** Whether something was thrown away for what another saved, still unread. */
    threw: false,
    /** Whether it was told of another reading than the one it shows. */
    another: false,
    /** As it draws, where it was told of another. */
    takesUp: () => {},
    /** A letter key that has not come to anything yet. */
    pressed: null,
    /** How often the window has said something. */
    words: 0,
    /** The move that the window is on, to a place that is not in yet. */
    move: null,
    /** What the record makes of words that a key's act says. */
    heard: (_words) => {},
    /** @type {ReturnType<typeof correcting>} */
    fixes: undefined,
  };
  const host = {
    chosen: () => window.chosen,
    // As the view sets every choice: by the one name of its place.
    choose(spot) {
      window.chosen = spot?.cell
        ? { ...spot, cell: placeIn(TABLE, spot.cell, addedOf(window)) }
        : spot;
    },
    elementAt: (spot) => ELEMENTS[spot.at],
    current: () =>
      window.current
        ? window.fixes.page(PAGE).findings.find((one) => one.id === window.current)
        : null,
    step() {},
    redraw() {
      if (window.another) window.takesUp();
    },
    say(words) {
      window.words += 1;
      window.heard(words);
    },
    announceNext(words) {
      window.words += 1;
      window.heard(words);
    },
    focus(to) {
      if (to === "field" && window.pressed) window.pressed.opened = true;
    },
    showText() {},
    name: () => "d.pdf",
    find: (element) => ({
      page: 1,
      element: ELEMENTS.find((one) => one.id === element),
    }),
    lost() {},
    ended: () => false,
    reopen() {},
    stay: () => overtaken(window),
    going: () => window.move?.promise ?? null,
  };
  // A tab of its own: what one holds of the document, the other does not. Each
  // request says under which record it was sent.
  window.id = `d${key}`;
  // A view that is left, and of which nothing is held, may still be waiting for
  // answers: they are no longer the window's.
  let view = { left: false };
  const make = () => {
    const mine = { left: false };
    view = mine;
    const send = (path, init) =>
      app.send(path, {
        ...init,
        headers: {
          ...init.headers,
          Authorization: `Bearer ${key}#${mine.left ? -1 : window.epoch}`,
        },
      });
    return correcting({ send, key, id: window.id, host });
  };
  window.fixes = make();
  /** A new view of the document: after leaving it, or after loading anew. */
  window.again = (leave = true) => {
    if (leave) window.fixes.close();
    view.left = !notSaved().some((one) => one.id === window.id);
    window.fixes = make();
    window.chosen = null;
    window.current = null;
  };
  return window;
}

/** A step of the record: what was held goes on the way back. */
function record(window, view) {
  if (equal(view, window.view)) return;
  window.undo.push(window.view);
  window.redo = [];
  window.view = view;
}

const without = (map, key) => new Map([...map].filter(([one]) => one !== key));

/** Steps that would change nothing are no steps. */
function apart(steps, from) {
  let last = from;
  return steps
    .toReversed()
    .filter((step) => {
      if (equal(step, last)) return false;
      last = step;
      return true;
    })
    .toReversed();
}

// A clock and a source of chance of the test's own, so that a run is the same
// each time: every stamp is later than the one before, but in every fourth run,
// where all are of one moment, as two changes can be.
const stamp = Date.prototype.toISOString;
let ticks = 0;
let tick = 1;
Date.prototype.toISOString = () => {
  ticks += tick;
  return stamp.call(new Date(1_800_000_000_000 + ticks));
};
let drawn = chance(1);
crypto.getRandomValues = (bytes) => {
  const into = /** @type {Uint8Array} */ (bytes);
  for (let at = 0; at < into.length; at += 1) into[at] = Math.floor(drawn() * 256);
  return bytes;
};

async function run(seed) {
  ticks = 0;
  tick = seed % 4 === 0 ? 0 : 1;
  drawn = chance(-seed);
  forgetDeleted(["dw0", "dw1"]);
  for (const one of ["dw0", "dw1"]) closeWent(one);
  const next = chance(seed);
  const app = server(next);
  const windows = [opened(app, "w0"), opened(app, "w1")];
  /** The window that a request is of, unless its record is thrown away. */
  const byKey = (who) => {
    const [key, epoch] = who.split("#");
    const window = windows[Number(key.slice(1))];
    return window.epoch === Number(epoch) ? window : null;
  };
  const typed = new Set();
  const gone = new Set();
  /** What a window has named as not kept. */
  const named = new Set();
  const trail = [];
  const told = (what) =>
    `seed ${seed}, step ${trail.length}: ${what}\n${trail.slice(-12).join("\n")}`;
  app.hooks.wrote = (who, file) => {
    const window = byKey(who);
    if (window && file.result === window.hash) window.base = written(file.corrections);
  };
  /** Nothing is held of the reading that was. */
  const empty = (window) => {
    window.another = false;
    window.epoch += 1;
    window.loading = true;
    window.view = new Map();
    window.base = new Map();
    window.undo = [];
    window.redo = [];
    window.inConflict = false;
    window.answered = false;
  };
  // What the server named as not kept goes from what stands and from every step,
  // and what stood is to be said.
  app.hooks.refused = (who, entries, file) => {
    const window = byKey(who);
    if (!window || window.loading) return;
    const out = written(entries);
    const kept = written(file.corrections);
    const onto = (step) => {
      const made = new Map(step);
      for (const [key, value] of out) {
        if (!same(made.get(key), value)) continue;
        if (kept.has(key)) made.set(key, kept.get(key));
        else made.delete(key);
      }
      return made;
    };
    const view = onto(window.view);
    for (const one of typedOf(out)) {
      if (typedOf(window.view).includes(one) && !typedOf(view).includes(one))
        window.refused.push(one);
      gone.add(one);
    }
    window.undo = apart(window.undo.map(onto), view);
    window.redo = apart(window.redo.map(onto), view);
    window.view = view;
  };
  app.hooks.told = (who, file, onlyWhich) => {
    const window = byKey(who);
    if (!window || (onlyWhich && file.result === window.hash)) return;
    window.lastTold = written(file.corrections);
    // The file holds what the window shows: that is saved, whoever wrote it.
    if (!window.loading && file.result === window.hash) {
      // To the letter, as two windows' marks of one thing differ in their time.
      const lines = (entries) => entries.map((one) => JSON.stringify(one)).sort();
      if (
        equal(window.lastTold, window.view) &&
        same(lines(file.corrections), lines(window.fixes.entries()))
      )
        window.base = window.view;
    }
    if (window.loading) {
      // What the view starts from.
      window.loading = false;
      window.hash = file.result;
      window.view = written(file.corrections);
      window.base = window.view;
      window.undo = [];
      window.redo = [];
    } else if (file.result !== window.hash && equal(window.view, window.base)) {
      // Another reading, and nothing unsaved of this one by the record: the
      // window takes it up, or keeps what it shows where it cannot tell that
      // all is saved. Which, shows when it asks for what is kept.
      window.another = true;
    }
  };
  let number = 0;
  const value = () => {
    number += 1;
    const made = `v${seed}-${number}${next() < 0.05 ? "x" : ""}`;
    typed.add(made);
    return made;
  };
  const throwAway = (before, after) => {
    const kept = new Set(typedOf(after));
    for (const one of typedOf(before)) if (!kept.has(one)) gone.add(one);
  };
  /** Do something that changes the record, and note what it threw away. */
  const act = (window, view) => {
    throwAway(window.view, view);
    record(window, view);
  };

  for (const window of windows) {
    // It draws before it asks: without a desk and without its way out of an
    // old reading, it has taken the other one up.
    window.takesUp = () => {
      if (window.fixes.forDesk()) return;
      if (read(window.fixes.trouble()).buttons.has("Load again")) return;
      empty(window);
    };
    window.heard = (words) => {
      const key = window.pressed?.key;
      if (key === "a" && /as it was read|as read/i.test(words)) {
        typed.add(`look ${window.current}`);
        act(window, new Map(window.view).set(`look ${window.current}`, true));
      } else if (key === "u" && words === "Taken back.") {
        const back = window.undo.pop();
        throwAway(window.view, back);
        window.redo.push(window.view);
        window.view = back;
      } else if (key === "U" && words === "Made again.") {
        const forth = window.redo.pop();
        throwAway(window.view, forth);
        window.undo.push(window.view);
        window.view = forth;
      }
    };
    window.fixes.load();
    app.step();
    await settle();
  }
  app.faults.on = true;

  /** Before the person does something else at the same place: what was asked
   * for is taken back, as by Escape. */
  function takeBack(window) {
    if (!window.fixes.waiting()) return;
    window.fixes.leave();
    window.pressed = null;
  }
  /** Before the person chooses a place: what was asked for elsewhere may go
   * without a word. */
  function choosing(window) {
    if (window.pressed) window.pressed.taken = true;
    overtaken(window);
  }

  const offers = (window) => window.fixes.forDesk()?.offers;
  /** A mark that the window shows: now and then one of the corrected figures. */
  const aMark = (window) => {
    const anew = window.fixes.page(PAGE).findings.filter((one) => one.added);
    return anew.length && next() < 0.4
      ? anew[between(next, 0, anew.length - 1)].id
      : `f${between(next, 1, 5)}`;
  };
  const rowsIn = (window) => [...window.view].filter(([key]) => key.startsWith("row "));

  function chooseCell(window) {
    const row = between(next, 1, 5);
    const column = between(next, 1, 3);
    const spot = { block: 1, row, column };
    window.chosen = {
      page: 1,
      at: 0,
      cell: placeIn(TABLE, spot, addedOf(window)),
    };
    return { row, column, own: starts(row, column) };
  }

  /** Type into the field that is open, and keep it or leave it open. `entered`
   * is what the record makes of it once it is among the changes. */
  function type(window, element, typed, entered) {
    const editing = window.fixes.editing(element);
    if (!editing) return;
    for (const [at, one] of typed) editing.typed(at, one);
    const values = typed.map(([, one]) => one).filter((one) => /^v\d/.test(one));
    window.field = { values, entered, element };
    if (next() < 0.6) keepField(window, () => editing.commit());
  }

  const holds = (window, one) => typedOf(written(window.fixes.entries())).includes(one);

  /** What was in a field that is no longer open, by whatever way it went: it is
   * among the changes, or it is named. While what is kept is being fetched, the
   * changes are to be replaced, and it can only be named. */
  function settled(window) {
    const { field } = window;
    window.field = null;
    if (!field) return;
    if (!window.loading && field.values.every((one) => holds(window, one))) {
      field.entered();
      return;
    }
    for (const one of field.values) {
      assert.ok(
        names(window, one),
        told(`${one}, typed, is not among the changes to be kept and is not named`),
      );
      named.add(one);
    }
  }

  function keepField(window, run) {
    run();
    settled(window);
  }

  /** What was typed or answered in a window and was never saved: it must be
   * named there. A mark that was answered is named as that. What the window has
   * seen kept, and another has since replaced, is not its own to name. */
  const unkept = (window) => {
    const somewhere = new Set(
      [...app.files.values()].flatMap((file) => typedOf(written(file.corrections))),
    );
    const seen = new Set(typedOf(window.base));
    return typedOf(window.view).filter((one) => !somewhere.has(one) && !seen.has(one));
  };
  const saidBy = (window) => said(window.fixes.trouble());
  const names = (window, one) =>
    saidBy(window).includes(one.startsWith("look") ? "you left as read" : one);

  /** The reading under way, as a window that follows it comes to see it. */
  async function follow(window) {
    const { document } = app;
    if (window.closed) return;
    if (document.deleted) {
      // Deleted elsewhere: the view is left, and the list lets go of it.
      const unsaved = window.fixes.unsaved();
      window.fixes.close();
      const lost = forgetDeleted([window.id]);
      if (unsaved) assert.deepEqual(lost, ["d.pdf"], told("deleted and not said"));
      assert.ok(!notSaved().some((one) => one.id === window.id), told("still held"));
      for (const one of [...typedOf(window.view), ...(window.field?.values ?? [])])
        gone.add(one);
      window.field = null;
      window.closed = true;
    } else if (document.live && !window.sawLive) {
      window.sawLive = true;
      startAgain(window);
    } else if (!document.live) {
      // What was held and has arrived since is no longer: the view is a new one.
      if (window.parked && !isHeld(window)) empty(window);
      window.sawLive = false;
      window.parked = false;
      if (!window.fixes.loaded()) window.fixes.load();
      else window.fixes.check();
    }
  }

  /** Changes that are kept and that this window took back. */
  const removals = (window) => {
    const onDisk = written(app.files.get(window.hash)?.corrections ?? []);
    return [...window.base]
      .filter(([key]) => onDisk.has(key) && !window.view.has(key))
      .map(takenBack);
  };

  const isHeld = (window) => notSaved().some((one) => one.id === window.id);

  /** The view learns that the document is read anew: what is not saved is named. */
  function startAgain(window) {
    const lost = unkept(window);
    const back = removals(window);
    window.fixes.reset(true);
    for (const one of lost) {
      assert.ok(names(window, one), told(`${one} went unsaid`));
      named.add(one);
    }
    for (const one of back)
      assert.ok(saidBy(window).includes(one), told(`"${one}" went unsaid`));
    empty(window);
  }

  /** Let the server answer until what was asked is answered. */
  async function until(promise) {
    let done = false;
    const value = promise.finally(() => {
      done = true;
    });
    for (let turn = 0; turn < 200 && !done; turn += 1) {
      app.step();
      await settle();
    }
    assert.ok(done, told("it never came to rest"));
    return value;
  }

  /** What was asked before this is answered before it, as on one connection. */
  async function drain() {
    while (app.step()) await settle();
  }

  const acts = {
    enter(window) {
      if (window.field) keepField(window, () => window.fixes.save());
    },
    escape(window) {
      if (!window.field) return;
      // The person's own choice.
      for (const one of window.field.values) gone.add(one);
      window.field = null;
      window.fixes.leave();
    },
    /** The other window reads the document again, and this one learns of it
     * only when the reading has ended: its fetch of what is kept then takes as
     * long as any answer. */
    async missed(window) {
      const other = windows.find((one) => one !== window);
      if (other.closed || other.loading || other.field || app.document.live) return;
      other.answered = false;
      await acts.readAgain(other);
      await settle();
      if (!app.document.live) return;
      app.readEnds(true);
      await settle();
      await follow(window);
    },
    /** A click elsewhere. */
    elsewhere(window) {
      if (window.field) keepField(window, () => window.fixes.settle());
    },
    async readAgain(window) {
      if (app.document.live || window.sawLive || window.parked || next() < 0.5) return;
      takeBack(window);
      // As the page does: keep what is typed, wait, and ask about the rest.
      const asked = window.fixes.settled();
      settled(window);
      const found = await until(asked);
      if (!found.unsaved) assert.deepEqual(removals(window), [], told("not saved"));
      const shownNow =
        window.hash === app.document.result &&
        !window.loading &&
        !app.document.deleted &&
        // Of a reading that is gone the record is not kept up.
        !read(window.fixes.trouble()).buttons.has("Load again");
      if (shownNow && !found.unknown) {
        // The number asked about: what is kept, and what only stands here.
        const all = new Set([
          ...written(app.file.corrections).keys(),
          ...window.view.keys(),
        ]);
        assert.equal(found.changes + found.left, all.size, told("the number"));
      }
      const asks = found.unsaved || found.unknown || found.changes + found.left > 0;
      if (asks && next() < 0.5) return;
      await drain();
      if (app.document.live || app.document.deleted) return;
      app.document.live = true;
      window.sawLive = true;
      startAgain(window);
    },
    async closeList(window) {
      const close = read(window.fixes.trouble()).buttons.get("Close this list");
      if (!close) return;
      close();
      await drain();
      await settle();
      // Where the app did not close it, it is still shown.
      if (app.earlier().length && !app.document.live && !app.document.deleted)
        assert.ok(
          read(window.fixes.trouble()).buttons.has("Close this list"),
          told("the list went unclosed"),
        );
    },
    async remove(window) {
      if (next() < 0.75) return;
      takeBack(window);
      overtaken(window);
      await drain();
      if (app.document.deleted) return;
      app.document.deleted = true;
      for (const one of [...typedOf(window.view), ...(window.field?.values ?? [])])
        gone.add(one);
      window.field = null;
      // From the document's own view, or from the list, the view left.
      if (next() < 0.5) {
        window.fixes.forget();
        assert.equal(window.fixes.unsaved(), false, told("unsaved after deleting"));
      } else {
        window.fixes.close();
        forget(window.id);
      }
      window.closed = true;
      assert.equal(noteOf(window.id), undefined, told("a note outlives it"));
      assert.ok(!notSaved().some((one) => one.id === window.id), told("still held"));
    },
    loadAgain(window) {
      const { buttons } = read(window.fixes.trouble());
      if (!buttons.has("Load again")) return;
      // What is not saved was listed, and the browser asked: it goes.
      for (const one of unkept(window)) {
        assert.ok(names(window, one), told(`${one} is not listed`));
        gone.add(one);
      }
      forget(window.id);
      choosing(window);
      window.again(false);
      empty(window);
      window.how = "";
      window.threw = false;
      window.clashed = [];
      window.refused = [];
      if (app.document.live) window.sawLive = true;
      else window.fixes.load();
    },
    cell(window) {
      choosing(window);
      window.current = null;
      const { own } = chooseCell(window);
      if (!offers(window)?.change) return;
      window.fixes.change();
      const key = cellKey(own.row, own.column);
      const back = next() < 0.1 && window.view.has(key);
      const now = back ? own.text : value();
      type(window, ELEMENTS[0], [[0, now]], () =>
        act(
          window,
          back ? without(window.view, key) : new Map(window.view).set(key, now),
        ),
      );
    },
    text(window) {
      choosing(window);
      window.current = null;
      window.chosen = { page: 1, at: 1 };
      if (!offers(window)?.change) return;
      window.fixes.change();
      const now = value();
      type(window, ELEMENTS[1], [[0, now]], () =>
        act(window, new Map(window.view).set("text", now)),
      );
    },
    row(window) {
      choosing(window);
      // Where the mark says a row is missing, that is where it goes.
      const missing = next() < 0.3 && stands(window.view).f3 === "open";
      window.current = missing ? "f3" : null;
      const { row } = chooseCell(window);
      const offer = offers(window)?.row;
      if (!offer) return;
      const before = missing ? 4 : row;
      window.fixes.addRow();
      const free = [1, 2, 3].filter((column) => !(column === 1 && before === 3));
      const texts = ["", "", ""];
      for (const column of free) texts[column - 1] = value();
      // A field for each column that the new row has a cell in.
      const typed = free.map((column) => [column - 1, texts[column - 1]]);
      type(window, ELEMENTS[0], typed, () => {
        const id = window.fixes
          .entries()
          .find(
            (entry) =>
              "row_added" in entry && !window.view.has(`row ${entry.row_added.id}`),
          )?.row_added.id;
        assert.ok(id, told("no row was added"));
        act(window, new Map(window.view).set(`row ${id}`, [before, ...texts]));
      });
    },
    rowCell(window) {
      const rows = rowsIn(window);
      if (!rows.length) return;
      choosing(window);
      window.current = null;
      const [key, [before, ...texts]] = rows[between(next, 0, rows.length - 1)];
      const column = before === 3 ? between(next, 2, 3) : between(next, 1, 3);
      const added = key.slice(4);
      window.chosen = {
        page: 1,
        at: 0,
        cell: { block: 1, row: before, column, added },
      };
      if (!offers(window)?.change) return;
      window.fixes.change();
      const now = value();
      type(window, ELEMENTS[0], [[0, now]], () => {
        texts[column - 1] = now;
        act(window, new Map(window.view).set(key, [before, ...texts]));
      });
    },
    takeOut(window) {
      takeBack(window);
      choosing(window);
      const rows = rowsIn(window);
      if (!rows.length) return;
      window.current = null;
      const [key, [before]] = rows[between(next, 0, rows.length - 1)];
      const added = key.slice(4);
      window.chosen = {
        page: 1,
        at: 0,
        cell: { block: 1, row: before, column: 2, added },
      };
      if (!offers(window)?.takeOut) return;
      window.fixes.forDesk().takeOut();
      act(window, without(window.view, key));
    },
    putBack(window) {
      takeBack(window);
      choosing(window);
      const places = [...window.view.keys()].filter((key) => key.startsWith("cell"));
      if (!places.length) return;
      window.current = null;
      const key = places[between(next, 0, places.length - 1)];
      const [row, column] = key.slice(5).split(",").map(Number);
      window.chosen = { page: 1, at: 0, cell: { block: 1, row, column } };
      if (!offers(window)?.putBack) return;
      window.fixes.forDesk().putBack();
      act(window, without(window.view, key));
    },
    right(window) {
      takeBack(window);
      choosing(window);
      window.chosen = { page: 1, at: 0 };
      window.current = aMark(window);
      if (!offers(window)?.right) return;
      typed.add(`look ${window.current}`);
      window.fixes.right();
      act(window, new Map(window.view).set(`look ${window.current}`, true));
    },
    undo(window) {
      // While something is typed, undoing does nothing.
      if (window.field) return window.fixes.undo();
      takeBack(window);
      const desk = offers(window);
      if (!desk) return;
      assert.equal(desk.undo, window.undo.length > 0, told("Undo is offered"));
      if (!desk.undo) return;
      // The button, which acts at once; the key is pressed in "press".
      window.fixes.forDesk().undo();
      const back = window.undo.pop();
      throwAway(window.view, back);
      window.redo.push(window.view);
      window.view = back;
    },
    redo(window) {
      takeBack(window);
      const desk = offers(window);
      if (!desk) return;
      assert.equal(desk.redo, window.redo.length > 0, told("Redo is offered"));
      if (!desk.redo) return;
      // The button, which acts at once; the key is pressed in "press".
      window.fixes.forDesk().redo();
      const forth = window.redo.pop();
      throwAway(window.view, forth);
      window.undo.push(window.view);
      window.view = forth;
    },
    /** E, A, U or ⇧U, wherever the window has got to. */
    press(window) {
      // While one waits, other letters do nothing; in a field they are typed.
      if (window.fixes.waiting() || window.field) return;
      const key = ["e", "a", "u", "U"][between(next, 0, 3)];
      const where = next();
      if (!window.move && where < 0.35) {
        window.current = null;
        chooseCell(window);
      } else if (!window.move && where < 0.7) {
        window.chosen = { page: 1, at: 0 };
        window.current = aMark(window);
      }
      window.pressed = { key, words: window.words, opened: false, taken: false };
      if (key === "e") window.fixes.edit();
      else if (key === "a") window.fixes.right();
      else if (key === "u") window.fixes.undo();
      else window.fixes.redo();
    },
    /** To a place whose page is not in yet, by a click or a key. */
    goes(window) {
      if (window.move) return;
      if (window.pressed) window.pressed.taken = true;
      // As the view opens, or turns to another, nothing is shown yet.
      if (next() < 0.5) {
        window.chosen = null;
        window.current = null;
      }
      let end;
      const promise = new Promise((done) => {
        end = done;
      });
      window.move = { promise, end };
    },
    /** The page is in, or could not be had. */
    arrives(window) {
      const { move } = window;
      if (!move) return;
      const there = next() < 0.9;
      // Arriving chooses another place than the one that was acted on.
      if (window.pressed && (window.chosen || window.current))
        window.pressed.taken = true;
      if (there) {
        window.chosen = { page: 1, at: 0 };
        window.current = next() < 0.5 ? aMark(window) : null;
      }
      window.move = null;
      move.end(there);
    },
    /** The app answers again. */
    back(window) {
      window.fixes.retry();
    },
    close(window) {
      const { buttons } = read(window.fixes.trouble());
      if (!buttons.has("Close")) return;
      window.clashed = [];
      window.refused = [];
      window.how = "";
      window.threw = false;
      buttons.get("Close")();
    },
    again(window) {
      const { buttons } = read(window.fixes.trouble());
      buttons.get("Try again")?.();
      buttons.get("Ask again")?.();
    },
    leave(window) {
      // What was asked for is left with the view.
      choosing(window);
      // Held where not all is saved, and taken up again; else loaded anew. What
      // was held already is still held by a view that never took it up.
      window.fixes.settle();
      settled(window);
      const held = window.fixes.unsaved() || (window.parked && isHeld(window));
      window.again();
      if (!held) empty(window);
      // Nothing is loaded while it is read.
      if (app.document.live) {
        window.sawLive = true;
        window.parked = held;
      } else {
        window.parked = false;
        window.fixes.load();
      }
    },
    resolve(window) {
      const { buttons } = read(window.fixes.trouble());
      if (!buttons.has("Keep both")) return;
      takeBack(window);
      const { theirs } = window;
      if (next() < 0.75) {
        const { made, clashed } = together(window.base, window.view, theirs);
        for (const one of typedOf(new Map(clashed))) gone.add(one);
        const onto = (step) => together(window.base, step, theirs).made;
        window.undo = apart(window.undo.map(onto), made);
        window.redo = apart(window.redo.map(onto), made);
        throwAway(window.view, made);
        window.view = made;
        window.base = theirs;
        window.clashed.push(...typedOf(new Map(clashed)));
        window.how = "both";
        buttons.get("Keep both")();
      } else {
        // Asked for in so many words.
        throwAway(window.view, theirs);
        window.view = theirs;
        window.base = theirs;
        window.undo = [];
        window.redo = [];
        window.how = "theirs";
        window.threw = true;
        buttons.get("Use what the other window saved")();
      }
      window.inConflict = false;
      // Until the person does something else, no change of theirs is called kept.
      window.answered = true;
    },
  };
  const DEALT = [
    ["cell", 0.16],
    ["text", 0.2],
    ["row", 0.26],
    ["rowCell", 0.32],
    ["takeOut", 0.36],
    ["putBack", 0.4],
    ["right", 0.46],
    ["undo", 0.54],
    ["redo", 0.6],
    ["press", 0.74],
    ["goes", 0.77],
    ["arrives", 0.81],
    ["back", 0.83],
    ["again", 0.86],
    ["close", 0.87],
    ["leave", 0.9],
    ["readAgain", 0.925],
    ["loadAgain", 0.94],
    ["closeList", 0.955],
    ["remove", 0.965],
    ["resolve", 1],
  ];
  // What is done to an open field, and what can be done with one open.
  const AT_A_FIELD = [
    ["enter", 0.27],
    ["escape", 0.32],
    ["elsewhere", 0.48],
    ["undo", 0.54],
    ["leave", 0.66],
    ["readAgain", 0.72],
    ["remove", 0.73],
    ["cell", 0.82],
    ["missed", 1],
  ];

  /** Compare one window with the record, and with the file. */
  function check(window) {
    if (window.closed) return;
    const { pressed } = window;
    if (pressed && !window.fixes.waiting()) {
      window.pressed = null;
      // The field that a key opened is left as it was.
      if (pressed.opened && window.fixes.typing() && !window.field)
        window.fixes.leave();
      assert.ok(
        pressed.opened || pressed.taken || window.words > pressed.words,
        told(`${window.key}: ${pressed.key} did nothing, and nothing was said`),
      );
    }
    assert.doesNotMatch(saidBy(window), /no such/, told("what became of it"));
    // A field that the app closed itself.
    if (window.field && !window.fixes.typing()) settled(window);
    for (const one of saidBy(window).match(/v\d+-\d+x?/g) ?? []) named.add(one);
    if (window.parked) {
      // Held, unless what was on its way has arrived meanwhile.
      if (isHeld(window))
        assert.match(saidBy(window), /not saved yet/, told("held and not said"));
      else assert.deepEqual(window.base, window.view, told("let go unsaved"));
      return;
    }
    // What is shown as not saved of a reading that is gone is listed.
    if (read(window.fixes.trouble()).buttons.has("Load again")) {
      for (const one of unkept(window))
        assert.ok(names(window, one), told(`${one} is not listed`));
      assert.equal(window.fixes.forDesk(), undefined, told("offered over it"));
      return;
    }
    if (window.loading) return;
    const trouble = said(window.fixes.trouble());
    const conflict = read(window.fixes.trouble()).buttons.has("Keep both");
    if (conflict && !window.inConflict) window.theirs = window.lastTold;
    window.inConflict = conflict;
    const held = written(window.fixes.entries());
    assert.ok(
      equal(held, window.view),
      told(`${window.key} holds ${shown(held)}, and should ${shown(window.view)}`),
    );
    const desk = window.fixes.forDesk();
    if (window.answered)
      assert.notEqual(desk?.done, "kept", told("kept, after a clash was answered"));
    const nothingUnsaved = !window.fixes.unsaved() && !conflict;
    const saysSaved = said(window.fixes.saving()).includes("Saved");
    if (nothingUnsaved || saysSaved || desk?.done === "kept") {
      assert.ok(
        equal(window.base, window.view),
        told(
          `${window.key} says saved, and the file has of its own ${shown(window.base)}, not ${shown(window.view)}`,
        ),
      );
    }
    // What another window's save stood over is never called kept, and stays
    // named until the note is closed, after leaving and coming back too.
    if (window.how && !conflict) {
      assert.match(trouble, /other window/, told(`no note of the clash: ${trouble}`));
      if (window.how === "theirs" || window.clashed.length) {
        assert.doesNotMatch(trouble, /[Yy]our change (is|was) kept/, told(trouble));
      }
      if (window.threw)
        assert.match(trouble, /what you had changed here was not/, told(trouble));
      for (const one of window.clashed) {
        const gone_ = one.startsWith("look ") ? "as read" : one;
        assert.ok(trouble.includes(gone_), told(`${one} is not named: ${trouble}`));
      }
    }

    // What the server would not keep is said until the note is closed.
    for (const one of window.refused)
      assert.ok(trouble.includes(one), told(`${one} was refused and not said`));

    const page = window.fixes.page(PAGE);
    const states = Object.fromEntries(
      page.findings.map((one) => [one.id, one.state ?? "open"]),
    );
    const read_ = Object.fromEntries(
      Object.entries(states).filter(([id]) => !id.startsWith("tables-")),
    );
    assert.deepEqual(read_, stands(window.view), told("where the marks stand"));
    // A mark of the corrected figures is answered or open, as any other.
    for (const [id, state] of Object.entries(states)) {
      if (!id.startsWith("tables-")) continue;
      const should = window.view.has(`look ${id}`) ? "looked_at" : "open";
      assert.equal(state, should, told(`where ${id} stands`));
    }
    // A mark that is not answered by a change says of a table that was changed
    // that what it says is from before.
    const inTable = [...window.view.keys()].some(
      (key) => key.startsWith("cell") || key.startsWith("row "),
    );
    for (const one of page.findings) {
      // What was found since says nothing of before.
      if (one.element !== "t" || one.added || states[one.id] === "changed") continue;
      assert.equal(Boolean(one.since), inTable, told(`${one.id} since the change`));
    }
    // There are as many places to step through as the page has marks.
    const places = window.fixes.places(DOCUMENT.findings);
    assert.equal(
      places.doubtful + places.does_not_add_up,
      page.findings.filter((one) => one.kind !== "could_not_be_judged").length,
      told("the places"),
    );
    const answer = verdict(window.fixes.document(DOCUMENT, page.findings));
    const words = `${answer.head}. ${answer.text}`;
    const open = Object.values(states).filter((one) => one === "open").length;
    const counts = window.fixes.document(DOCUMENT, page.findings).findings;
    assert.equal(counts.doubtful + counts.does_not_add_up, open, told("the count"));
    if (changes(window.view)) {
      assert.doesNotMatch(words, /No problem found/, told(words));
      assert.doesNotMatch(answer.head, /dealt with/, told(words));
      assert.match(words, /what you changed/i, told(words));
    }
    // The list of documents, from what is kept and what is not saved here.
    if (app.document.live || window.hash !== app.document.result) return;
    const file = [...written(app.file.corrections).keys()];
    const left = file.filter((key) => key.startsWith("look")).length;
    const listed = listedWords({
      ...DOCUMENT,
      corrected: file.length ? { changed: file.length - left, left } : undefined,
      unsaved: window.fixes.unsaved(),
    });
    if (window.fixes.unsaved()) assert.match(listed, /not saved/, told(listed));
    if (changes(window.view))
      assert.doesNotMatch(listed, /No problem found/, told(listed));
  }

  for (let step = 0; step < 90; step += 1) {
    const turn = next();
    const window = windows[between(next, 0, 1)];
    if (turn < 0.5 && !window.closed) {
      const dealt = next();
      const [name] = (window.field ? AT_A_FIELD : DEALT).find(
        ([, upTo]) => dealt < upTo,
      );
      trail.push(`${window.key} ${name}${window.loading ? " (fetching)" : ""}`);
      if (name !== "resolve") window.answered = false;
      // Another begun on keeps the one that is open.
      if (name === "cell" && window.field) acts.elsewhere(window);
      await acts[name](window);
    } else if (turn < 0.6) {
      trail.push(`${window.key} follows`);
      await follow(window);
    } else if (turn < 0.63 && app.document.live) {
      const another = next() < 0.7;
      trail.push(`the reading ends${another ? "" : " as the one before"}`);
      app.readEnds(another);
    } else {
      trail.push("server");
      app.step();
    }
    await settle();
    for (const one of windows) check(one);
  }

  // The app answers again, a reading under way ends, and each window is brought
  // to its end.
  app.faults.on = false;
  for (const window of windows) if (!window.closed) acts.elsewhere(window);
  // Each window gets where it was going.
  for (const window of windows) if (!window.closed) acts.arrives(window);
  await settle();
  if (app.document.live) app.readEnds(true);
  for (const window of windows) {
    await follow(window);
    await settle();
  }
  for (let round = 0; round < 300; round += 1) {
    while (app.step()) {
      await settle();
      for (const one of windows) check(one);
    }
    let open = false;
    for (const window of windows) {
      if (window.closed) continue;
      const { buttons } = read(window.fixes.trouble());
      if (buttons.has("Load again")) {
        trail.push(`${window.key} loads again`);
        acts.loadAgain(window);
        open = true;
      } else if (window.loading) {
        if (!buttons.has("Try again")) continue;
        buttons.get("Try again")();
        open = true;
      } else if (buttons.has("Keep both")) {
        trail.push(`${window.key} resolve`);
        acts.resolve(window);
        open = true;
      } else if (window.fixes.unsaved()) {
        buttons.get("Try again")?.();
        open = true;
      }
    }
    for (const window of windows) {
      if (window.closed) continue;
      const ask = read(window.fixes.trouble()).buttons.get("Ask again");
      if (!ask) continue;
      ask();
      open = true;
    }
    await settle();
    for (const one of windows) check(one);
    if (!open && !app.waiting) break;
  }

  // Nothing that a key asked for waits.
  for (const window of windows) {
    if (window.closed) continue;
    assert.equal(window.fixes.waiting(), false, told(`${window.key} still waits`));
    assert.doesNotMatch(said(window.fixes.saving()), /Waiting|Opening/, told("waits"));
  }

  // Every change of an earlier reading whose list was not closed is shown, and
  // the list of documents does not call the document clean meanwhile.
  const left = app.document.deleted
    ? []
    : app.earlier().flatMap((file) => [...written(file.corrections)]);
  for (const window of windows) {
    if (window.closed || window.hash !== app.document.result) continue;
    const words = saidBy(window);
    for (const [key, value] of left) {
      const sought = key.startsWith("look")
        ? ["you left as read"]
        : typedOf(new Map([[key, value]]));
      for (const one of sought)
        assert.ok(words.includes(one), told(`${one} of an earlier reading is gone`));
    }
  }
  if (left.length) {
    const listed = listedWords({ ...DOCUMENT, earlier: true });
    assert.doesNotMatch(listed, /No problem found/, told(listed));
  }

  const inFile = new Set(
    [...app.files.values()].flatMap((file) => typedOf(written(file.corrections))),
  );
  for (const window of windows) {
    if (window.closed) continue;
    assert.equal(window.fixes.unsaved(), false, told(`${window.key} is not saved`));
  }
  for (const one of typed)
    assert.ok(
      inFile.has(one) || gone.has(one) || named.has(one),
      told(`${one} was lost`),
    );
}

test("nothing is lost unseen, and no more is said than the file holds", async () => {
  for (let seed = 1; seed <= 500; seed += 1) await run(seed);
});
