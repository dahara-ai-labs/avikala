// Rules B and C of correcting (14.8), held against a record of their own. Two
// windows drive the real controller in random order: they change cells and a
// text, add, change and take out rows, answer marks, undo and redo, keep both or
// take the other's, try again, and leave the document and come back. The server
// refuses, fails, loses its answers and answers late and out of order.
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
  "../../src/slm_ocr_app/web/corrections/controller.js"
);
const { placeIn } = await import("../../src/slm_ocr_app/web/table/grid.js");
const { listedWords, verdict } = await import("../../src/slm_ocr_app/web/state.js");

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

const HASHES = {
  document: `sha256:${"1".repeat(64)}`,
  result: `sha256:${"2".repeat(64)}`,
};

function fits(entry) {
  if ("finding" in entry) return true;
  if ("row_added" in entry) return entry.now.length === 3 && entry.row_added.before > 1;
  const { element, row, column } = entry.place;
  if (element === "q") return entry.read === "Some words";
  // A place inside a merged cell is no place.
  const own = starts(row, column);
  return own.row === row && own.column === column && entry.read === own.text;
}

function server(next) {
  let file = { schema_version: "1.0.0", ...HASHES, revision: 1, corrections: [] };
  const waiting = [];
  const faults = { on: false };
  const answer = (status, body) => new Response(JSON.stringify(body), { status });
  const hooks = { wrote: () => {}, told: () => {} };

  function handle(who, init) {
    if (!init.body) {
      hooks.told(who, file);
      return answer(200, file);
    }
    const sent = JSON.parse(init.body);
    if (sent.revision !== file.revision) {
      hooks.told(who, file);
      return answer(409, { error: "Saved from another window.", current: file });
    }
    if (!sent.corrections.every(fits))
      return answer(422, { error: "That is not of this document." });
    file = { ...sent, revision: file.revision + 1 };
    hooks.wrote(who, file);
    return answer(200, { revision: file.revision });
  }

  const send = (_, init) =>
    new Promise((resolve, reject) => {
      const who = init.headers.Authorization.slice("Bearer ".length);
      const fault = faults.on ? next() : 1;
      waiting.push(() => {
        if (fault < 0.08) return reject(new TypeError("no answer"));
        if (fault < 0.13)
          return resolve(answer(507, { error: "The change was not saved." }));
        const answered = handle(who, init);
        // Written, and the answer lost on its way.
        if (fault < 0.24 && init.body) return reject(new TypeError("no answer"));
        resolve(answered);
      });
    });

  return {
    send,
    faults,
    hooks,
    get file() {
      return file;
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
    const label = values.find((value) => typeof value === "string");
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
    undo: [],
    redo: [],
    inConflict: false,
    loading: true,
    /** What was stood over or thrown away and is still to be shown. */
    clashed: [],
    how: "",
    /** Whether something was thrown away for what another saved, still unread. */
    threw: false,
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
    redraw() {},
    say() {},
    announceNext() {},
    focus() {},
    showText() {},
    name: () => "d.pdf",
    find: (element) => ({
      page: 1,
      element: ELEMENTS.find((one) => one.id === element),
    }),
    lost() {},
    stay() {},
  };
  // A tab of its own: what one holds of the document, the other does not.
  const make = () => correcting({ send: app.send, key, id: `d${key}`, host });
  window.fixes = make();
  window.again = () => {
    window.fixes.close();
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

async function run(seed) {
  const next = chance(seed);
  const app = server(next);
  const windows = [opened(app, "w0"), opened(app, "w1")];
  const byKey = (key) => windows[Number(key.slice(1))];
  const typed = new Set();
  const gone = new Set();
  const trail = [];
  const told = (what) =>
    `seed ${seed}, step ${trail.length}: ${what}\n${trail.slice(-12).join("\n")}`;
  app.hooks.wrote = (who, file) => {
    byKey(who).base = written(file.corrections);
  };
  const lastTold = new Map();
  app.hooks.told = (who, file) => {
    lastTold.set(who, written(file.corrections));
    const window = byKey(who);
    if (!window.loading) return;
    // What the view starts from.
    window.loading = false;
    window.view = written(file.corrections);
    window.base = window.view;
    window.undo = [];
    window.redo = [];
  };
  let number = 0;
  const value = () => {
    number += 1;
    const made = `v${seed}-${number}`;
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
    window.fixes.load();
    app.step();
    await settle();
  }
  app.faults.on = true;

  const offers = (window) => window.fixes.forDesk()?.offers;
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

  /** Type into what is open and keep it. */
  function type(window, element, values) {
    const editing = window.fixes.editing(element);
    if (!editing) return false;
    for (const [at, one] of values.entries()) editing.typed(at, one);
    editing.commit();
    return true;
  }

  const acts = {
    cell(window) {
      window.current = null;
      const { own } = chooseCell(window);
      if (!offers(window)?.change) return;
      window.fixes.change();
      const key = cellKey(own.row, own.column);
      const back = next() < 0.1 && window.view.has(key);
      const now = back ? own.text : value();
      if (!type(window, ELEMENTS[0], [now])) return;
      act(
        window,
        back ? without(window.view, key) : new Map(window.view).set(key, now),
      );
    },
    text(window) {
      window.current = null;
      window.chosen = { page: 1, at: 1 };
      if (!offers(window)?.change) return;
      window.fixes.change();
      const now = value();
      if (type(window, ELEMENTS[1], [now]))
        act(window, new Map(window.view).set("text", now));
    },
    row(window) {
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
      const fields = window.fixes.editing(ELEMENTS[0]);
      if (!fields) return;
      for (const column of free) fields.typed(column - 1, texts[column - 1]);
      fields.commit();
      const id = window.fixes
        .entries()
        .find(
          (entry) =>
            "row_added" in entry && !window.view.has(`row ${entry.row_added.id}`),
        )?.row_added.id;
      assert.ok(id, told("no row was added"));
      act(window, new Map(window.view).set(`row ${id}`, [before, ...texts]));
    },
    rowCell(window) {
      const rows = rowsIn(window);
      if (!rows.length) return;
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
      if (!type(window, ELEMENTS[0], [now])) return;
      texts[column - 1] = now;
      act(window, new Map(window.view).set(key, [before, ...texts]));
    },
    takeOut(window) {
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
      window.chosen = { page: 1, at: 0 };
      window.current = `f${between(next, 1, 5)}`;
      if (!offers(window)?.right) return;
      typed.add(`look ${window.current}`);
      window.fixes.right();
      act(window, new Map(window.view).set(`look ${window.current}`, true));
    },
    undo(window) {
      const desk = offers(window);
      if (!desk) return;
      assert.equal(desk.undo, window.undo.length > 0, told("Undo is offered"));
      if (!desk.undo) return;
      window.fixes.undo();
      const back = window.undo.pop();
      throwAway(window.view, back);
      window.redo.push(window.view);
      window.view = back;
    },
    redo(window) {
      const desk = offers(window);
      if (!desk) return;
      assert.equal(desk.redo, window.redo.length > 0, told("Redo is offered"));
      if (!desk.redo) return;
      window.fixes.redo();
      const forth = window.redo.pop();
      throwAway(window.view, forth);
      window.undo.push(window.view);
      window.view = forth;
    },
    close(window) {
      const { buttons } = read(window.fixes.trouble());
      if (!buttons.has("Close")) return;
      window.clashed = [];
      window.how = "";
      window.threw = false;
      buttons.get("Close")();
    },
    again(window) {
      read(window.fixes.trouble()).buttons.get("Try again")?.();
    },
    leave(window) {
      // Held where not all is saved, and taken up again; else loaded anew.
      const held = window.fixes.unsaved();
      window.again();
      window.loading = !held;
      window.fixes.load();
    },
    resolve(window) {
      const { buttons } = read(window.fixes.trouble());
      if (!buttons.has("Keep both")) return;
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
    ["cell", 0.2],
    ["text", 0.26],
    ["row", 0.34],
    ["rowCell", 0.42],
    ["takeOut", 0.47],
    ["putBack", 0.53],
    ["right", 0.61],
    ["undo", 0.72],
    ["redo", 0.8],
    ["again", 0.84],
    ["close", 0.86],
    ["leave", 0.91],
    ["resolve", 1],
  ];

  /** Compare one window with the record, and with the file. */
  function check(window) {
    if (window.loading) return;
    const trouble = said(window.fixes.trouble());
    const conflict = read(window.fixes.trouble()).buttons.has("Keep both");
    if (conflict && !window.inConflict) window.theirs = lastTold.get(window.key);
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

    const page = window.fixes.page(PAGE);
    const states = Object.fromEntries(
      page.findings.map((one) => [one.id, one.state ?? "open"]),
    );
    assert.deepEqual(states, stands(window.view), told("where the marks stand"));
    // A mark that is not answered by a change says of a table that was changed
    // that what it says is from before.
    const inTable = [...window.view.keys()].some(
      (key) => key.startsWith("cell") || key.startsWith("row "),
    );
    for (const one of page.findings) {
      if (one.element !== "t" || states[one.id] === "changed") continue;
      assert.equal(Boolean(one.since), inTable, told(`${one.id} since the change`));
    }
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
    if (turn < 0.55 && !window.loading) {
      const dealt = next();
      const [name] = DEALT.find(([, upTo]) => dealt < upTo);
      trail.push(`${window.key} ${name}`);
      if (name !== "resolve") window.answered = false;
      acts[name](window);
    } else {
      trail.push("server");
      app.step();
    }
    await settle();
    for (const one of windows) check(one);
  }

  // The app answers again, and each window is brought to its end.
  app.faults.on = false;
  for (let round = 0; round < 300; round += 1) {
    while (app.step()) {
      await settle();
      for (const one of windows) check(one);
    }
    let open = false;
    for (const window of windows) {
      if (window.loading) continue;
      const { buttons } = read(window.fixes.trouble());
      if (buttons.has("Keep both")) {
        trail.push(`${window.key} resolve`);
        acts.resolve(window);
        open = true;
      } else if (window.fixes.unsaved()) {
        buttons.get("Try again")?.();
        open = true;
      }
    }
    await settle();
    for (const one of windows) check(one);
    if (!open && !app.waiting) break;
  }

  const inFile = new Set(typedOf(written(app.file.corrections)));
  for (const window of windows)
    assert.equal(window.fixes.unsaved(), false, told(`${window.key} is not saved`));
  for (const one of typed)
    assert.ok(inFile.has(one) || gone.has(one), told(`${one} was lost`));
}

test("nothing is lost unseen, and no more is said than the file holds", async () => {
  for (let seed = 1; seed <= 500; seed += 1) await run(seed);
});
