// Correcting, as the document view does it (14.8): what is being typed, what a
// change does, and what the screen says of saving. The view keeps what is chosen
// and draws; the changes and their saving are the session's.

import { failureNotes, onFailure } from "../downloads/failed.js";
import { REST_AS_READ } from "../marks/model.js";
import { sign } from "../signs.js";
import { sinceChanged } from "../state.js";
import { standsAt } from "../table/grid.js";
import { marked } from "../text/marked.js";
import { nameOf } from "../text/text.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { DONE } from "./actions.js";
import { rechecks } from "./checked.js";
import {
  allChecked,
  changedAny,
  changesOf,
  dealt,
  openCounts,
  placeCounts,
  someChecked,
} from "./dealt.js";
import { earlier } from "./earlier.js";
import { wentNotes } from "./gone.js";
import {
  forget,
  hold,
  isOrdered,
  noteOf,
  notSaved,
  onlyThere,
  refuse,
  setNote,
  take,
} from "./held.js";
import {
  about,
  addRow,
  changeRow,
  correctionAt,
  lookAt,
  put,
  removeRow,
  touches,
} from "./model.js";
import { offers } from "./offers.js";
import { session } from "./session.js";

// For how long why something was not done is seen.
const SEEN_FOR = 5000;
// Why nothing can go on paper, by what stands in the way of what is kept.
const NOT_CURRENT = {
  conflict:
    "Another window saved changes here too, so nothing was printed. " +
    "Say which to keep, then print.",
  another: "It was read again in another window, so nothing was printed.",
  deleted: "It was deleted in another window, so nothing was printed.",
  silent: "The app does not answer, so nothing was printed.",
};

// So much of a text that was not kept is shown; all of it is there to be copied.
const SHOWN = 200;

/** @type {WeakMap<Entry, { where: string, answer?: string }>} Where the person
 *   made each entry, in words, and for an answer what they answered: said of one
 *   that the app would not keep, also from a view that is opened later. */
const madeAt = new WeakMap();

/** @typedef {import("../types.js").DocumentShape} DocumentShape */
/** @typedef {import("../types.js").Element} Element */
/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").PageShape} PageShape */
/** @typedef {import("../text/text.js").Typing} Typing */
/** @typedef {import("./model.js").Entry} Entry */

/**
 * The place that is chosen.
 *
 * @typedef {object} Spot
 * @property {number} page
 * @property {number} at
 * @property {number} [block]
 * @property {number} [caption]
 * @property {import("../table/grid.js").Chosen} [cell]
 */

/** @typedef {import("./held.js").Lost} Lost */

/**
 * What the document view is asked for.
 *
 * @typedef {object} Host
 * @property {() => Spot | null} chosen
 * @property {(spot: Spot) => void} choose Set what is chosen, without drawing.
 * @property {(spot: Spot) => Element | undefined} elementAt
 * @property {() => Finding | null} current The mark at hand, as it now stands.
 * @property {(by: 1) => void} step To the next mark.
 * @property {() => void} redraw Everything that shows a change.
 * @property {(say: string) => void} say Tell a screen reader.
 * @property {(said: string) => void} announceNext Before the next mark is told.
 * @property {(to: "field" | "next" | "place") => void} focus
 * @property {() => void} showText Where the text is not on the screen, show it.
 * @property {() => string} name The document's.
 * @property {(element: string) => { page: number, element: Element } | undefined} find
 * @property {() => void} lost The app did not answer a save.
 * @property {() => boolean} ended Whether an app that keeps nothing has stopped, so
 *   that nothing can be saved any more.
 * @property {() => void} stay Drop a move that was asked for and has not arrived.
 * @property {() => Promise<boolean> | null} going The move that is under way, which
 *   resolves to whether the window got there; `null` where it is where it shows.
 * @property {() => void} reopen Open the document anew, the page staying.
 */

/** @param {Element | undefined} element @param {number | undefined} block */
const tableOf = (element, block) => {
  const held = element?.blocks[(block ?? 1) - 1];
  return held?.kind === "table" ? held.table : undefined;
};

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {Host} options.host
 */
export function correcting({ send, key, id, host }) {
  /** @type {ReturnType<typeof session> | undefined} */
  let kept;
  // The changes of earlier readings, which this one does not show.
  const before = earlier({ send, key, id, changed: () => host.redraw() });
  // Whether what is kept of the reading shown is being fetched.
  let fetching = true;
  /** @type {(Typing & { element: string, page: number, at: number, was: string,
   *   read: string, where: string }) | null} What is typed, what stood there when
   *   it began, what was read there, and the place in words. */
  let editing = null;
  // What of a note was copied last.
  /** @type {{ text: string } | undefined} */
  let copied;
  // An act that a key asked for before it could be done: while what is kept was
  // fetched, or the window was still on its way to a place. It is of one place,
  // one reading and one fetching, and when those are through it is done, or let
  // go of. `on` is what was chosen, `null` until the window has arrived.
  /** @typedef {{ run: () => void, field: boolean, on: string | null,
   *   result: string | undefined }} Wish */
  /** @type {Wish | null} */
  let wished = null;
  // Why what was asked for was not done, while it is still seen.
  let why = "";
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let whyFor;
  // After a change, while the person is still at its place.
  let done = false;
  // How many entries of the note the app had not kept, when last looked.
  let refusals = noteOf(id)?.refused.length ?? 0;
  let announced = false;
  /** @type {{ element: string, block: number, table: boolean, back?: boolean } |
   *   undefined} The part that was changed last, whether it was a cell or a row,
   *   and whether what was read was typed back. */
  let last;
  /** @type {WeakMap<PageShape, { entries: Entry[],
   *   again: import("../types.js").Checked | undefined, page: PageShape }>} */
  const told = new WeakMap();
  const again = rechecks({ send, key: () => key, id, changed: () => changed() });
  // A file whose screen was closed before it failed is said on the page.
  const unheard = onFailure(() => host.redraw());

  const now = () => new Date().toISOString();
  const entries = () => kept?.entries ?? [];
  // Nothing is offered until what is kept is known, so that none is saved over.
  const ready = () =>
    kept !== undefined &&
    !kept.fetching &&
    !["loading", "unread", "none", "stale", "deleted"].includes(kept.state.status);

  const chosenNow = () => JSON.stringify([host.chosen(), host.current()?.id]);

  /** What a key asked for and still waits for; another choice takes it back. */
  function asked() {
    if (wished && wished.on !== null && chosenNow() !== wished.on) wished = null;
    return wished;
  }

  /** Why nothing can be changed. */
  function refused() {
    if (kept?.state.status === "unread")
      return "What you changed before could not be loaded, so nothing can be changed here yet.";
    return kept
      ? "Nothing can be changed here."
      : "Nothing can be changed while the document is read.";
  }

  /** Take down why something was not done. */
  function unsay() {
    clearTimeout(whyFor);
    why = "";
  }

  /** Say why something was not done: to a screen reader, and for a while where
   * the waiting is seen. @param {string} words */
  function explain(words) {
    host.say(words);
    unsay();
    why = words;
    whyFor = setTimeout(() => {
      why = "";
      host.redraw();
    }, SEEN_FOR);
    host.redraw();
  }

  /** Do it: an act that opens a field says where there is none to open.
   * @param {() => void} run @param {boolean} field */
  function act(run, field) {
    run();
    if (field && !editing) explain("There is nothing here to change.");
  }

  /** The move to the first place there is to act on, while nothing is shown yet:
   * a key acts on what is shown, and a move to elsewhere does not hold it up. */
  const arriving = () => (host.chosen() || host.current() ? null : host.going());

  /**
   * Do it now, or once what is kept is here and there is a place; where it
   * cannot be done, that is said.
   *
   * @param {() => void} run @param {boolean} [field] Whether it opens a field.
   */
  function once(run, field = false) {
    unsay();
    // The fetching that is under way, whoever began it.
    const loading =
      kept?.fetching ?? (kept?.state.status === "loading" ? kept.load() : null);
    const going = arriving();
    if (!loading && !ready()) return explain(refused());
    if (!loading && !going) return act(run, field);
    const on = going ? null : chosenNow();
    wished = { run, field, on, result: kept?.stamp()?.result };
    host.redraw();
    void hear(wished, loading, going);
  }

  /** Let go of what was asked for, with a word.
   * @param {Wish} wish @param {string} words */
  function drop(wish, words) {
    if (wished !== wish) return;
    wished = null;
    explain(words);
  }

  /**
   * Every wish comes through here, whatever began the fetching it waits for:
   * the first one, another reading, or another try after one that failed.
   *
   * @param {Wish} wish @param {Promise<boolean> | null} loading
   * @param {Promise<boolean> | null} going
   */
  async function hear(wish, loading, going) {
    const loaded = (/** @type {unknown} */ another) => {
      if (another === true)
        return drop(wish, "Nothing was done, as the document was read again.");
      if (!ready()) drop(wish, refused());
    };
    const arrived = (/** @type {boolean} */ there) => {
      // Not where it was going, or off to another place since.
      if (!there || host.going())
        return drop(wish, "Nothing was done, as that place was not reached.");
      wish.on = chosenNow();
    };
    await Promise.all([loading?.then(loaded, loaded), going?.then(arrived)]);
    // Taken back, or another place chosen, which is told as it is chosen.
    if (asked() !== wish) return;
    wished = null;
    host.redraw();
    if (wish.result && kept?.stamp()?.result !== wish.result)
      return explain("Nothing was done, as the document was read again.");
    if (!ready()) return explain(refused());
    act(wish.run, wish.field);
  }

  /** The place that is chosen, with its element. */
  function place() {
    const spot = host.chosen();
    const element = spot ? host.elementAt(spot) : undefined;
    return spot && element ? { ...spot, element } : null;
  }

  const offered = () =>
    offers({
      chosen: place(),
      finding: host.current(),
      entries: entries(),
      canUndo: Boolean(kept?.canUndo),
      canRedo: Boolean(kept?.canRedo),
    });

  /** Whether all that was changed is on the disk. */
  const saved = () => {
    const status = kept?.state.status;
    return (status === "saved" || status === "idle") && !kept?.state.unsaved;
  };

  /** What the check of tables says of what is kept, once that is saved. */
  const checkedNow = () => {
    // Asked for each part that is drawn: of a document with no change, no work.
    if (!entries().length) return undefined;
    const stamp = saved() ? kept?.stamp() : undefined;
    return (stamp && again.of(stamp, entries())) ?? again.still(entries());
  };

  /** What became of the change just made, once it is kept.
   * @returns {keyof typeof DONE} */
  function outcome() {
    if (last?.back) return "back";
    const stamp = kept?.stamp();
    if (!last?.table || !stamp) return "kept";
    const found = checkedNow();
    if (!found) return again.awaited(stamp) ? "checking" : "kept";
    const here = (/** @type {{ element: string, block: number } | undefined} */ at) =>
      at?.element === last?.element && at?.block === last?.block;
    if (!found.tables.some(here)) return "kept";
    const of = found.findings.filter((one) => here(one.table));
    if (of.some((one) => one.finding && one.finding.kind !== "could_not_be_judged"))
      return "fails";
    if (of.some((one) => one.finding && one.outcome !== "kept")) return "unjudged";
    return of.some((one) => one.outcome === "holds") ? "holds" : "checked";
  }

  /** How far the change just made has got. @returns {keyof typeof DONE} */
  const progress = () =>
    saved()
      ? outcome()
      : kept?.state.status === "saving"
        ? "saving"
        : host.ended()
          ? "ended"
          : "unsaved";

  /**
   * What is typed has one owner at every moment: the open field, the changes, or
   * the note of what could not be kept. Called before the changes are replaced or
   * let go of: what is not on the disk, in them or in an open field, goes to the
   * note. Whether a field was open.
   */
  function takeOver() {
    const gone = pending();
    if (gone.length) note({ gone });
    const open = editing !== null;
    editing = null;
    done = false;
    return open;
  }

  /** After a change of what is kept, or of its saving. */
  function changed() {
    // With what is kept of a reading, whenever that is fetched, what earlier
    // readings have that it does not.
    const loading = kept?.state.status === "loading";
    if (fetching && !loading) void before.load();
    fetching = loading;
    // Whatever is fetched takes the place of the changes, and there is no other
    // place for what is in a field.
    const closed = loading && takeOver();
    // A change that was not kept is not said to be.
    const refused = noteOf(id)?.refused.length ?? 0;
    const more = refused > refusals;
    refusals = refused;
    if (more) done = false;
    const rowless = more && leaveRow();
    // Where the app did not answer, it is looked for, and what failed tried again.
    if (kept?.state.silent) host.lost();
    // Of what is saved, the tables that were changed are checked again.
    const stamp = saved() ? kept?.stamp() : undefined;
    if (stamp) again.follow(stamp, entries());
    // Said when it is true, and once.
    if (done && saved() && !announced && outcome() !== "checking") {
      announced = true;
      host.say(DONE[outcome()]);
    }
    host.redraw();
    if (closed || rowless) host.focus("place");
  }

  /** Close the field where the added row that it is in was not kept, and note
   * what was typed in it, which has nowhere to go. Whether there was one. */
  function leaveRow() {
    const added = editing?.cell?.added;
    const here = (/** @type {Entry} */ one) =>
      "row_added" in one && one.row_added.id === added;
    if (!editing || added === undefined || entries().some(here)) return false;
    const { values, was, cell } = editing;
    const row = noteOf(id)?.refused.findLast(({ entry }) => here(entry))?.entry;
    editing = null;
    if (row && "row_added" in row && values.join("\n") !== was) {
      const texts = row.now.map((text, at) =>
        at === (cell?.column ?? 0) - 1 ? values[0].trim() : text,
      );
      const why = "You were typing in it when the row was not kept.";
      refuse(id, [{ entry: { ...row, now: texts }, why }]);
      refusals += 1;
    }
    return true;
  }

  /** @param {Entry[]} next @param {{ where: string, answer?: string }} [at] Said
   *   of what is new in it, should the app not keep it. */
  function make(next, at) {
    if (!kept || JSON.stringify(next) === JSON.stringify(kept.entries)) return false;
    if (at) {
      const had = new Set(kept.entries);
      for (const entry of next) if (!had.has(entry)) madeAt.set(entry, at);
    }
    void kept.change(next);
    return true;
  }

  /** Begin to type. @param {Pick<Typing, "block" | "cell" | "caption" | "row">} what
   * @param {string[]} values @param {string} [read] */
  function type(what, values, read = "") {
    // A field opened by hand: what a key still waits for is not wanted.
    wished = null;
    // One place is typed at a time, and another begun on keeps the first.
    commit(true);
    const spot = host.chosen();
    const found = place();
    if (!spot || !found) return;
    done = false;
    const { cell, row, caption } = what;
    const part = row
      ? `a new row ${standsAt(tableOf(found.element, what.block), row.before)}`
      : cell
        ? cell.added === undefined
          ? `row ${cell.row}, column ${cell.column}`
          : `a row you added ${standsAt(tableOf(found.element, what.block), cell.row)}, column ${cell.column}`
        : caption
          ? "a caption"
          : nameOf(found.element).toLowerCase();
    editing = {
      ...what,
      where: `Page ${spot.page}, ${part}`,
      element: found.element.id,
      page: spot.page,
      at: spot.at,
      was: values.join("\n"),
      read,
      values,
      long: values.map((value) => value.includes("\n")),
      typed: (at, value) => {
        values[at] = value;
      },
      commit: () => commit(false),
      leave,
    };
    // A mark or a page that is still on its way does not move what is typed.
    host.stay();
    host.showText();
    host.redraw();
    host.focus("field");
  }

  function change() {
    const offer = ready() ? offered().change : null;
    const spot = host.chosen();
    if (!offer || !spot) return;
    const { place: at, added, column } = offer;
    /** @type {Pick<Typing, "block" | "cell" | "caption" | "row">} */
    const what = { block: at.block };
    if (added !== undefined && spot.cell)
      what.cell = { row: spot.cell.row, column: column ?? 1, added };
    else if (at.row !== undefined && at.column !== undefined)
      what.cell = { row: at.row, column: at.column };
    else if (spot.caption !== undefined) what.caption = true;
    type(what, [offer.now], offer.read);
  }

  /** @param {"row" | "below"} [side] Which of the rows offered. */
  function addBefore(side = "row") {
    const offer = ready() ? offered()[side] : null;
    if (!offer) return;
    const { block, before, missing, columns, ahead, behind } = offer;
    const row = { before, missing, ahead, behind };
    type({ block, row }, Array(columns).fill(""));
  }

  /**
   * Keep what was typed.
   *
   * @param {boolean} quiet Whether the person went on to something else, so that
   *   nothing is said and the focus stays with them.
   */
  function commit(quiet) {
    const made = editing;
    if (!made) return;
    editing = null;
    const { element, block, cell, row, values, was } = made;
    let made_ = false;
    // Whether what was typed is what was read, so that nothing of it is kept.
    let back = false;
    if (row) {
      const texts = values.map((value) => value.trim());
      if (texts.some(Boolean)) {
        const added = addRow(
          entries(),
          { element, block, before: row.before },
          texts,
          now(),
          row,
        );
        made_ = make(added.entries, { where: made.where });
        // Chosen once it is there, by a column that it has a cell in.
        const spot = host.chosen();
        const at = { block, row: row.before, column: 1, added: added.id };
        if (spot && !quiet) host.choose({ page: spot.page, at: spot.at, cell: at });
      }
    } else if (values.join("\n") !== was) {
      const value = cell ? values[0].trim() : values[0];
      made_ = make(rewritten(made, value), { where: made.where });
      const place = cell
        ? { element, block, row: cell.row, column: cell.column }
        : { element, block };
      back = made_ && cell?.added === undefined && !correctionAt(entries(), place);
    }
    last = { element, block, table: Boolean(row || cell), back };
    done = made_ && !quiet;
    announced = false;
    host.redraw();
    if (quiet) return;
    host.focus(done ? "next" : "place");
  }

  /** The entries with `value` where `made` was typed.
   * @param {NonNullable<typeof editing>} made @param {string} value */
  function rewritten({ element, block, cell, read }, value) {
    if (!cell) return put(entries(), { element, block }, read, value, now());
    const { row, column, added } = cell;
    if (added === undefined)
      return put(entries(), { element, block, row, column }, read, value, now());
    const entry = entries().find(
      (one) => "row_added" in one && one.row_added.id === added,
    );
    if (!entry || !("row_added" in entry)) return entries();
    const texts = entry.now.map((text, at) => (at === column - 1 ? value : text));
    return changeRow(entries(), added, texts, now());
  }

  /** What was asked for and not yet done is taken back. */
  function unwish() {
    if (!wished) return;
    wished = null;
    host.redraw();
  }

  function leave() {
    unwish();
    if (!editing) return;
    editing = null;
    host.redraw();
    host.focus("place");
  }

  function right() {
    const finding = host.current();
    // While something is typed, it is that which is answered: Enter or Escape.
    if (editing || !ready()) return;
    const answered = offered().right;
    if (!finding || !answered) return explain("There is nothing to answer here.");
    done = false;
    /** @type {import("./model.js").TableAt} */
    const tableAt = (element, block) => {
      const of = host.find(element)?.element.blocks[block - 1];
      return of?.kind === "table" ? of.table : undefined;
    };
    host.announceNext(
      touches(finding, entries(), tableAt) ? REST_AS_READ : "Left as it was read.",
    );
    make(lookAt(entries(), finding.id, now()), {
      where: whereOf(finding),
      answer: answered,
    });
    host.redraw();
    host.step(1);
  }

  /** The place of a mark, in words. @param {Finding} finding */
  function whereOf({ page, rows, columns, whole_document }) {
    if (whole_document) return "The whole document";
    const named = (/** @type {string} */ one, /** @type {number[]} */ of) =>
      `, ${one}${of.length > 1 ? "s" : ""} ${of.join(" and ")}`;
    return `Page ${page}${rows?.length ? named("row", rows) : ""}${
      columns?.length ? named("column", columns) : ""
    }`;
  }

  /** @param {"undo" | "redo"} which */
  function back(which) {
    if (editing || !ready() || !kept) return;
    if (!(which === "undo" ? kept.canUndo : kept.canRedo))
      return explain(
        which === "undo" ? "Nothing to take back." : "Nothing to make again.",
      );
    done = false;
    void (which === "undo" ? kept.undo() : kept.redo());
    host.redraw();
    // What held the focus may be gone with what was taken back.
    host.focus("place");
    host.say(which === "undo" ? "Taken back." : "Made again.");
  }

  function takeOut() {
    const spot = host.chosen();
    const added = spot?.cell?.added;
    if (!ready() || !spot || added === undefined) return;
    done = false;
    make(removeRow(entries(), added));
    last = undefined;
    host.redraw();
    host.focus("place");
  }

  function putBack() {
    const entry = offered().putBack;
    if (!ready() || !entry) return;
    done = false;
    make(put(entries(), entry.place, entry.read, entry.read, now()));
    host.redraw();
    host.focus("place");
  }

  /** What the panels are given. */
  const forDesk = () =>
    ready()
      ? {
          offers: offered(),
          editing: editing !== null,
          // A text is typed in a field of several lines, a cell in one line.
          lines: Boolean(
            editing &&
              (editing.long?.some(Boolean) ||
                !(editing.cell || editing.row || editing.caption)),
          ),
          done: done ? progress() : /** @type {const} */ (false),
          change,
          addRow: () => addBefore(),
          addBelow: () => addBefore("below"),
          right,
          undo: () => back("undo"),
          redo: () => back("redo"),
          takeOut,
          putBack,
          save: () => commit(false),
          leave,
          next: () => {
            done = false;
            host.step(1);
          },
        }
      : undefined;

  /** The word that changes are saved, as a person looks for it, and over it for a
   * while why what was asked for was not done, which is said already. */
  function saving() {
    const status = kept?.state.status;
    const wish = asked();
    const waiting = wish?.field ? "Opening the field…" : wish ? "Waiting…" : "";
    const words =
      waiting || (status === "saving" ? "Saving…" : status === "saved" ? "Saved" : "");
    return html`<div class="saving-place">
      <p class="saving quiet" role="status">${words}</p>
      ${why && !waiting ? html`<p class="why" aria-hidden="true">${why}</p>` : nothing}
    </div>`;
  }

  /** Where a change that another window's stands over was, and what it was.
   * @param {import("./model.js").Clash} clash */
  function clashSaid({ entry, removed }) {
    if ("finding" in entry)
      return removed
        ? "A mark whose answer you took back."
        : "A mark you left as read.";
    const id = "place" in entry ? entry.place.element : entry.row_added.element;
    const found = host.find(id);
    const page = found ? `Page ${found.page}` : "A page not loaded";
    if ("row_added" in entry) {
      const { block, before } = entry.row_added;
      const where = `${page}, a row ${standsAt(tableOf(found?.element, block), before)}`;
      const texts = entry.now.filter(Boolean).join(", ");
      return removed
        ? `${where}: you had taken it out.`
        : html`${where}: yours was <q dir="auto">${marked(texts)}</q>`;
    }
    const { row, column } = entry.place;
    const what =
      row === undefined
        ? found
          ? nameOf(found.element).toLowerCase()
          : "a text"
        : `row ${row}, column ${column}`;
    return removed
      ? `${page}, ${what}: you had put back what was read.`
      : html`${page}, ${what}: yours was <q dir="auto">${marked(entry.now)}</q>`;
  }

  /** Note what became of changes; a note that is still open keeps what it says.
   * @param {Partial<import("./held.js").Note>} more */
  function note(more) {
    const before = noteOf(id) ?? {
      answered: false,
      threw: false,
      clashes: [],
      gone: [],
      refused: [],
    };
    setNote(id, {
      ...before,
      answered: before.answered || Boolean(more.answered),
      threw: before.threw || Boolean(more.threw),
      clashes: [...before.clashes, ...(more.clashes ?? [])],
      gone: [...before.gone, ...(more.gone ?? [])],
    });
  }

  /** Note what a clash came to. @param {"both" | "theirs"} how
   * @param {import("./model.js").Clash[]} clashes */
  const answer = (how, clashes) =>
    note({ answered: true, threw: how === "theirs", clashes });

  /**
   * A change that is not saved, for a note: in words, and the text of it.
   *
   * @param {Entry} entry @param {boolean} removed @returns {Lost}
   */
  function lost(entry, removed) {
    const text =
      removed || "finding" in entry
        ? ""
        : "row_added" in entry
          ? entry.now.join("\t")
          : entry.now;
    return { words: clashSaid({ entry, removed }), text };
  }

  /** The rows that a person added after the last of a table, in order.
   * @param {Element} element @param {number | undefined} block */
  function addedLast(element, block) {
    const rows = tableOf(element, block)?.rows ?? 0;
    return entries().flatMap((entry) =>
      "row_added" in entry &&
      entry.row_added.element === element.id &&
      entry.row_added.block === block &&
      entry.row_added.before > rows
        ? [entry.row_added.id]
        : [],
    );
  }

  /** What is typed, changed or taken back here and is not saved. */
  function pending() {
    /** @type {Lost[]} */
    const said = [];
    if (kept?.state.unsaved) {
      // Not saved is what the file may lack, or may hold though it was taken back.
      const may = kept.maybe();
      const holds = may.map(
        (one) => new Set(one.map((entry) => JSON.stringify(entry))),
      );
      for (const entry of kept.entries) {
        const words = JSON.stringify(entry);
        if (!holds.every((one) => one.has(words))) said.push(lost(entry, false));
      }
      const here = new Set(kept.entries.map(about));
      const taken = new Map(may.flat().map((entry) => [about(entry), entry]));
      for (const [what, entry] of taken) {
        if (!here.has(what)) said.push(lost(entry, true));
      }
      // Sent, and not known to have arrived.
      if (!said.length)
        said.push({ words: "What you last did may not be saved.", text: "" });
    }
    if (editing && editing.values.join("\n") !== editing.was) {
      const { where, values, row } = editing;
      const texts = values.filter(Boolean);
      said.push({
        words: texts.length
          ? html`${where}: you were typing <q dir="auto">${marked(texts.join(", "))}</q>`
          : `${where}: you had emptied it.`,
        text: texts.join(row ? "\t" : "\n"),
      });
    }
    return said;
  }

  /** What the app would not keep: where, what the person had put, and why.
   * @param {import("./held.js").NotKept} one */
  function refusedSaid({ entry, text, why }) {
    const at = madeAt.get(entry);
    if ("finding" in entry) {
      const answered = at?.answer ?? "Right as read";
      return `${at?.where ?? "A mark"}: your answer, “${answered}”, was not kept. ${why}`;
    }
    const element = "place" in entry ? entry.place.element : entry.row_added.element;
    const found = host.find(element);
    const where = at?.where ?? (found ? `Page ${found.page}` : "A page not loaded");
    const put = text.length > SHOWN ? `${text.slice(0, SHOWN)}…` : text;
    return put
      ? html`${where}: you had put <q dir="auto">${marked(put)}</q>. ${why}`
      : `${where}: you had emptied it. ${why}`;
  }

  /** @param {{ text: string }} one */
  async function copy(one) {
    try {
      await navigator.clipboard.writeText(one.text);
    } catch {
      return; // A browser that will not copy: the text is there to be selected.
    }
    copied = one;
    host.redraw();
  }

  /** See that what is loaded is of the reading that is shown. */
  async function look() {
    // Of another reading: the list of earlier ones is asked for with its loading.
    if (await kept?.check()) return host.redraw();
    // Asked for while it was read by another window, it had no answer.
    before.lookAgain();
  }

  /** The document is read anew: what was changed is of the reading that goes,
   * and nothing is carried over to the new one. What is not saved is noted. */
  function reset() {
    again.forget();
    takeOver();
    if (wished) drop(wished, "Nothing can be changed while the document is read.");
    kept?.drop();
    kept = undefined;
    take(id)?.drop();
    before.clear();
  }

  /** What became of changes that are not kept as they were made, in words that
   * stay true, until it is closed. */
  function noted() {
    const found = noteOf(id);
    if (!found) return nothing;
    const { answered, threw, clashes, gone, refused } = found;
    const words = !answered
      ? ""
      : threw
        ? "What the other window saved was kept, and what you had changed here was not."
        : clashes.length
          ? "Where both changed the same place, what the other window saved stands."
          : saved()
            ? "Your change was kept, with what the other window saved."
            : "Your change is not saved yet, with what the other window saved.";
    return html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
      ${
        words
          ? html`<p dir="auto">${words}
              ${clashes.map((clash) => html`<span class="clash">${clashSaid(clash)}</span>`)}</p>`
          : nothing
      }
      ${
        gone.length
          ? html`<p dir="auto">The document was read again, so what you had changed and
              had not saved does not go with it.
              ${gone.map(
                (one) => html`<span class="clash">${one.words}
                  ${
                    one.text
                      ? button(copied === one ? "Copied" : "Copy", () => void copy(one))
                      : nothing
                  }</span>`,
              )}</p>`
          : nothing
      }
      ${
        refused.length
          ? html`<p dir="auto">Not all of what you did was kept.
              ${refused.map(
                (one) => html`<span class="clash">${refusedSaid(one)}
                  ${
                    one.text
                      ? button(copied === one ? "Copied" : "Copy", () => void copy(one))
                      : nothing
                  }</span>`,
              )}
              ${saved() && entries().length ? "Your other changes are saved." : nothing}</p>`
          : nothing
      }
      ${button("Close", () => {
        setNote(id, undefined);
        host.redraw();
      })}</div>`;
  }

  const button = (/** @type {string} */ words, /** @type {() => void} */ run) =>
    html`<button class="button" type="button" @click=${run}>${words}</button>`;

  /** What went wrong with saving, what an earlier reading has, and what can be
   * done. */
  function trouble() {
    return [
      wrong(),
      noted(),
      before.view(),
      wentNotes(() => host.redraw()),
      failureNotes(() => host.redraw(), id),
    ];
  }

  /** What is wrong now. */
  function wrong() {
    const state = kept?.state;
    if (!state) {
      // Opened while the document is read, with what was not saved before.
      if (!notSaved().some((one) => one.id === id)) return nothing;
      const held = host.ended()
        ? "What you changed before is not saved, and cannot be."
        : "What you changed before is not saved yet. It is held while the document is read.";
      return html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
        <p>${held}</p></div>`;
    }
    const said = (/** @type {unknown} */ words, /** @type {unknown} */ ways) =>
      html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
        <p dir="auto">${words}</p>${ways}</div>`;
    const message = marked(state.message ?? "");
    const again = button("Try again", () => void kept?.retry());
    // That it cannot be saved is said of the page, and no way is offered.
    if (state.status === "failed" || state.status === "unread")
      return host.ended() ? nothing : said(message, again);
    if (state.status === "conflict")
      return said(message, [
        button("Keep both", () => {
          // Nothing of what was done before is said to be kept.
          done = false;
          void kept?.keepBoth((clashes) => answer("both", clashes)).then(host.redraw);
          host.redraw();
        }),
        button("Use what the other window saved", () => {
          done = false;
          void kept?.useTheirs(() => answer("theirs", [])).then(host.redraw);
          host.redraw();
        }),
      ]);
    const lines = () =>
      pending().map((one) => html`<span class="clash">${one.words}</span>`);
    if (state.status === "stale")
      return said(
        html`${message} ${lines()}`,
        // What is not saved is noted, as where the app says it was read anew, and
        // the page stays, so that the note does.
        button("Load again", () => {
          reset();
          host.reopen();
        }),
      );
    // Not where it was this window that deleted it.
    if (state.status === "deleted" && !isOrdered(id))
      return said(
        html`<bdi>${marked(host.name())}</bdi> was deleted in another window, so
          your change was not saved. ${lines()}`,
        nothing,
      );
    return nothing;
  }

  return {
    /** Another language is named: the marks are others, and what was found again
     * on the corrected figures is asked for anew. */
    named() {
      if (!kept) return;
      again.forget();
      changed();
    },
    /** Fetch what is kept, once the document is read; or take up what was not
     * saved when the document was left. */
    load() {
      const unsaved = take(id);
      if (!unsaved) {
        fetching = true;
        kept = session({ send, key, id, changed });
        void kept.load();
        return;
      }
      fetching = false;
      void before.load();
      kept = unsaved;
      kept.use(key, changed);
      void kept.check().then(() => kept?.retry());
      host.redraw();
    },
    /** Whether what is kept has been asked for, since the last reading. */
    loaded: () => kept !== undefined,
    /** Whether what a person changed before is on the screen, where there is any. */
    shown: () =>
      kept !== undefined && !["loading", "unread"].includes(kept.state.status),
    check: () => void look(),
    /** Bring the screen up to what the app keeps, which another window may have
     * changed: why that cannot be done; empty where it is done.
     * @returns {Promise<string>} */
    async current() {
      commit(true);
      const found = (await kept?.renew()) ?? "same";
      host.redraw();
      return found === "same" || found === "renewed" ? "" : NOT_CURRENT[found];
    },
    /** Which reading and revision stand on the screen, where that is known. */
    stamp: () => kept?.stamp(),
    reset,
    /** Keep what is typed and wait for what is on its way, and count what a new
     * reading would start without: what the app keeps and what only stands here.
     * @returns {Promise<import("../reading/acts.js").Changes>} */
    async settled() {
      commit(true);
      done = false;
      await kept?.retry();
      await kept?.settled();
      // A mark that a later change took is not one that was left as read. Asked
      // first, so that what is counted below is what stands as it is counted.
      const answered = entries().some((one) => "finding" in one);
      const gone = new Set(answered ? await again.gone() : []);
      const onDisk = kept ? await kept.onDisk() : [];
      const all = new Map(
        [...(onDisk ?? []), ...entries()].map((one) => [about(one), one]),
      );
      const answers = [...all.values()].flatMap((one) =>
        "finding" in one ? [one.finding] : [],
      );
      const left = answers.filter((one) => !gone.has(one)).length;
      return {
        unsaved: pending().length > 0,
        unknown: onDisk === null || kept?.state.status === "unread",
        changes: all.size - answers.length,
        left,
      };
    },
    unwish,
    /** The document is deleted: nothing of it is held any more. */
    forget() {
      unsay();
      wished = null;
      editing = null;
      done = false;
      kept?.drop();
      kept = undefined;
      forget(id);
      before.clear();
    },
    /** Leave the document: what is typed is kept, and what is not saved is held. */
    close() {
      unheard();
      unsay();
      wished = null;
      commit(true);
      if (kept) hold(id, host.name(), key, kept);
    },
    /** Try again what did not work, as the app answers again. */
    retry() {
      void kept?.retry();
      before.retry();
    },
    entries,
    /** The rows added after the last of the table that a cell is of.
     * @param {Element} element @param {{ block?: number } | undefined} cell */
    addedAfterLast: (element, cell) => (cell ? addedLast(element, cell.block) : []),
    /** A page as it was read, with where a person has left each finding.
     * @param {PageShape | undefined} read */
    page(read) {
      if (!read) return undefined;
      const all = entries();
      const checked = checkedNow();
      let found = told.get(read);
      if (!found || found.entries !== all || found.again !== checked) {
        /** @type {import("./model.js").TableAt} */
        const tableAt = (element, block) => {
          const of = read.elements.find((one) => one.id === element)?.blocks[block - 1];
          return of?.kind === "table" ? of.table : undefined;
        };
        const findings = dealt(read.findings, all, tableAt, checked, read.number);
        const page = findings === read.findings ? read : { ...read, findings };
        found = { entries: all, again: checked, page };
        told.set(read, found);
      }
      return found.page;
    },
    /** The counts of the places there are to step through, those found since
     * with them. @param {DocumentShape["findings"]} read */
    places: (read) => placeCounts(read, checkedNow()),
    /** The document with what still needs a look, what was answered, and what no
     * check has run on.
     * @param {DocumentShape} read @param {Finding[]} findings */
    document(read, findings) {
      const checked = checkedNow();
      // Only what is still open says in the headline that much is unsure.
      const answered = new Set(
        entries().map((entry) => ("finding" in entry ? entry.finding : "")),
      );
      const unsure = read.unsure?.filter((mark) => !answered.has(mark.id));
      const document =
        unsure?.length === read.unsure?.length ? read : { ...read, unsure };
      const open = openCounts(document.findings, findings, checked);
      const since = changedAny(entries());
      const counted = JSON.stringify(open.counts) !== JSON.stringify(document.findings);
      if (!open.changed && !open.left && !since && !counted) return document;
      const { counts, changed, left, lost } = open;
      const checks = since
        ? sinceChanged(
            document.checks,
            allChecked(entries(), checked),
            someChecked(entries(), checked),
          )
        : document.checks;
      const dealtWith = { changed, left, lost, ...(since ? { edited: true } : {}) };
      return { ...document, findings: counts, checks, dealt: dealtWith };
    },
    /** @param {Element} element */
    changes: (element) => changesOf(entries(), element.id, checkedNow()),
    /** @param {Element} element */
    editing: (element) => (editing?.element === element.id ? editing : undefined),
    /** Whether something is being typed. */
    typing: () => editing !== null,
    /** Whether something is being typed, or is not on the disk yet. */
    holding: () => editing !== null || !saved(),
    /** Whether something is being typed at this part. @param {number} page
     * @param {number} at */
    typingAt: (page, at) => editing?.page === page && editing.at === at,
    /** Keep what is typed, as the person goes elsewhere. */
    settle() {
      commit(true);
      done = false;
    },
    /** Keep what is typed, and stay. */
    save: () => commit(false),
    /** Leave the place as it was. */
    leave,
    /** There is no field to type in here, so nothing is being typed. */
    abandon() {
      if (!editing) return;
      editing = null;
      host.redraw();
      explain("This place cannot be changed here.");
    },
    change: () => once(change, true),
    addRow: () => once(() => addBefore(), true),
    /** What "E" does: back to what is being typed, else the missing row where one
     * is, else a change. */
    edit() {
      if (editing) host.focus("field");
      else once(() => (offered().row?.missing ? addBefore() : change()), true);
    },
    /** Whether an act that was asked for waits for what is kept. */
    waiting: () => asked() !== null,
    // It answers a mark that has been shown, never one that the window is still
    // on its way to.
    right: () => {
      if (arriving())
        return explain("That mark is not shown yet, so nothing was answered.");
      once(right);
    },
    undo: () => once(() => back("undo")),
    redo: () => once(() => back("redo")),
    forDesk,
    saving,
    trouble,
    unsaved: () => Boolean(editing) || Boolean(kept?.state.unsaved),
    /** Whether closing the page would lose something: what is not saved, or the
     * only note of what was not kept. */
    atRisk: () =>
      Boolean(editing) || Boolean(kept?.state.unsaved) || onlyThere(noteOf(id)),
  };
}
