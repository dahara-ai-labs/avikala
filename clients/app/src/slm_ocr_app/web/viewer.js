// A document: the page on the left and what was read on it on the right, "Side by
// side", or "One at a time", a mark at a time (DESIGN.md). Every page has its place
// from the start, and only those near the screen are filled with a picture and text
// (C321). Choosing on either side shows the other at once, and never opens anything.
// The view keeps what is chosen and which mark is at hand, for both views.

import { ask, documentPath, fetchPicture } from "./api.js";
import "./corrections/actions.js";
import { correcting } from "./corrections/controller.js";
import { addedRows } from "./corrections/model.js";
import { dockContent, padded, placeCrop } from "./dock.js";
import { figures } from "./figure/figure.js";
import { pictureWidth, shownWidth } from "./figure/words.js";
import { drawFormulas } from "./formula/formula.js";
import { keepLetters, keyList, lettersOn } from "./marks/keys.js";
import {
  announcement,
  beyond,
  KINDS,
  kindOf,
  linesOf,
  marksOf,
  needing,
  neighbour,
  places,
  position,
  targetOf,
} from "./marks/model.js";
import { arrangeOne, oneView } from "./marks/one.js";
import "./marks/masthead.js";
import { nearList } from "./marks/near.js";
import "./marks/overview.js";
import { where } from "./marks/where.js";
import { boxes, pins, placePins } from "./page/boxes.js";
import { pictureStore } from "./page/pictures.js";
import { drawRibbon } from "./page/ribbon.js";
import { place } from "./places.js";
import { icon, sign } from "./signs.js";
import { refusal } from "./state.js";
import { cellAt, entered, figureColumns, placeIn } from "./table/grid.js";
import { cellNode, rowNode } from "./table/table.js";
import { named } from "./text/controls.js";
import { cutText, LIMITS } from "./text/limits.js";
import { marked } from "./text/marked.js";
import { markScrollers } from "./text/scroll.js";
import { pageText } from "./text/text.js";
import { darkSystem, themeButton } from "./theme.js";
import { html, nothing, render } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./types.js").DocumentShape} DocumentShape */
/** @typedef {import("./types.js").PageShape} PageShape */
/** @typedef {import("./table/grid.js").Chosen} Cell A cell by its one name. */
/** @typedef {import("./types.js").Finding} Finding */
/** @typedef {import("./types.js").FindingKind} FindingKind */
/** @typedef {import("./marks/model.js").ShownKind} ShownKind */
/** @typedef {import("./marks/desk.js").View} View */
/** @typedef {import("./marks/desk.js").Desk} Desk */

/**
 * @typedef {object} Frame One page's places on the screen.
 * @property {number} number
 * @property {number} width
 * @property {number} height
 * @property {"point" | "pixel"} unit
 * @property {HTMLImageElement[]} pictured The pictures of figures in its text.
 * @property {HTMLElement} paper
 * @property {HTMLElement} text
 * @property {HTMLElement} thumb
 * @property {boolean} paperNear
 * @property {boolean} textNear
 * @property {boolean} paperFilled
 * @property {boolean} textFilled
 * @property {boolean} thumbFilled
 * @property {boolean} [undrawn] Its picture could not be drawn.
 * @property {boolean} [unfetched] Its picture waits for an app that answers.
 */

/**
 * @typedef {{ page: number, at: number, cell?: Cell, block?: number,
 *   caption?: number }} Spot A part, by its page and
 *   place, and a cell of one of its tables where one is chosen.
 */

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];
// The pipeline draws no page wider than this.
const WIDEST = 3500;
const STILL_OPENING = 500;
// How often an app that has stopped is looked for.
const LOOK_AGAIN = 2000;

const PROBLEMS = {
  gone: "The file is no longer where it was, so its pages cannot be shown. What was read is kept, on the right.",
  changed:
    "The file has changed since it was opened, so its pages are not shown: they could not be trusted to fit what was read.",
};

const PHONE = matchMedia("(max-width: 899px)");

/** @param {number} count */
const counted = (count) => `${count} ${count === 1 ? "page" : "pages"}`;

/**
 * @typedef {object} Asked What the address says of the view, beside the document.
 * @property {View} view
 * @property {string | null} at A mark, as its page and its number on the page.
 */

/**
 * Show a document. `leave` leaves it, and releases what it holds; `show` shows what
 * the address now says of it.
 *
 * @param {object} options
 * @param {HTMLElement} options.container
 * @param {string} options.id
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {() => void} options.noKey The key is refused.
 * @param {Asked} options.asked
 * @returns {{ leave: () => void, show: (asked: Asked) => void }}
 */
export function openViewer({ container, id, key, send, noKey, asked }) {
  const leaving = new AbortController();
  const listen = { signal: leaving.signal };
  /** @type {DocumentShape | undefined} */
  let shown;
  /** @type {Frame[]} */
  let frames = [];
  /** @type {Map<number, PageShape>} */
  const data = new Map();
  /** @type {Map<number, Promise<PageShape | undefined>>} */
  const loading = new Map();
  /** @type {Spot | null} */
  let chosen = null;
  /** @type {Spot | null} */
  let hovered = null;
  /** @type {keyof typeof PROBLEMS | null} */
  let problem = null;
  /** @type {"stopped" | "no_key" | null} Why the app no longer answers. */
  let lost = null;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let looking;
  // How often a call failed while the app answered.
  let misses = 0;
  /** @type {Set<number>} Pages whose text could not be had. */
  const unread = new Set();
  let reading = false;
  /** @type {"text" | "page"} */
  let side = "text";
  /** @type {View} */
  let view = asked.view;
  /** @type {Finding | null} The mark at hand. */
  let current = null;
  // The mark that a screen reader was told of, so that it is told once.
  let told = "";
  let letters = lettersOn();
  let unjudged = false;
  let listing = false;
  // Which entries of the long lists are drawn.
  const lists = nearList();
  // Where the parts of the list that are drawn start.
  let listed = { judged: 0, unjudged: 0 };
  /** @type {FindingKind | null} */
  let only = null;
  // Whether "One at a time" shows the whole page.
  let whole = false;
  let redrawAsked = false;
  /** @type {Set<HTMLImageElement>} The pictures of "One at a time". */
  let shownOne = new Set();
  // What they were last put in place for, so that where a person has scrolled them
  // to is kept while nothing that places them has changed.
  let arranged = "";
  /** @type {WeakMap<PageShape, ReturnType<typeof marksOf>>} */
  const marksKept = new WeakMap();
  let zoom = 1;
  let share = 50;
  // The number of the last choice asked for, so that an older one is let go.
  let turn = 0;
  /** @type {HTMLElement | undefined} The pane the person is scrolling. */
  let leader;
  /** @type {Frame | undefined} The page last jumped to: its text is held at the
   *   top while what is around it fills, until the person moves. */
  let jumped;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let again;
  let ribbonAsked = false;
  /** @type {IntersectionObserver[]} */
  let watches = [];
  /** @type {ResizeObserver | undefined} */
  let sizes;
  // The page on the screen, whose picture and whose neighbours' come first.
  let front = 1;
  /** @type {Set<number>} Pages asked to be drawn once more, until they are. */
  const retrying = new Set();
  const pictures = pictureStore({
    // The page itself is tried again, once: not its small picture, which may have
    // been waiting since before.
    load: (page, width, signal, small) =>
      fetchPicture(key, send, id, page, width, signal, !small && retrying.has(page)),
    rank: (page) => Math.abs(page - front),
  });

  /** @param {string} selector */
  const one = (selector) =>
    /** @type {HTMLElement} */ (container.querySelector(selector));

  // --- Correcting (14.8) ---

  // What is said before the next mark is told, once.
  let note = "";
  const fixes = correcting({
    send,
    key,
    id,
    host: {
      chosen: () => chosen,
      choose: (spot) => setChosen(spot),
      elementAt: (spot) => elementAt(spot),
      current: () => current,
      step: (by) => {
        told = "";
        step(by);
      },
      redraw: () => redrawAll(),
      say: (words) => {
        const said = container.querySelector(".announcer");
        if (said) said.textContent = words;
      },
      announceNext: (words) => {
        note = words;
        told = "";
      },
      focus: (to) => focusAt(to),
      showText: () => {
        if (view === "side" && PHONE.matches && side === "page") setSide("text");
      },
      name: () => shown?.name ?? id,
      find: (element) => {
        for (const [page, read] of data) {
          const found = read.elements.find((one) => one.id === element);
          if (found) return { page, element: found };
        }
        return undefined;
      },
      lost: () => trouble(),
      stay: () => {
        turn += 1;
      },
    },
  });

  /**
   * What is chosen, by the one name of its place (C317): a cell by where it starts
   * in what was read, whatever of the table is shown, spanned or added. Every
   * choice is set here, so that what is focused, typed in, sent and shown as
   * changed is that place.
   *
   * @param {Spot | null} next
   */
  function setChosen(next) {
    const cell = next?.cell;
    const element = next && cell ? elementAt(next) : undefined;
    const block = element?.blocks[(cell?.block ?? 0) - 1];
    if (!next || !cell || !element || block?.kind !== "table") {
      chosen = next;
      return;
    }
    const added = addedRows(fixes.entries(), element.id, cell.block);
    chosen = {
      ...next,
      cell: placeIn(
        block.table,
        cell,
        added.map((one) => one.row_added),
      ),
    };
  }

  /** A page with where a person has left each of its findings.
   * @param {number} number */
  const pageOf = (number) => fixes.page(data.get(number));

  /** After a change, or a word of its saving. */
  function redrawAll() {
    if (leaving.signal.aborted || !shown || !frames.length) return;
    // A row that was chosen may have been taken back.
    setChosen(chosen);
    const held = current;
    if (held)
      current = findingsOf(held.page)?.find((found) => found.id === held.id) ?? current;
    refresh();
    for (const frame of frames) {
      if (data.has(frame.number)) labelThumb(frame);
      if (frame.thumbFilled) drawThumb(frame);
    }
  }

  /** The focus, after something was done: to what is typed in, to the way on, or
   * back to the place. @param {"field" | "next" | "place"} to */
  function focusAt(to) {
    const root = view === "one" ? one(".stage") : one(".texts");
    if (to === "field") {
      const field = /** @type {HTMLInputElement | null} */ (
        root?.querySelector(".edit")
      );
      // Where no field is drawn, nothing is typed.
      if (!field) return fixes.abandon();
      field.focus();
      // Typing a figure anew is the common case; a long text keeps its caret.
      if (field.localName === "input") field.select();
      if (root) clearOfButtons(root, field);
      return;
    }
    const next = /** @type {HTMLElement | null} */ (
      (view === "one" ? root : one(".dock"))?.querySelector(".next")
    );
    if (to === "next" && next) {
      next.focus();
      // What was changed stays in sight beside the way on.
      const changed = view === "side" ? textNode() : null;
      changed?.scrollIntoView({ block: "nearest", inline: "nearest" });
      return;
    }
    const node =
      view === "one"
        ? /** @type {HTMLElement | null} */ (
            root?.querySelector('[aria-current="true"][data-column]') ??
              root?.querySelector("h2")
          )
        : textNode();
    node?.focus({ preventScroll: true });
  }

  /** Scroll what is typed in out from under the buttons that stay at the foot of
   * "One at a time". @param {HTMLElement} stage @param {Element} field */
  function clearOfButtons(stage, field) {
    const foot = stage.querySelector("footer");
    if (!foot) return;
    const [box, over] = [field.getBoundingClientRect(), foot.getBoundingClientRect()];
    if (box.bottom > over.top) stage.scrollTop += box.bottom - over.top + 8;
  }

  /** Choose within the part that is at hand, one at a time.
   * @param {Partial<Spot>} within
   * @param {"click" | "key"} [from] By key, the focus goes to what is chosen. */
  function chooseHere(within, from) {
    if (!chosen) return;
    fixes.settle();
    setChosen({ page: chosen.page, at: chosen.at, ...within });
    refresh();
    if (from === "key") focusAt("place");
  }

  // --- The marks ---

  /** @param {number} number */
  function marksOn(number) {
    const read = pageOf(number);
    if (!read) return undefined;
    let found = marksKept.get(read);
    if (!found) {
      found = marksOf(read, LIMITS);
      marksKept.set(read, found);
    }
    return found;
  }

  /** @param {number} number */
  const findingsOf = (number) => pageOf(number)?.findings;

  /** All findings that have arrived, in order. */
  function allFindings() {
    /** @type {Finding[]} */
    const all = [];
    for (let number = 1; number <= frames.length; number += 1) {
      for (const one of findingsOf(number) ?? []) all.push(one);
    }
    return all;
  }

  /** How many places are stepped through. */
  function total() {
    const counts = shown?.findings;
    if (!counts) return 0;
    const judged = counts.failed + counts.doubtful + counts.does_not_add_up;
    return judged + (unjudged ? counts.could_not_be_judged : 0);
  }

  /** @param {Finding} finding */
  const positionOf = (finding) =>
    position(findingsOf, finding.id, finding.page, unjudged);

  /** The meanings of a part's marks, the most pressing first; what could not be
   * judged only where nothing else is said. */
  function kindsAt(/** @type {number} */ number, /** @type {number} */ at) {
    const found = (marksOn(number)?.parts.get(at) ?? []).map((mark) =>
      kindOf(mark.finding),
    );
    const element = elementAt({ page: number, at });
    // What was typed for a part that was not read stands in its place.
    if (element?.status === "failed" && !fixes.changes(element)?.blocks.has(1))
      found.push("failed");
    const judged = found.filter((kind) => kind !== "could_not_be_judged");
    const kinds = judged.length ? judged : found;
    return KINDS.filter((kind) => kinds.includes(kind));
  }

  /** The meaning a part's box is drawn in: that of the mark at hand, if it is one
   * of the part's. */
  function kindAt(/** @type {number} */ number, /** @type {number} */ at) {
    const held = marksOn(number)?.parts.get(at);
    const now = held?.find((mark) => mark.finding.id === current?.id);
    return now ? kindOf(now.finding) : kindsAt(number, at)[0];
  }

  /** @param {number} number */
  function pageKinds(number) {
    const found = (marksOn(number)?.page ?? []).map((mark) => kindOf(mark.finding));
    return KINDS.filter((kind) => found.includes(kind));
  }

  /** The mark of a part that answers to a cell of it, or to the part as a whole. */
  function markFor(
    /** @type {number} */ number,
    /** @type {number} */ at,
    /** @type {Cell | undefined} */ cell,
  ) {
    const marks = marksOn(number)?.parts.get(at) ?? [];
    const block = elementAt({ page: number, at })?.blocks[(cell?.block ?? 0) - 1];
    if (!cell) {
      const judged = marks.find(
        (mark) => kindOf(mark.finding) !== "could_not_be_judged",
      );
      return (judged ?? marks[0])?.finding ?? null;
    }
    // The cell that is chosen may cover rows and columns, and the arrows stand
    // in one of them.
    const spans =
      block?.kind === "table" ? cellAt(block.table, cell.row, cell.column) : undefined;
    const rows = { from: cell.row, to: cell.row + (spans?.row_span ?? 1) };
    const columns = { from: cell.column, to: cell.column + (spans?.column_span ?? 1) };
    const within = (
      /** @type {number | undefined} */ one,
      /** @type {{ from: number, to: number }} */ range,
    ) => one !== undefined && one >= range.from && one < range.to;
    const inRows = marks.filter(
      ({ finding, target }) =>
        target.block === cell.block &&
        (within(target.row, rows) || finding.rows?.some((row) => within(row, rows))),
    );
    const here = cell.via?.row ?? cell.row;
    const inRow = [
      ...inRows.filter((mark) => mark.finding.rows?.includes(here)),
      ...inRows,
    ];
    const onCell = inRow.find(
      ({ finding, target }) =>
        target.level === "cell" &&
        finding.columns?.some((column) => within(column, columns)),
    );
    const whole = marks.find(
      ({ target }) =>
        target.level === "part" ||
        (target.level === "block" && target.block === cell.block),
    );
    return (onCell ?? inRow[0] ?? whole)?.finding ?? null;
  }

  /**
   * The cell of the grid that a mark is on, to be chosen and focused.
   *
   * @param {import("./marks/model.js").Target} target
   * @param {PageShape | undefined} read
   */
  const cellOf = (target, read) => {
    const { level, at, block, row, column } = target;
    if (block === undefined || row === undefined) return undefined;
    if (level !== "cell" && level !== "row") return undefined;
    if (column !== undefined) return { block, row, column };
    // A row is entered at the first cell that starts in it.
    const drawn = at === undefined ? undefined : read?.elements[at]?.blocks[block - 1];
    return {
      block,
      row,
      column: drawn?.kind === "table" ? entered(drawn.table, row) : 1,
    };
  };

  /** Where the mark at hand stands, if its page is here. */
  function currentTarget() {
    const read = current && data.get(current.page);
    return current && read ? targetOf(current, read, LIMITS) : null;
  }

  // --- What the parts about marks are given ---

  /** @returns {Desk} */
  function deskNow() {
    return {
      document: fixes.document(/** @type {DocumentShape} */ (shown), allFindings()),
      view,
      href,
      findings: allFindings(),
      complete: data.size === frames.length,
      current,
      marked: total() > 0,
      correcting: fixes.forDesk(),
      read: pageOf,
      go: (finding) => goTo(finding, "step"),
      step,
      goToPage,
      letters,
      setLetters: (on) => {
        letters = on;
        keepLetters(on);
        refresh();
      },
      unjudged,
      setUnjudged: (on) => {
        unjudged = on;
        refresh();
        if (view === "one" && !current && total()) step(1);
      },
      listing,
      list,
      only,
      narrow: (kind) => {
        only = kind;
        listed = { judged: 0, unjudged: listed.unjudged };
        refresh();
      },
      listed,
      show: (which, from) => {
        listed = { ...listed, [which]: from };
        refresh();
      },
      drawn: lists.drawn,
      look: () => draw(),
      showKeys: () => {
        const dialog = /** @type {HTMLDialogElement} */ (one("dialog.keys"));
        if (!dialog.open) dialog.showModal();
      },
    };
  }

  /** The address of a view, with the mark at hand as its page and number there.
   * @param {View} next */
  function href(next) {
    const said = new URLSearchParams({ doc: id });
    if (next === "one") said.set("view", "one");
    if (current) {
      const at = findingsOf(current.page)?.findIndex((one) => one.id === current?.id);
      if (at !== undefined && at >= 0) said.set("at", `${current.page}.${at + 1}`);
    }
    return `#${said}`;
  }

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let addressing;

  /** Whether the address has named a mark. */
  let addressed = false;

  /** Write the mark at hand into the address, so that loading the page again stays
   * with it. Not at every step: a browser allows only so many writes. */
  function keepAddress() {
    // Until a mark is reached, the address holds the one that it was opened at.
    if (!current && !addressed) return;
    addressed = true;
    clearTimeout(addressing);
    addressing = setTimeout(() => {
      // Going back brings an older address for the same mark, so what stands there
      // is what is compared.
      if (leaving.signal.aborted || href(view) === location.hash) return;
      history.replaceState(history.state, "", href(view));
    }, 300);
  }

  // --- Before there is a desk ---

  /** @param {unknown} content @param {string} [kind] */
  function cover(content, kind) {
    render(
      html`<div class="home">
        <header class="masthead">
          <a class="button plain" href="#">${icon("back")} Documents</a>
          <p class="engine"></p>
          <div class="rest">${themeButton(draw)}</div>
        </header>
        <main class=${`cover${kind ? " refused field" : ""}`} data-kind=${kind ?? nothing}>
          ${content}
        </main>
      </div>`,
      container,
    );
  }

  async function load() {
    const found = /** @type {Awaited<ReturnType<typeof ask<DocumentShape>>>} */ (
      await ask(key, send, documentPath(id))
    );
    if (leaving.signal.aborted) return;
    if (found.kind === "no_key") return noKey();
    // It may come back, with the same key.
    if (found.kind === "gone") again = setTimeout(load, LOOK_AGAIN);
    if (found.kind !== "ok") {
      cover(
        found.kind === "missing"
          ? html`<h1>Not here.</h1>
              <p class="lead">The app holds no such document. It may have been started again with another.</p>`
          : html`<h1>Stopped.</h1>
              <p class="lead">The app does not answer. Run slm-ocr app again, and open the address it prints.</p>`,
      );
      return;
    }
    shown = found.value;
    titled();
    draw();
    if (shown.state === "opening") again = setTimeout(load, STILL_OPENING);
    else if (shown.state !== "failed") begin();
  }

  function titled() {
    if (!shown) return;
    const words = view === "one" ? "one at a time" : "page beside text";
    document.title = `${cutText(named(shown.name), 200).text}, ${words}`;
  }

  // --- The frame of the desk ---

  function draw() {
    if (!shown) return;
    if (shown.state === "opening") {
      cover(html`<h1>Opening.</h1>
        <p class="lead" role="status">Opening <bdi>${marked(shown.name)}</bdi>. Its pages appear here as soon as they are counted.</p>`);
      return;
    }
    if (shown.state === "failed" && shown.error) {
      const { title, lead } = refusal(shown.name, shown.error);
      cover(
        html`<div class="said" role="alert">
            <h1 dir="auto">${marked(title)}</h1>
            <p class="lead" dir="auto">${marked(lead)}</p>
          </div>
          <div class="how"><a class="button" href="#">Back to the documents</a></div>`,
        "failed",
      );
      return;
    }
    render(desk(shown), container);
    drawOne();
    // The long lists draw what is near their sight: once drawn, they are looked at.
    if (lists.look(container)) {
      render(desk(shown), container);
      drawOne();
    }
    keepAddress();
  }

  /** Everything that says something of the marks, drawn anew. */
  function refresh() {
    draw();
    redraw();
    drawDock();
    ribbon();
  }

  /** The same, once, after pages have arrived. */
  function refreshSoon() {
    if (redrawAsked) return;
    redrawAsked = true;
    requestAnimationFrame(() => {
      redrawAsked = false;
      if (leaving.signal.aborted) return;
      draw();
      drawDock();
    });
  }

  /** @param {DocumentShape} opened */
  function desk(opened) {
    const about = [counted(opened.pages.length), opened.made_up ? "a sample" : ""];
    const given = deskNow();
    const tab = (/** @type {"text" | "page"} */ name, /** @type {string} */ words) =>
      html`<button type="button" aria-pressed=${String(view === "side" && side === name)}
        @click=${() => setSide(name)}>${words}</button>`;
    return html`<div class="app" data-view=${side} data-mode=${view}>
      <header class="masthead">
        <a class="button plain icon" href="#" aria-label="Documents" title="Documents">${icon("back")}</a>
        <div class="name">
          <h1 dir="auto">${marked(opened.name)}</h1>
          <span class="quiet">${about.filter(Boolean).join(", ")}</span>
        </div>
        <div class="place" data-place="remote">${place("remote", opened, given)}</div>
        <div class="place" data-place="views">${place("views", opened, given)}</div>
        ${lost ? html`<p class="lost" role="alert">${saidLost(opened)}</p>` : nothing}
        ${fixes.trouble()}
        <div class="rest">
          ${fixes.saving()}
          <div class="place" data-place="progress">${place("progress", opened, given)}</div>
          <div class="place" data-place="found">${place("found", opened, given)}</div>
          <div class="place" data-place="search">${place("search", opened, given)}</div>
          <div class="place" data-place="downloads">${place("downloads", opened, given)}</div>
          <div class="place" data-place="keys">${place("keys", opened, given)}</div>
          ${themeButton(refresh)}
        </div>
      </header>
      <nav class="switch tabs" aria-label="What to show">
        ${tab("text", "Text")} ${tab("page", "Page")}
        <a href=${given.href("one")} aria-current=${view === "one" ? "page" : nothing}>One at a time</a>
      </nav>
      <main class="desk">
        <nav class="strip" aria-label="Pages"></nav>
        <div class="pane pagepane">
          <div class="scroll pages" tabindex="0" role="region" aria-label="The page as it was sent"></div>
          <div class="zoom" role="group" aria-label="Size of the page">
            <button class="button plain icon" type="button" aria-label="Smaller"
              ?disabled=${zoom <= ZOOMS[0]} @click=${() => stepZoom(-1)}>${icon("minus")}</button>
            <button class="button plain fit" type="button" title="Fit the page"
              @click=${() => setZoom(1)}>${zoom === 1 ? "Fit" : `${zoom * 100} %`}</button>
            <button class="button plain icon" type="button" aria-label="Larger"
              ?disabled=${zoom >= ZOOMS[ZOOMS.length - 1]} @click=${() => stepZoom(1)}>${icon("plus")}</button>
          </div>
        </div>
        <div class="gutter">
          <div class="fold" role="separator" tabindex="0" aria-orientation="vertical"
            aria-label="Width of the page" aria-valuemin="25" aria-valuemax="75"
            aria-valuenow=${Math.round(share)}
            @pointerdown=${drag} @dblclick=${() => setShare(50)} @keydown=${foldKey}>
            <span class="grip"></span>
          </div>
          <div class="steps">
            <button class="button plain icon" type="button" aria-label="Narrower page"
              @click=${() => setShare(share - 8)}>${icon("left")}</button>
            <button class="button plain icon" type="button" aria-label="Wider page"
              @click=${() => setShare(share + 8)}>${icon("right")}</button>
          </div>
        </div>
        <div class="pane textpane">
          <div class="scroll texts read" tabindex="0" role="region" aria-label="What was read"></div>
        </div>
        <section class="dock" aria-label="The place you are at"></section>
        <svg class="bands" aria-hidden="true"></svg>
      </main>
      <div class="one-view"></div>
      <aside class="place overview" data-place="overview">${place("overview", opened, given)}</aside>
      ${keyList(given)}
      <p class="away announcer" aria-live="polite"></p>
    </div>`;
  }

  // --- One at a time ---

  /** What "One at a time" is drawn from. */
  function oneTold() {
    const target = currentTarget();
    const element =
      current && target?.at !== undefined
        ? (data.get(current.page)?.elements[target.at] ?? null)
        : null;
    const part = chosen && elementAt(chosen);
    const frame = current ? frames[current.page - 1] : undefined;
    // What keeps the picture of the mark's page from being shown, in words.
    let why = problem ? PROBLEMS[problem] : "";
    if (!why && frame?.unfetched) why = "Not shown: the app does not answer.";
    else if (!why && frame?.undrawn) why = "This page could not be drawn.";
    return {
      desk: deskNow(),
      chosen: chosen && part ? { ...chosen, element: part } : null,
      at: current ? positionOf(current) : undefined,
      total: total(),
      target,
      element,
      marks:
        current && target?.at !== undefined
          ? (marksOn(current.page)?.parts.get(target.at) ?? [])
          : [],
      whole,
      toggleWhole: () => {
        whole = !whole;
        draw();
      },
      correcting: {
        cell:
          current && chosen?.page === current.page && chosen.at === target?.at
            ? (chosen.cell ?? null)
            : null,
        block: chosen?.block,
        captioned: chosen?.caption,
        changes: element ? fixes.changes(element) : undefined,
        editing: element ? fixes.editing(element) : undefined,
        chooseCell: (
          /** @type {number} */ block,
          /** @type {import("./table/table.js").Spot} */ spot,
          /** @type {"click" | "key"} */ from,
        ) => chooseHere({ cell: { block, ...spot } }, from),
        chooseCaption: (/** @type {number} */ block) =>
          chooseHere({ caption: block, block }),
        chooseBlock: (/** @type {number} */ block) => chooseHere({ block }),
        leave: () => fixes.leave(),
      },
      pictured: !why,
      problem: why,
    };
  }

  function drawOne() {
    const root = /** @type {HTMLElement | null} */ (
      container.querySelector(".one-view")
    );
    if (!root || !shown) return;
    const before = shownOne;
    const open = view === "one" && frames.length > 0;
    const given = open ? oneTold() : undefined;
    render(given ? oneView(given) : nothing, root);
    shownOne = new Set(root.querySelectorAll("img"));
    const same =
      shownOne.size === before.size && [...shownOne].every((one) => before.has(one));
    for (const old of before) if (!shownOne.has(old)) pictures.release(old);
    if (!given || !current) return;
    const number = current.page;
    const size = [root.querySelector(".evidence")?.clientWidth, innerHeight];
    const key = [current.id, whole, ...size].join(" ");
    if (!same || key !== arranged) {
      arranged = key;
      arrangeOne(root, given, frames[number - 1], (image, wide) =>
        want(image, number, rounded(wide)),
      );
    }
    // What was read there may hold a figure, cut from the page as in the text.
    const read = root.querySelector(".reading");
    if (read && !unpictured(frames[number - 1])) cutFigures(read, frames[number - 1]);
    showListed(root);
    drawFormulas(root)?.then(() => {
      if (!leaving.signal.aborted && view === "one") drawFormulas(root);
    });
    markScrollers(root);
  }

  // What the list of "One at a time" was last scrolled for: the list itself, the
  // place, and where it stands among the entries, which pages that arrive change.
  /** @type {{ list: Element | null, place: string }} */
  let listedFor = { list: null, place: "" };

  /** Bring the place at hand into sight in the list, once each time it or the list
   * is new. @param {HTMLElement} root */
  function showListed(root) {
    const list = root.querySelector(".contents");
    const entry = list?.querySelector('[aria-current="step"]');
    if (!list || !entry) return;
    const at = [...list.querySelectorAll("li")].indexOf(
      /** @type {HTMLLIElement} */ (entry.parentElement),
    );
    const place = `${current?.id} ${at}`;
    if (listedFor.list === list && listedFor.place === place) return;
    listedFor = { list, place };
    const [box, over] = [entry.getBoundingClientRect(), list.getBoundingClientRect()];
    if (box.top < over.top) list.scrollTop -= over.top - box.top;
    else if (box.bottom > over.bottom) list.scrollTop += box.bottom - over.bottom;
  }

  /** What is said of an app that no longer answers. @param {DocumentShape} opened */
  function saidLost(opened) {
    if (lost === "no_key") {
      return "The app was started again, and this page's key is from before. Open the address it printed; what you see here is all this page can show.";
    }
    const command =
      opened.source === "opened"
        ? "slm-ocr app DOCUMENT --result RESULT.json"
        : "slm-ocr app";
    return html`The app has stopped; what you see is kept. To go on, start it again in a
      terminal with <code>${command}</code> and open the address it prints. If it comes
      back with this page's key, the page carries on by itself.`;
  }

  // --- When a call fails ---

  /** A call failed: see whether the app is there, at once the first time. */
  function trouble() {
    if (looking !== undefined || lost || leaving.signal.aborted) return;
    looking = setTimeout(look, misses ? Math.min(8000, 1000 * 2 ** misses) : 0);
  }

  async function look() {
    const found = await ask(key, send, "/api/state");
    looking = undefined;
    if (leaving.signal.aborted) return;
    if (found.kind === "no_key") return sayLost("no_key");
    if (found.kind !== "ok") {
      sayLost("stopped");
      looking = setTimeout(look, LOOK_AGAIN);
      return;
    }
    if (lost) sayLost(null);
    // It answers, so what failed was that call: it is asked again, less and less often.
    else misses += 1;
    recover();
  }

  /** @param {typeof lost} why */
  function sayLost(why) {
    if (why === lost) return;
    lost = why;
    if (!why) {
      misses = 0;
      unread.clear();
    }
    draw();
    redraw();
    drawDock();
    ribbon();
  }

  /** Ask again for what the screen lacks. */
  function recover() {
    for (const frame of frames) {
      if (frame.unfetched) {
        frame.unfetched = false;
        if (frame.paperFilled) drawPaper(frame);
        if (frame.textFilled) drawText(frame);
      } else if (frame.textFilled) drawFigures(frame);
      if (frame.thumbFilled && frame.thumb.querySelector("img")?.hidden)
        drawThumb(frame);
      if (frame.paperFilled || frame.textFilled) ensure(frame.number);
    }
    drawDock();
    fixes.retry();
    // "One at a time" asks for its picture again, and for a mark not yet reached.
    arranged = "";
    drawOne();
    if (view === "one" && !current) void arrive(asked.at);
    readAhead();
  }

  /** Once the desk stands: give every page its place and watch what is near. */
  function begin() {
    if (!shown) return;
    const [strip, pages, texts] = [one(".strip"), one(".pages"), one(".texts")];
    // Made here and not by the template, which would add comments of its own to
    // each: there is one of each for every page of the document (C321).
    const made = (
      /** @type {string} */ tag,
      /** @type {string} */ name,
      /** @type {number} */ number,
      /** @type {Element} */ parent,
    ) => {
      const node = document.createElement(tag);
      node.className = name;
      node.dataset.page = String(number);
      parent.append(node);
      return node;
    };
    frames = shown.pages.map(({ number, width, height, unit }) => {
      const paper = made("div", "paper", number, pages);
      const text = made("section", "page", number, texts);
      text.setAttribute("aria-label", `Page ${number}`);
      const thumb = made("button", "thumb", number, strip);
      thumb.setAttribute("type", "button");
      thumb.setAttribute("aria-label", `Page ${number}`);
      thumb.addEventListener("click", () => goToPage(number), listen);
      paper.style.setProperty("aspect-ratio", `${width} / ${height}`);
      // The small page is 50 px wide, over its number.
      thumb.style.setProperty(
        "min-height",
        `${Math.round((50 * height) / width) + 34}px`,
      );
      text.style.setProperty("min-height", "30rem");
      return {
        number,
        width,
        height,
        unit,
        pictured: [],
        paper,
        text,
        thumb,
        paperNear: false,
        textNear: false,
        paperFilled: false,
        textFilled: false,
        thumbFilled: false,
      };
    });
    watches = [
      watch(one(".pages"), "50% 0px", "paper", paperNear),
      watch(one(".texts"), "50% 0px", "text", textNear),
      watch(one(".strip"), "50% 0px", "thumb", thumbNear),
    ];
    for (const pane of [one(".pages"), one(".texts")]) {
      for (const type of ["wheel", "touchstart", "pointerdown", "keydown"]) {
        pane.addEventListener(
          type,
          () => {
            leader = pane;
            jumped = undefined;
          },
          { ...listen, passive: true },
        );
      }
      pane.addEventListener(
        "scroll",
        () => {
          if (leader === pane && zoom === 1) follow(pane);
          if (pane.classList.contains("pages")) markShown();
          ribbon();
        },
        { ...listen, passive: true },
      );
    }
    sizes = new ResizeObserver(() => {
      rewidth();
      // The pictures beside a mark are placed by their size, and what is at hand
      // stays in sight in the new room.
      if (view === "one") drawOne();
      else {
        drawDock();
        if (chosen || current) reveal("resize");
      }
      ribbon();
    });
    sizes.observe(one(".desk"));
    document.addEventListener("keydown", keys, listen);
    document.addEventListener("focusin", uncover, listen);
    container.addEventListener("scroll", listScrolled, {
      ...listen,
      capture: true,
      passive: true,
    });
    darkSystem.addEventListener("change", draw, listen);
    drawDock();
    markShown();
    readAhead();
    fixes.load();
    // The browser asks before what is not saved is lost.
    window.addEventListener(
      "beforeunload",
      (event) => {
        if (fixes.unsaved()) event.preventDefault();
      },
      listen,
    );
    arrive(asked.at);
  }

  /** Go to the mark the address names, or, one at a time, to the first.
   * @param {string | null} at */
  async function arrive(at) {
    const named = /^(\d{1,6})\.(\d{1,6})$/.exec(at ?? "");
    const number = Number(named?.[1]);
    if (named && number >= 1 && number <= frames.length) {
      const read = await ensure(number);
      const found = read?.findings[Number(named[2]) - 1];
      if (found && !current) return goTo(found, "step");
    }
    if (view === "one" && !current) return stepFrom(1, 1);
  }

  /**
   * @param {HTMLElement} root
   * @param {string} margin
   * @param {"paper" | "text" | "thumb"} part
   * @param {(frame: Frame, near: boolean) => void} changed
   */
  function watch(root, margin, part, changed) {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const number = Number(/** @type {HTMLElement} */ (entry.target).dataset.page);
          changed(frames[number - 1], entry.isIntersecting);
        }
        ribbon();
      },
      { root, rootMargin: margin },
    );
    for (const frame of frames) observer.observe(frame[part]);
    return observer;
  }

  // What is filled has one rule (C321): a page's picture with its boxes, and its
  // text, are there while its place is near its pane, or while it holds what is
  // chosen. `settle` alone fills and empties them. Whatever scrolls a pane is
  // told by the observers, and whatever changes the choice tells it here.

  /** @param {Frame} frame */
  function settle(frame) {
    const held = (chosen?.page ?? current?.page) === frame.number;
    const paper = held || frame.paperNear;
    const text = held || frame.textNear;
    if (paper && !frame.paperFilled) drawPaper(frame);
    else if (!paper && frame.paperFilled) emptyPaper(frame);
    if (text && !frame.textFilled) drawText(frame);
    else if (!text && frame.textFilled) emptyText(frame);
    if (paper || text) ensure(frame.number);
  }

  /** @param {Frame} frame @param {boolean} near */
  function paperNear(frame, near) {
    frame.paperNear = near;
    settle(frame);
  }

  /** @param {Frame} frame @param {boolean} near */
  function textNear(frame, near) {
    frame.textNear = near;
    settle(frame);
  }

  /** @param {Frame} frame @param {boolean} near */
  function thumbNear(frame, near) {
    if (near) drawThumb(frame);
    else if (frame.thumbFilled) emptyThumb(frame);
  }

  /** A small page of the strip: its picture, its number and whether all was read.
   * @param {Frame} frame */
  function drawThumb(frame) {
    const found = places(findingsOf(frame.number) ?? []).map(kindOf);
    const kinds = KINDS.filter((kind) => found.includes(kind)).slice(0, 3);
    render(
      html`<span class="sheet"><img alt="" hidden /></span><span class="signs"
        aria-hidden="true">${kinds.map(sign)}</span><span
        class="number">${frame.number}</span>`,
      frame.thumb,
    );
    frame.thumbFilled = true;
    const sheet = /** @type {HTMLElement} */ (frame.thumb.querySelector(".sheet"));
    sheet.style.setProperty("aspect-ratio", `${frame.width} / ${frame.height}`);
    const image = /** @type {HTMLImageElement} */ (sheet.firstElementChild);
    if (problem) {
      pictures.release(image);
      image.removeAttribute("src");
      image.hidden = true;
    } else want(image, frame.number, width(sheet), true);
  }

  /** @param {Frame} frame */
  function emptyThumb(frame) {
    const image = frame.thumb.querySelector("img");
    if (image) pictures.release(image);
    render(nothing, frame.thumb);
    frame.thumbFilled = false;
  }

  // --- What was read, as it comes ---

  /** @param {number} number @returns {Promise<PageShape | undefined>} */
  function ensure(number) {
    const found = data.get(number);
    if (found || number < 1 || number > frames.length) return Promise.resolve(found);
    let coming = loading.get(number);
    if (!coming) {
      coming = ask(key, send, `${documentPath(id)}/pages/${number}`).then((answer) => {
        loading.delete(number);
        if (leaving.signal.aborted) return undefined;
        if (answer.kind !== "ok") {
          unread.add(number);
          trouble();
          return undefined;
        }
        unread.delete(number);
        data.set(number, /** @type {PageShape} */ (answer.value));
        arrived(number);
        return data.get(number);
      });
      loading.set(number, coming);
    }
    return coming;
  }

  /** Every page's text, in order, so that the strip and the keys know them all. */
  async function readAhead() {
    if (reading) return;
    reading = true;
    let next = 1;
    const take = async () => {
      while (next <= frames.length && !lost && !leaving.signal.aborted) {
        const number = next++;
        if (!unread.has(number)) await ensure(number);
      }
    };
    await Promise.all([take(), take()]);
    reading = false;
  }

  /** The name of a small page, with what on it needs a look. @param {Frame} frame */
  function labelThumb(frame) {
    const { number } = frame;
    const found = places(findingsOf(number) ?? []).filter((one) => !("state" in one));
    const unread = found.filter((one) => kindOf(one) === "failed").length;
    const words = found.length ? `, ${needing(found.length, unread)}` : "";
    frame.thumb.setAttribute("aria-label", `Page ${number}${words}`);
  }

  /** @param {number} number */
  function arrived(number) {
    const frame = frames[number - 1];
    if (frame.textFilled) drawText(frame);
    if (frame.paperFilled) drawPaper(frame);
    labelThumb(frame);
    if (frame.thumbFilled) drawThumb(frame);
    if (listing || current || view === "one") refreshSoon();
    ribbon();
  }

  // --- The pages ---

  /** A width of picture as it is asked for. @param {number} wanted */
  const rounded = (wanted) =>
    Math.min(WIDEST, Math.max(200, Math.ceil(wanted / 200) * 200));

  /** The width of picture to ask for, in pixels, for what holds it. */
  const width = (/** @type {Element} */ holder) =>
    rounded(holder.clientWidth * devicePixelRatio);

  /**
   * @param {HTMLImageElement} image
   * @param {number} number
   * @param {number} wide
   * @param {boolean} [thumb]
   */
  function want(image, number, wide, thumb = false, figure = false) {
    // A figure is cut from a picture at least as wide, such as the page's own.
    const asked = { page: number, width: wide, thumb, atLeast: figure };
    pictures.show(image, asked, (url, why) => {
      if (url) {
        image.src = url;
        image.hidden = false;
      } else {
        image.removeAttribute("src");
        image.hidden = true;
      }
      if (why) noPicture(number, why, thumb || figure, Boolean(url));
      else if (url && !thumb && !figure && retrying.delete(number)) {
        // Its small picture can be had again too.
        const frame = frames[number - 1];
        if (frame.thumbFilled) drawThumb(frame);
      }
    });
  }

  /**
   * @param {number} number
   * @param {string} why
   * @param {boolean} aside Whether what asked was not the page: a small picture,
   *   or a figure's part of it.
   * @param {boolean} shown Whether what asked still shows a picture of the page.
   */
  function noPicture(number, why, aside, shown) {
    if (why === "stopped" || why === "no_key") {
      // Nothing is wrong with the page: it waits for the app.
      const frame = frames[number - 1];
      if (!aside && !shown) {
        frame.unfetched = true;
        if (frame.paperFilled) drawPaper(frame);
        drawOne();
      }
      trouble();
      return;
    }
    if (why === "gone" || why === "changed") {
      problem = why;
      for (const frame of frames) {
        if (frame.textFilled) drawText(frame);
        if (frame.paperFilled) drawPaper(frame);
        // Drawn again, not emptied: a press on it must still find what it
        // pressed, and the strip keeps its numbers.
        if (frame.thumbFilled) drawThumb(frame);
      }
      drawDock();
      drawOne();
      return;
    }
    // A page says for itself that it could not be drawn, not its small picture or
    // a figure; and what it shows of it already is kept.
    if (aside || shown) return;
    const frame = frames[number - 1];
    retrying.delete(number);
    frame.undrawn = true;
    if (frame.textFilled) drawText(frame);
    if (frame.paperFilled) drawPaper(frame);
    ribbon();
    drawDock();
    drawOne();
  }

  /** @param {Frame} frame */
  function tryAgain(frame) {
    frame.undrawn = false;
    retrying.add(frame.number);
    drawPaper(frame);
    // Its figures can be cut from it again.
    if (frame.textFilled) drawText(frame);
    drawDock();
    drawOne();
    ribbon();
  }

  /**
   * Whether a page's picture cannot be shown, so that nothing is drawn over its
   * place: a box bounds what is printed (C307). @param {Frame} frame
   */
  const unpictured = (frame) => Boolean(problem || frame.undrawn || frame.unfetched);

  /** @param {Frame} frame */
  function blank(frame) {
    if (problem) return html`<div class="blank"><p>${PROBLEMS[problem]}</p></div>`;
    if (frame.unfetched) {
      const why = lost === "no_key" ? "was started again" : "has stopped";
      return html`<div class="blank"><p>Not shown: the app ${why}.</p></div>`;
    }
    return html`<div class="blank">
      <p>This page could not be drawn.</p>
      <button class="button again" type="button" @click=${() => tryAgain(frame)}>Try again</button>
    </div>`;
  }

  /** @param {Frame} frame */
  function drawPaper(frame) {
    const number = frame.number;
    const read = unpictured(frame) ? undefined : data.get(number);
    const before = frame.paper.querySelector("img");
    if (before && unpictured(frame)) pictures.release(before);
    render(
      html`${
        unpictured(frame)
          ? blank(frame)
          : html`<img alt=${`Page ${number} of the document`} draggable="false" hidden />`
      }
      ${
        read
          ? boxes(number, frame.width / frame.height, drawnOf(read), {
              chosen: (at) => same(chosen, { page: number, at }),
              hovered: (at) => same(hovered, { page: number, at }),
              kind: (at) => kindAt(number, at),
              choose: (at) => choose(number, at, "page"),
              hover: (at) => hover(at === null ? null : { page: number, at }),
            })
          : nothing
      }
      ${
        read
          ? pins(
              drawnOf(read),
              (at) => kindsAt(number, at),
              pageKinds(number),
              (at, kind) => choosePin(number, at, kind),
            )
          : nothing
      }`,
      frame.paper,
    );
    frame.paperFilled = true;
    placePins(frame.paper);
    const image = frame.paper.querySelector("img");
    if (image) want(image, number, width(frame.paper));
  }

  /** @param {Frame} frame */
  function emptyPaper(frame) {
    const image = frame.paper.querySelector("img");
    if (image) pictures.release(image);
    render(nothing, frame.paper);
    frame.paperFilled = false;
    const lacked = frame.undrawn || frame.unfetched;
    frame.undrawn = false;
    frame.unfetched = false;
    // Its figures, left out while it could not be shown, can be asked for again.
    if (lacked && frame.textFilled) drawText(frame);
  }

  /** Ask for the pictures at the width the screen now needs. */
  function rewidth() {
    for (const frame of frames) {
      const image = frame.paperFilled && frame.paper.querySelector("img");
      if (image) want(image, frame.number, width(frame.paper));
      if (frame.textFilled) {
        drawFigures(frame);
        markScrollers(frame.text);
      }
    }
  }

  // --- The text ---

  /** Put the text of a page at the top of its pane. @param {Frame} frame */
  function toTop(frame) {
    one(".texts").scrollTop = frame.text.offsetTop - 8;
  }

  /**
   * Change what a section of the text holds without moving what is on the screen,
   * when the section lies above it, or what was jumped to.
   *
   * @param {HTMLElement} section
   * @param {() => void} change
   */
  function steady(section, change) {
    const pane = one(".texts");
    const before = section.offsetHeight;
    const above = section.offsetTop + before <= pane.scrollTop;
    change();
    // Near the end of the document it could not be at the top until it, or what
    // is after it, had filled.
    if (jumped) toTop(jumped);
    else if (above) pane.scrollTop += section.offsetHeight - before;
  }

  /** @param {Frame} frame */
  function drawText(frame) {
    const number = frame.number;
    steady(frame.text, () => {
      render(
        pageText(number, frames.length, data.get(number), {
          chosen: (at) => same(chosen, { page: number, at }),
          hovered: (at) => same(hovered, { page: number, at }),
          stop: chosen ? (chosen.page === number ? chosen.at : null) : 0,
          choose: (at, from, block) =>
            choose(
              number,
              at,
              from ?? "text",
              undefined,
              block === undefined ? {} : { block },
            ),
          changes: fixes.changes,
          editing: fixes.editing,
          block: (at) =>
            same(chosen, { page: number, at }) ? chosen?.block : undefined,
          captioned: (at) =>
            same(chosen, { page: number, at }) ? chosen?.caption : undefined,
          chooseCaption: (at, block, from) =>
            choose(number, at, from === "key" ? "key" : "text", undefined, {
              block,
              caption: block,
            }),
          hover: (at) => hover(at === null ? null : { page: number, at }),
          away: lost !== null,
          cell: (at) => (same(chosen, { page: number, at }) && chosen?.cell) || null,
          chooseCell: (at, cell, from) =>
            choose(number, at, from === "key" ? "key" : "text", cell),
          enter: (at) => enterTable(number, at),
          // Escape while something is typed leaves what is typed, and not the cell.
          leave: (at) => (fixes.typing() ? fixes.leave() : choose(number, at, "key")),
          pictured: !unpictured(frame),
          marks: (at) => marksOn(number)?.parts.get(at) ?? [],
          pageMarks: marksOn(number)?.page ?? [],
          current: current?.id ?? null,
          open: (finding) => goTo(finding, "text"),
        }),
        frame.text,
      );
      if (data.has(number)) frame.text.style.removeProperty("min-height");
      finish(frame);
    });
    frame.textFilled = true;
  }

  /** What the drawn text still needs: its formulas, the pictures of its figures,
   * and the reach of what scrolls. @param {Frame} frame */
  function finish(frame) {
    const waiting = drawFormulas(frame.text);
    waiting?.then(() => {
      if (leaving.signal.aborted || !frame.textFilled) return;
      steady(frame.text, () => {
        drawFormulas(frame.text);
        markScrollers(frame.text);
      });
      ribbon();
    });
    drawFigures(frame);
    markScrollers(frame.text);
  }

  /** The pictures of the figures of a page's text.
   * @param {Frame} frame */
  function drawFigures(frame) {
    const images = cutFigures(frame.text, frame);
    for (const old of frame.pictured) if (!images.includes(old)) pictures.release(old);
    frame.pictured = images;
  }

  /** Cut the pictures of the figures that are drawn under `root`, each from the
   * page's picture: one picture of the page, wide enough for them all.
   * @param {Element} root @param {Frame} frame */
  function cutFigures(root, frame) {
    const found = figures(root);
    let wide = 0;
    for (const { image, box } of found) {
      const crop = /** @type {HTMLElement} */ (image.parentElement);
      crop.style.setProperty("width", `min(100%, ${shownWidth(box, frame)}px)`);
      placeCrop(image, box, frame);
      wide = Math.max(
        wide,
        pictureWidth(crop.clientWidth || 1, box[2] - box[0], devicePixelRatio),
      );
    }
    for (const { image } of found) {
      // While the app does not answer, only what is held already can be shown.
      if (!lost || image.getAttribute("src"))
        want(image, frame.number, wide, false, true);
    }
    return found.map((one) => one.image);
  }

  /** @param {Frame} frame */
  function emptyText(frame) {
    frame.text.style.setProperty("min-height", `${frame.text.offsetHeight}px`);
    for (const image of frame.pictured) pictures.release(image);
    frame.pictured = [];
    render(nothing, frame.text);
    frame.textFilled = false;
  }

  // --- Choosing: the other side answers at once ---

  /** @param {Spot | null} first @param {Spot} second */
  function same(first, second) {
    return first?.page === second.page && first.at === second.at;
  }

  /** @param {Spot} spot */
  const partNode = ({ page, at }) =>
    /** @type {HTMLElement | null} */ (
      frames[page - 1].text.querySelector(`.part[data-at="${at}"]`)
    );

  /** The parts of a page that are drawn. @param {PageShape} read */
  const drawnOf = (read) => read.elements.slice(0, LIMITS.parts);

  /** @param {Spot} spot */
  const elementAt = ({ page, at }) =>
    at < LIMITS.parts ? data.get(page)?.elements[at] : undefined;

  /** Draw again every page whose marks may have changed. */
  function redraw() {
    for (const frame of frames) {
      if (frame.textFilled) drawText(frame);
      if (frame.paperFilled) drawPaper(frame);
    }
  }

  /** Fill the page of what is at hand now, and let go the one left behind.
   * @param {number | undefined} before The page chosen before. */
  function moved(before) {
    const number = chosen?.page ?? current?.page;
    if (before && before !== number) settle(frames[before - 1]);
    if (number === undefined) return;
    settle(frames[number - 1]);
    redraw();
  }

  /**
   * @param {number} number
   * @param {number} at
   * @param {"page" | "text" | "key"} from
   * @param {Cell} [cell]
   * @param {Partial<Spot>} [within] The block or caption that was pressed.
   */
  async function choose(number, at, from, cell, within = {}) {
    // To look at the page while typing is part of typing.
    if (fixes.typingAt(number, at) && from === "page") return;
    fixes.settle();
    const mine = ++turn;
    if (!data.has(number)) await ensure(number);
    if (mine !== turn || leaving.signal.aborted || !elementAt({ page: number, at }))
      return;
    const before = chosen?.page ?? current?.page;
    // Back from a cell to its part, the mark at hand is still the one.
    const held =
      !cell &&
      marksOn(number)
        ?.parts.get(at)
        ?.some((mark) => mark.finding.id === current?.id);
    setChosen({ page: number, at, ...(cell ? { cell } : {}) });
    const asked = chosen?.cell;
    current = held ? current : markFor(number, at, asked);
    // By pointer, a mark of a row shows its row; by key the arrows stay on the part.
    const found = !cell && !within.block && from !== "key" && current;
    const shownAt = found
      ? cellOf(
          targetOf(found, /** @type {PageShape} */ (data.get(number)), LIMITS),
          data.get(number),
        )
      : cell;
    setChosen({ page: number, at, ...(shownAt ? { cell: shownAt } : {}), ...within });
    leader = undefined;
    jumped = undefined;
    moved(before);
    draw();
    drawDock();
    reveal(from);
    ribbon();
    announce();
  }

  /** A sign on the page was pressed. */
  function choosePin(
    /** @type {number} */ number,
    /** @type {number | null} */ at,
    /** @type {ShownKind} */ kind,
  ) {
    const marks = marksOn(number);
    const of = at === null ? marks?.page : marks?.parts.get(at);
    const found =
      of?.find((mark) => kindOf(mark.finding) === kind) ??
      marks?.all.find((mark) => kindOf(mark.finding) === kind);
    if (found) goTo(found.finding, "page");
    else if (at !== null) choose(number, at, "page");
  }

  /**
   * To a mark: it is at hand, shown with its page, part and row, and said.
   *
   * @param {Finding} finding
   * @param {"page" | "text" | "key" | "step"} from
   */
  async function goTo(finding, from) {
    const number = finding.page;
    if (number < 1 || number > frames.length) return;
    fixes.settle();
    const mine = ++turn;
    const read = data.get(number) ?? (await ensure(number));
    if (mine !== turn || leaving.signal.aborted || !read) return;
    const before = chosen?.page ?? current?.page;
    // As it stands now, with what a person has answered.
    const held = findingsOf(number)?.find((one) => one.id === finding.id) ?? finding;
    const target = targetOf(held, read, LIMITS);
    const cell = cellOf(target, read);
    const of = target.at === undefined ? undefined : read.elements[target.at];
    // Of several blocks, the marked one is chosen.
    const block =
      target.level === "block" && of && of.blocks.length > 1 ? target.block : undefined;
    current = held;
    whole = false;
    listing = false;
    setChosen(
      target.at === undefined
        ? null
        : {
            page: number,
            at: target.at,
            ...(cell ? { cell } : {}),
            ...(block === undefined ? {} : { block }),
          },
    );
    leader = undefined;
    jumped = undefined;
    moved(before);
    draw();
    drawDock();
    reveal(from);
    ribbon();
    announce();
  }

  /** Say the mark at hand to a screen reader, once. */
  function announce() {
    const said = container.querySelector(".announcer");
    if (!said) return;
    if (!current) {
      told = "";
      said.textContent = note;
      note = "";
      return;
    }
    if (told === current.id) return;
    told = current.id;
    const at = positionOf(current);
    const mark = announcement(
      current,
      where(current, data.get(current.page)),
      at ? [at, total()] : undefined,
    );
    said.textContent = [note, mark].filter(Boolean).join(" ");
    note = "";
  }

  /** To the mark after the one at hand, or before. @param {1 | -1} by */
  function step(by) {
    const number = current?.page ?? chosen?.page ?? (view === "one" ? 1 : pageShown());
    return stepFrom(number, by);
  }

  /** The first place from a page on, past what is at hand on that page.
   * @param {number} start @param {1 | -1} by */
  async function stepFrom(start, by) {
    if (!total()) return;
    const mine = turn;
    let number = start;
    for (let gone = 0; gone <= frames.length; gone += 1) {
      const arrivedNow = data.get(number) ?? (await ensure(number));
      const read = fixes.page(arrivedNow);
      if (mine !== turn || leaving.signal.aborted || !read) return;
      let found;
      if (gone === 0 && current?.page === number) {
        found = neighbour(read.findings, current.id, by, unjudged);
      } else if (gone === 0 && !current && chosen?.page === number) {
        const marks = marksOn(number)?.all ?? [];
        const row = (chosen.cell?.via ?? chosen.cell)?.row ?? 0;
        found = beyond(marks, chosen.at, row, by, unjudged)?.finding;
      } else found = neighbour(read.findings, null, by, unjudged);
      if (found) return goTo(found, "step");
      number = ((number - 1 + by + frames.length) % frames.length) + 1;
    }
  }

  /** To the first place of the document. */
  function start() {
    turn += 1;
    chosen = null;
    current = null;
    return stepFrom(1, 1);
  }

  let scrolled = false;

  /** A long list was scrolled: what has come into sight is drawn.
   * @param {Event} event */
  function listScrolled(event) {
    const pane = /** @type {Element} */ (event.target);
    if (scrolled || !pane.matches?.(".contents, .found-panel")) return;
    scrolled = true;
    requestAnimationFrame(() => {
      scrolled = false;
      if (!leaving.signal.aborted && lists.look(container)) draw();
    });
  }

  /** The list is put away once the focus goes to something that it covers: the
   * focus is never under it. @param {FocusEvent} event */
  function uncover(event) {
    const panel = listing ? container.querySelector(".found-panel") : null;
    const held = /** @type {Element} */ (event.target);
    if (!panel || panel.contains(held) || held.closest("dialog")) return;
    const [box, over] = [held.getBoundingClientRect(), panel.getBoundingClientRect()];
    if (box.right <= over.left || box.left >= over.right) return;
    if (box.bottom <= over.top || box.top >= over.bottom) return;
    listing = false;
    draw();
  }

  /** The list of what was found, opened or put away, with the focus. */
  function list(/** @type {boolean} */ open) {
    fixes.settle();
    listing = open;
    draw();
    const to = one(open ? ".found-panel .close" : ".masthead .status");
    to?.focus();
  }

  /** Into the first table of a part, at its first cell. */
  function enterTable(/** @type {number} */ number, /** @type {number} */ at) {
    const element = elementAt({ page: number, at });
    if (!element) return;
    const block = element.blocks.findIndex((one) => one.kind === "table") + 1;
    if (block) choose(number, at, "key", { block, row: 1, column: 1 });
  }

  function unchoose() {
    fixes.settle();
    turn += 1;
    const left = chosen?.page ?? current?.page;
    chosen = null;
    current = null;
    if (left) settle(frames[left - 1]);
    redraw();
    draw();
    drawDock();
    ribbon();
    announce();
  }

  /** @param {Spot | null} next */
  function hover(next) {
    const before = hovered;
    hovered = next;
    for (const number of new Set([before?.page, next?.page])) {
      if (!number) continue;
      const frame = frames[number - 1];
      if (frame.textFilled) drawText(frame);
      if (frame.paperFilled) drawPaper(frame);
    }
    ribbon();
  }

  /** What stands in the text for the mark at hand, or for what is chosen: its
   * cell, row, block, part, or its name under the page's number. */
  function textNode() {
    const target = currentTarget();
    const part = chosen && partNode(chosen);
    const cell = part && chosen?.cell && cellNode(part, chosen.cell);
    if (cell) return cell;
    if (part && chosen?.caption) {
      const caption = part.querySelector(
        `.block[data-block="${chosen.caption}"] caption`,
      );
      if (caption) return /** @type {HTMLElement} */ (caption);
    }
    if (part && chosen?.block) {
      const block = part.querySelector(`.block[data-block="${chosen.block}"]`);
      if (block) return /** @type {HTMLElement} */ (block);
    }
    if (part && target?.level === "block") {
      const block = part.querySelector(`.block[data-block="${target.block}"]`);
      if (block) return /** @type {HTMLElement} */ (block);
    }
    if (part) return part;
    if (!current || target?.level !== "page") return null;
    return /** @type {HTMLElement | null} */ (
      frames[current.page - 1].text.querySelector('.page-marks [aria-current="true"]')
    );
  }

  /** Show what is chosen, on the side it was not chosen on.
   * @param {"page" | "text" | "key" | "step" | "resize"} from */
  function reveal(from) {
    const focused = from === "key" || from === "step";
    if (view === "one") {
      if (from !== "step") return;
      const stage = one(".stage");
      stage.scrollTop = 0;
      (stage.querySelector("h2") ?? stage).focus({ preventScroll: true });
      return;
    }
    const number = chosen?.page ?? current?.page;
    if (number === undefined) return;
    const node = textNode();
    if (node) {
      bring(one(".texts"), node, 0.36);
      if (node.matches("td, th")) bringAcross(node);
    }
    const element = chosen && elementAt(chosen);
    if (from !== "page") {
      const box = element && !element.whole_page ? element.box : [0, 0, 1, 0.5];
      bringBox(frames[number - 1], box);
    }
    if (!focused) return;
    // On a phone that shows the page, the text is not there to take the focus.
    const hidden = PHONE.matches && side === "page";
    const to = hidden ? one(".dock h2") : node;
    if (hidden) to?.setAttribute("tabindex", "-1");
    to?.focus({ preventScroll: true });
  }

  /** Scroll a wide table's frame to `cell`, past the column that stays.
   * @param {HTMLElement} cell */
  function bringAcross(cell) {
    const frame = cell.closest(".frame");
    if (!frame || frame.scrollWidth <= frame.clientWidth) return;
    const view = frame.getBoundingClientRect();
    const found = cell.getBoundingClientRect();
    const pinned = frame.classList.contains("pinned")
      ? (frame.querySelector(".first")?.getBoundingClientRect().width ?? 0)
      : 0;
    // The column that stays is at the left, or at the right of a table that runs
    // from right to left.
    const rtl = frame.getAttribute("dir") === "rtl";
    const left = view.left + (rtl ? 0 : pinned);
    const right = view.right - (rtl ? pinned : 0);
    if (cell.classList.contains("first")) frame.scrollLeft = 0;
    // In whole pixels, and past the edge: WebKit would else leave a part of one.
    else if (found.left < left) frame.scrollLeft += Math.floor(found.left - left) - 1;
    else if (found.right > right)
      frame.scrollLeft += Math.ceil(found.right - right) + 1;
  }

  /** Scroll `node` to `at` of the pane's height, unless it is in sight.
   * @param {HTMLElement} pane @param {HTMLElement} node @param {number} at */
  function bring(pane, node, at) {
    const found = node.getBoundingClientRect();
    const view = pane.getBoundingClientRect();
    if (found.top >= view.top + 24 && found.bottom <= view.bottom - 24) return;
    const tall = Math.min(found.height, view.height * 0.6);
    pane.scrollTop += found.top - view.top - (view.height - tall) * at;
  }

  /** @param {Frame} frame @param {number[]} box */
  function bringBox(frame, [x0, y0, x1, y1]) {
    const pane = one(".pages");
    const view = pane.getBoundingClientRect();
    const sheet = frame.paper.getBoundingClientRect();
    const top = sheet.top + y0 * sheet.height;
    const bottom = sheet.top + y1 * sheet.height;
    if (top < view.top + 20 || bottom > view.bottom - 20) {
      pane.scrollTop +=
        top - view.top - Math.max(28, (view.height - (bottom - top)) * 0.4);
    }
    if (sheet.width > view.width) {
      // In the middle if it fits across, else from where it begins.
      const fits = (x1 - x0) * sheet.width <= view.width;
      const at = sheet.left + (fits ? (x0 + x1) / 2 : x0) * sheet.width;
      pane.scrollLeft += at - (view.left + (fits ? view.width / 2 : 20));
    }
  }

  /** The part above or below what is chosen, across the pages.
   * @param {1 | -1} by */
  async function partBy(by) {
    const mine = turn;
    let number = chosen?.page ?? pageShown();
    let at = chosen ? chosen.at + by : by > 0 ? 0 : Number.POSITIVE_INFINITY;
    while (number >= 1 && number <= frames.length) {
      const read = data.get(number) ?? (await ensure(number));
      if (mine !== turn || !read) return;
      const count = drawnOf(read).length;
      at = Math.min(at, by < 0 ? count - 1 : at);
      if (at >= 0 && at < count) return choose(number, at, "key");
      number += by;
      at = by > 0 ? 0 : Number.POSITIVE_INFINITY;
    }
  }

  /** The page on the screen. */
  function pageShown() {
    const pane = one(".pages");
    const line = pane.scrollTop + pane.clientHeight * 0.35;
    let found = 1;
    for (const frame of frames) {
      if (frame.paper.offsetTop > line) break;
      found = frame.number;
    }
    return found;
  }

  /** Mark, among the small pages, the one that is on the screen. */
  function markShown() {
    const number = pageShown();
    if (number !== front) {
      front = number;
      pictures.reorder();
    }
    for (const frame of frames) {
      if (frame.number === number) frame.thumb.setAttribute("aria-current", "page");
      else frame.thumb.removeAttribute("aria-current");
    }
    const strip = one(".strip");
    const { offsetTop, offsetHeight } = frames[number - 1].thumb;
    const out =
      offsetTop < strip.scrollTop ||
      offsetTop + offsetHeight > strip.scrollTop + strip.clientHeight;
    if (out) strip.scrollTop = offsetTop - strip.clientHeight / 2;
  }

  /** @param {number} number */
  function goToPage(number) {
    const frame = frames[number - 1];
    leader = undefined;
    jumped = frame;
    one(".pages").scrollTop = frame.paper.offsetTop - 20;
    toTop(frame);
    markShown();
    ribbon();
  }

  /** The two sides move together.
   * @param {HTMLElement} pane */
  function follow(pane) {
    const page = pane.classList.contains("pages");
    const other = one(page ? ".texts" : ".pages");
    const line = pane.scrollTop + pane.clientHeight * 0.3;
    for (const frame of frames) {
      const node = page ? frame.paper : frame.text;
      if (line > node.offsetTop + node.offsetHeight + 24) continue;
      const part = Math.min(
        1,
        Math.max(0, (line - node.offsetTop) / node.offsetHeight),
      );
      const match = page ? frame.text : frame.paper;
      other.scrollTop =
        match.offsetTop + part * match.offsetHeight - other.clientHeight * 0.3;
      return;
    }
  }

  // --- The size of the page, and the fold ---

  /** @param {number} next */
  function setZoom(next) {
    const pane = one(".pages");
    const middle = (pane.scrollTop + pane.clientHeight / 2) / pane.scrollHeight;
    zoom = next;
    pane.style.setProperty("--zoom", String(zoom));
    draw();
    pane.scrollTop = middle * pane.scrollHeight - pane.clientHeight / 2;
    pane.scrollLeft = (pane.scrollWidth - pane.clientWidth) / 2;
    rewidth();
    drawDock();
    ribbon();
  }

  /** @param {1 | -1} by */
  function stepZoom(by) {
    const next = ZOOMS[ZOOMS.indexOf(zoom) + by];
    if (next) setZoom(next);
  }

  /** Show what is chosen larger on the page, or the whole page again. */
  function larger() {
    if (view === "one") {
      whole = !whole;
      draw();
      return;
    }
    const element = chosen && elementAt(chosen);
    if (zoom > 1) setZoom(1);
    else if (element) {
      // As large as still shows the part whole across, but larger than it was.
      const fits = 0.98 / (element.box[2] - element.box[0]);
      setZoom(ZOOMS.findLast((step) => step > 1 && step <= Math.min(3, fits)) ?? 1.25);
    }
    if (chosen && element) bringBox(frames[chosen.page - 1], element.box);
    if (PHONE.matches) setSide("page");
  }

  /** @param {number} next */
  function setShare(next) {
    share = Math.min(75, Math.max(25, next));
    one(".desk").style.setProperty("--share", String(share));
    draw();
    rewidth();
    ribbon();
  }

  /** @param {PointerEvent} event */
  function drag(event) {
    const fold = /** @type {HTMLElement} */ (event.currentTarget);
    fold.setPointerCapture(event.pointerId);
    const area = one(".desk").getBoundingClientRect();
    const inset = one(".strip").offsetWidth;
    const move = (/** @type {PointerEvent} */ moved) =>
      setShare(((moved.clientX - area.left - inset) / (area.width - inset)) * 100);
    fold.addEventListener("pointermove", move);
    fold.addEventListener(
      "pointerup",
      () => fold.removeEventListener("pointermove", move),
      { once: true },
    );
  }

  /** @param {KeyboardEvent} event */
  function foldKey(event) {
    const by = { ArrowLeft: -4, ArrowRight: 4 }[event.key];
    if (!by) return;
    event.preventDefault();
    event.stopPropagation();
    setShare(share + by);
  }

  /** @param {"text" | "page"} next */
  function setSide(next) {
    side = next;
    if (view === "one") {
      location.hash = href("side");
      return;
    }
    draw();
    if (chosen) reveal("text");
    ribbon();
  }

  /** The other view, or the same: with the place carried along.
   * @param {Asked} next */
  function showView(next) {
    keepAddress();
    if (next.view === view) return;
    fixes.settle();
    view = next.view;
    whole = false;
    listing = false;
    turn += 1;
    titled();
    if (!frames.length) return;
    // From a page to the first mark from that page on.
    const from = pageShown();
    refresh();
    if (current) goTo(current, "step");
    else if (view === "one") {
      chosen = null;
      stepFrom(from, 1);
      if (!total()) reveal("step");
    }
  }

  // --- The ribbon and the panel ---

  function ribbon() {
    if (ribbonAsked) return;
    ribbonAsked = true;
    requestAnimationFrame(() => {
      ribbonAsked = false;
      if (leaving.signal.aborted || !container.querySelector(".bands")) return;
      if (view === "one") return;
      drawRibbon(one(".bands"), one(".desk"), one(".pages"), one(".texts"), ties());
    });
  }

  /** @returns {import("./page/ribbon.js").Tie[]} */
  function ties() {
    if (one(".gutter").offsetParent === null || problem) return [];
    /** @type {[Spot, "now" | "hover"][]} */
    const spots = [];
    if (hovered && !(chosen && same(chosen, hovered))) spots.push([hovered, "hover"]);
    if (chosen) spots.push([chosen, "now"]);
    return spots.flatMap(([spot, how]) => {
      const frame = frames[spot.page - 1];
      const element = elementAt(spot);
      const found = partNode(spot);
      // A chosen cell's row, tied to the box of its whole table: the place of a
      // row on the page is not known.
      const node =
        (found &&
          spot.cell &&
          rowNode(found, { ...spot.cell, row: spot.cell.via?.row ?? spot.cell.row })) ||
        (how === "now" && textNode()) ||
        found;
      if (!element || !node || !frame.paperFilled || unpictured(frame)) return [];
      const kind =
        how === "now" && current ? kindOf(current) : kindsAt(spot.page, spot.at)[0];
      /** @type {[number, number, number, number]} */
      const box = element.whole_page ? [0, 0, 1, 1] : element.box;
      return [{ paper: frame.paper, box, node, kind, how }];
    });
  }

  function drawDock() {
    const node = /** @type {HTMLElement | null} */ (container.querySelector(".dock"));
    if (!node || !shown) return;
    const element = chosen ? elementAt(chosen) : undefined;
    const before = [...node.querySelectorAll("img")];
    const target = currentTarget();
    render(
      view === "one"
        ? nothing
        : dockContent({
            desk: deskNow(),
            chosen: chosen && element ? { ...chosen, element } : null,
            target,
            where: current ? where(current, data.get(current.page)) : "",
            at: current ? positionOf(current) : undefined,
            total: total(),
            marksHere: chosen
              ? places(
                  (marksOn(chosen.page)?.parts.get(chosen.at) ?? []).map(
                    (m) => m.finding,
                  ),
                  true,
                ).length
              : 0,
            larger: zoom > 1,
            touched: Boolean(element && touched(element)),
            pictured: chosen ? !unpictured(frames[chosen.page - 1]) : !problem,
            showLarger: larger,
            start,
          }),
      node,
    );
    const kind = current
      ? kindOf(current)
      : element?.status === "failed"
        ? "failed"
        : undefined;
    node.classList.toggle("field", Boolean(kind) && view === "side");
    if (kind) node.dataset.kind = kind;
    else delete node.dataset.kind;
    const images = [...node.querySelectorAll("img")];
    for (const old of before) if (!images.includes(old)) pictures.release(old);
    if (chosen && element && !unpictured(frames[chosen.page - 1])) {
      const frame = frames[chosen.page - 1];
      const block =
        target?.block === undefined ? undefined : element.blocks[target.block - 1];
      const row = current && block?.kind === "table" ? target?.row : undefined;
      // Where the row stands among the lines of the picture.
      const line =
        row === undefined || block?.kind !== "table"
          ? undefined
          : linesOf(
              data.get(chosen.page)?.findings ?? [],
              element.id,
              target?.block ?? 0,
              row,
              block.table.rows,
            );
      // A row that was added where one is missing is the line above that row.
      if (line && current?.missing_above && chosen.cell?.added !== undefined)
        line.row -= 1;
      // A table's picture is cut to whole rows, by its box as it is.
      const tabled = element.blocks.some((one) => one.kind === "table");
      const box = tabled ? element.box : padded(element.box, frame);
      for (const image of images) {
        const holder = /** @type {HTMLElement} */ (image.parentElement?.parentElement);
        holder.style.removeProperty("height");
        holder.style.removeProperty("max-height");
        holder.scrollTop = 0;
        const crop = /** @type {HTMLElement} */ (image.parentElement);
        crop.style.removeProperty("width");
        crop.style.removeProperty("margin-inline");
        placeCrop(image, box, frame);
        want(image, chosen.page, width(frame.paper));
        if (line) nearRow(image, line.row, line.rows);
      }
      fitPeek(node);
      if (block?.kind === "table" && current)
        namedFirst(node, block.table, changedColumn(element) ?? current.columns?.[0]);
    }
  }

  /** Whether a person changed what is chosen of this part, or added it.
   * @param {import("./types.js").Element} element */
  function touched(element) {
    const changes = fixes.changes(element);
    if (!changes) return false;
    const cell = chosen?.cell;
    if (!cell) return chosen?.block === undefined || changes.blocks.has(chosen.block);
    if (cell.added !== undefined) return true;
    return Boolean(changes.cells.get(cell.block)?.has(`${cell.row},${cell.column}`));
  }

  /** The column of the chosen cell, where a person changed or added it.
   * @param {import("./types.js").Element} element */
  function changedColumn(element) {
    const cell = chosen?.cell;
    if (!cell) return undefined;
    const changed =
      cell.added !== undefined ||
      fixes.changes(element)?.cells.get(cell.block)?.has(`${cell.row},${cell.column}`);
    return changed ? cell.column : undefined;
  }

  /**
   * Where the two halves of a wide table's picture do not both fit in the window,
   * show first the one that holds the cell that is named, or else the figures,
   * which are what a person came for.
   *
   * @param {HTMLElement} node The panel.
   * @param {import("./types.js").Table} table
   * @param {number | undefined} column The named one.
   */
  function namedFirst(node, table, column) {
    const peek = node.querySelector(".peek.broad");
    if (!peek) return;
    peek.classList.remove("right-first");
    const second = peek.querySelector(".half.right");
    if (!second || second.getBoundingClientRect().bottom <= innerHeight) return;
    // Which half a column is in is not known: figures stand to the right.
    const figured = figureColumns(table);
    const right =
      column === undefined
        ? figured.size > 0
        : figured.has(column) || column - 1 >= table.columns / 2;
    peek.classList.toggle("right-first", right);
  }

  /** Fit the whole of a part that was not read into the panel's picture, and say
   * where another part is cut there. @param {HTMLElement} node */
  function fitPeek(node) {
    const peek = node.querySelector(".peek");
    const holder = /** @type {HTMLElement | null} */ (peek?.querySelector(".half"));
    const crop = /** @type {HTMLElement | null} */ (holder?.querySelector(".crop"));
    const note = /** @type {HTMLElement | null} */ (node.querySelector(".peek-cut"));
    if (!peek || !holder || !crop || !note) return;
    if (peek.classList.contains("whole")) {
      const most = Number.parseFloat(getComputedStyle(holder).maxHeight);
      if (crop.offsetHeight > most) {
        crop.style.setProperty("width", `${(most / crop.offsetHeight) * 100}%`);
        crop.style.setProperty("margin-inline", "auto");
      }
    }
    note.hidden = !holder.clientHeight || crop.offsetHeight <= holder.clientHeight + 1;
  }

  /**
   * Scroll an enlarged picture of a table near a row. Where the row stands is not
   * known, so its share of the table's height is taken, with room for one row more
   * or less: a row that was lost in the reading is in the picture all the same.
   *
   * @param {HTMLImageElement} image @param {number} row @param {number} rows
   */
  function nearRow(image, row, rows) {
    const crop = /** @type {HTMLElement} */ (image.parentElement);
    const holder = /** @type {HTMLElement} */ (crop.parentElement);
    let line = crop.offsetHeight / rows;
    holder.style.removeProperty("height");
    holder.style.removeProperty("max-height");
    let most = Number.parseFloat(getComputedStyle(holder).maxHeight);
    if (!line || !holder.clientHeight) return;
    // Three rows, or all there are.
    const needed = line * Math.min(rows, 3);
    if (needed > most) {
      if (holder.parentElement?.classList.contains("broad")) {
        // A wide table's picture may be in two halves, each wider than its place,
        // which is as it should be: the halves are made taller.
        most = Math.ceil(needed);
        holder.style.setProperty("max-height", `${most}px`);
      } else {
        // A narrow table is enlarged so much that one row fills the picture: it
        // is shown less large.
        crop.style.setProperty("width", `${(most / needed) * 100}%`);
        crop.style.setProperty("margin-inline", "auto");
        line *= most / needed;
      }
    }
    // As many whole rows as there is room for, the row in the middle of them.
    // An odd number of them, so that no row is cut at an edge.
    const room = Math.max(1, Math.floor(most / line + 0.01));
    const shown = room > 2 && room % 2 === 0 ? room - 1 : room;
    const height = Math.min(most, Math.ceil(shown * line));
    holder.style.setProperty("height", `${height}px`);
    holder.scrollTop = Math.max(0, (row - 0.5) * line - height / 2);
  }

  // --- Keys ---

  /** The page before the one on the screen, or after. @param {1 | -1} by */
  function pageBy(by) {
    goToPage(Math.min(frames.length, Math.max(1, pageShown() + by)));
  }

  /** What each letter and sign does; nothing where letters are off. */
  function letter(/** @type {string} */ pressed, /** @type {boolean} */ shift) {
    if (!letters) return undefined;
    const sideOnly = (/** @type {() => void} */ run) =>
      view === "side" ? run : undefined;
    return {
      j: () => step(1),
      k: () => step(-1),
      "]": sideOnly(() => pageBy(1)),
      "[": sideOnly(() => pageBy(-1)),
      z: larger,
      e: fixes.edit,
      a: fixes.right,
      u: shift ? fixes.redo : fixes.undo,
      o: () => list(!listing),
      v: () => {
        location.hash = href(view === "one" ? "side" : "one");
      },
      "?": () => deskNow().showKeys(),
    }[pressed.length === 1 ? pressed.toLowerCase() : pressed];
  }

  /**
   * The keys while something is typed and its field has not the focus, as after a
   * look at the page: Enter and Escape do what their buttons say, E goes back to
   * the field, and no key answers, undoes or starts over what is typed.
   *
   * @param {KeyboardEvent} event @param {Element} target
   * @returns {boolean} Whether the key was one of these.
   */
  function typingKeys(event, target) {
    if (event.isComposing || event.keyCode === 229) return true;
    const pressed = event.key;
    if (pressed === "Escape") fixes.leave();
    // On a button or a link, Enter presses it.
    else if (pressed === "Enter" && !target.closest?.("button, a, summary"))
      fixes.save();
    else if (letters && pressed.toLowerCase() === "e") fixes.edit();
    else return letters && ["a", "u"].includes(pressed.toLowerCase());
    event.preventDefault();
    return true;
  }

  /** @param {KeyboardEvent} event */
  function keys(event) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey)
      return;
    const target = /** @type {Element} */ (event.target);
    if (target.closest?.("dialog, textarea, select, input:not([type=checkbox])"))
      return;
    if (fixes.typing() && typingKeys(event, target)) return;
    if (event.key === "Escape") {
      if (listing) list(false);
      // One at a time is always at a mark: there is nothing to let go.
      else if (view === "side" && (chosen || current)) unchoose();
      return;
    }
    const run = letter(event.key, event.shiftKey);
    if (run) {
      event.preventDefault();
      run();
      return;
    }
    const by = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    // On a button, a link and the fold, and in what scrolls inside the text, the
    // arrows are its own.
    const own = "button, a, input, [role=separator], .texts [role=region]";
    if (!by || view === "one" || target.closest?.(own)) return;
    event.preventDefault();
    partBy(by);
  }

  cover(html`<p class="lead" role="status">Opening.</p>`);
  load();

  return {
    leave: () => {
      fixes.close();
      leaving.abort();
      clearTimeout(again);
      clearTimeout(looking);
      for (const observer of watches) observer.disconnect();
      sizes?.disconnect();
      pictures.close();
      render(nothing, container);
      document.title = "slm-ocr";
    },
    show: showView,
  };
}
