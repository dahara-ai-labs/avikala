// Correcting, as the document view does it (14.8): what is being typed, what a
// change does, and what the screen says of saving. The view keeps what is chosen
// and draws; the changes and their saving are the session's.

import { sign } from "../signs.js";
import { marked } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { changesOf, dealt, openCounts } from "./dealt.js";
import { addRow, changeRow, lookAt, put, removeRow } from "./model.js";
import { offers } from "./offers.js";
import { session } from "./session.js";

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
 * @property {{ block: number, row: number, column: number, added?: string }} [cell]
 */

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
 */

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
  /** @type {(Typing & { element: string, page: number, at: number, was: string,
   *   read: string }) | null} What is typed, what stood there when it began, and
   *   what was read there. */
  let editing = null;
  let done = false;
  /** @type {Entry[]} Mine, where another window's change stands in its place. */
  let clashed = [];
  /** @type {WeakMap<PageShape, { entries: Entry[], page: PageShape }>} */
  const told = new WeakMap();

  const now = () => new Date().toISOString();
  const entries = () => kept?.entries ?? [];
  // Nothing is offered until what is kept is known, so that none is saved over.
  const ready = () =>
    kept !== undefined && !["loading", "unread", "stale"].includes(kept.state.status);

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
    });

  /** @param {Entry[]} next */
  function make(next) {
    if (!kept || JSON.stringify(next) === JSON.stringify(kept.entries)) return false;
    void kept.change(next);
    return true;
  }

  /** Begin to type. @param {Pick<Typing, "block" | "cell" | "caption" | "row">} what
   * @param {string[]} values @param {string} [read] */
  function type(what, values, read = "") {
    const spot = host.chosen();
    const found = place();
    if (!spot || !found) return;
    done = false;
    editing = {
      ...what,
      element: found.element.id,
      page: spot.page,
      at: spot.at,
      was: values.join("\n"),
      read,
      values,
      typed: (at, value) => {
        values[at] = value;
      },
      commit: () => commit(false),
      leave,
    };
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

  function addBefore() {
    const offer = ready() ? offered().row : null;
    if (!offer) return;
    const { block, before, missing, columns } = offer;
    type({ block, row: { before, missing } }, Array(columns).fill(""));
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
    let changed = false;
    if (row) {
      const texts = values.map((value) => value.trim());
      if (texts.some(Boolean)) {
        const added = addRow(
          entries(),
          { element, block, before: row.before },
          texts,
          now(),
        );
        const spot = host.chosen();
        const at = { block, row: row.before, column: 1, added: added.id };
        if (spot && !quiet) host.choose({ page: spot.page, at: spot.at, cell: at });
        changed = make(added.entries);
      }
    } else if (values.join("\n") !== was) {
      const value = cell ? values[0].trim() : values[0];
      changed = make(rewritten(made, value));
    }
    done = changed && !quiet;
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

  function leave() {
    if (!editing) return;
    editing = null;
    host.redraw();
    host.focus("place");
  }

  function right() {
    const finding = host.current();
    if (!ready() || !finding || !offered().right) return;
    done = false;
    host.announceNext("Kept as it was read.");
    make(lookAt(entries(), finding.id, now()));
    host.redraw();
    host.step(1);
  }

  /** @param {"undo" | "redo"} which */
  function back(which) {
    if (!ready() || !kept || !(which === "undo" ? kept.canUndo : kept.canRedo)) return;
    done = false;
    editing = null;
    void (which === "undo" ? kept.undo() : kept.redo());
    host.redraw();
    host.say(which === "undo" ? "Taken back." : "Made again.");
  }

  function takeOut() {
    const spot = host.chosen();
    const added = spot?.cell?.added;
    if (!ready() || !spot || added === undefined) return;
    done = false;
    host.choose({ page: spot.page, at: spot.at });
    make(removeRow(entries(), added));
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
          done,
          change,
          addRow: addBefore,
          right,
          undo: () => back("undo"),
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

  /** The word that changes are saved, as a person looks for it. */
  function saving() {
    const status = kept?.state.status;
    const words = status === "saving" ? "Saving…" : status === "saved" ? "Saved" : "";
    return html`<p class="saving quiet" role="status">${words}</p>`;
  }

  /** What went wrong with saving, and what can be done. */
  function trouble() {
    const state = kept?.state;
    if (!state) return nothing;
    const button = (/** @type {string} */ words, /** @type {() => void} */ run) =>
      html`<button class="button" type="button" @click=${run}>${words}</button>`;
    const said = (/** @type {unknown} */ words, /** @type {unknown} */ ways) =>
      html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
        <p dir="auto">${words}</p>${ways}</div>`;
    const message = marked(state.message ?? "");
    if (state.status === "failed")
      return said(
        message,
        button("Try again", () => void kept?.retry()),
      );
    if (state.status === "conflict")
      return said(message, [
        button("Keep both", async () => {
          clashed = (await kept?.keepBoth()) ?? [];
          host.redraw();
        }),
        button("Use what the other window saved", async () => {
          await kept?.useTheirs();
          host.redraw();
        }),
      ]);
    if (state.status === "stale")
      return said(
        message,
        button("Load again", () => location.reload()),
      );
    if (state.status === "unread") return said(message, nothing);
    if (!clashed.length) return nothing;
    return said(
      html`Where both changed the same place, the other window's stands. Yours was: ${clashed.map(
        (entry) =>
          "now" in entry
            ? html`<q>${marked([entry.now].flat().join(", "))}</q> `
            : nothing,
      )}`,
      button("Close", () => {
        clashed = [];
        host.redraw();
      }),
    );
  }

  return {
    /** Fetch what is kept, once the document is read. */
    load() {
      kept = session({ send, key, id, changed: () => host.redraw() });
      void kept.load();
    },
    entries,
    /** A page as it was read, with where a person has left each finding.
     * @param {PageShape | undefined} read */
    page(read) {
      if (!read) return undefined;
      const all = entries();
      let found = told.get(read);
      if (!found || found.entries !== all) {
        const findings = dealt(read.findings, all);
        const page = findings === read.findings ? read : { ...read, findings };
        found = { entries: all, page };
        told.set(read, found);
      }
      return found.page;
    },
    /** The document with what still needs a look, and what was answered.
     * @param {DocumentShape} document @param {Finding[]} findings */
    document(document, findings) {
      const open = openCounts(document.findings, findings);
      if (!open.changed && !open.left) return document;
      const { counts, changed, left } = open;
      return { ...document, findings: counts, dealt: { changed, left } };
    },
    /** @param {Element} element */
    changes: (element) => changesOf(entries(), element.id),
    /** @param {Element} element */
    editing: (element) => (editing?.element === element.id ? editing : undefined),
    /** Whether something is being typed at this part. @param {number} page
     * @param {number} at */
    typingAt: (page, at) => editing?.page === page && editing.at === at,
    /** Keep what is typed, as the person goes elsewhere. */
    settle() {
      commit(true);
      done = false;
    },
    change,
    addRow: () => addBefore(),
    /** What "E" does: the missing row where one is, else a change. */
    edit() {
      if (ready() && offered().row?.missing) addBefore();
      else change();
    },
    right,
    undo: () => back("undo"),
    redo: () => back("redo"),
    forDesk,
    saving,
    trouble,
    unsaved: () => Boolean(editing) || Boolean(kept?.state.unsaved),
  };
}
