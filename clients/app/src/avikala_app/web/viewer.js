// A document: the page on the left and what was read on it on the right, "Side by
// side", or "One at a time", a mark at a time (DESIGN.md). Every page has its place
// from the start, and only those near the screen are filled with a picture and text
// (C321). Choosing on either side shows the other at once, and never opens anything.
// The view keeps what is chosen and which mark is at hand, for both views.

import {
  act,
  appCommand,
  ask,
  documentPath,
  fetchPicture,
  forgets,
  forgotten,
  NOT_TO_BE_SAVED,
  sameAgain,
} from "./api.js";
import "./corrections/actions.js";
import { correcting } from "./corrections/controller.js";
import { elementChecked } from "./corrections/dealt.js";
import { notSaved, stillThere } from "./corrections/held.js";
import { addedRows } from "./corrections/model.js";
import { dockContent, padded, placeCrop } from "./dock.js";
import { openDownloads } from "./downloads/downloads.js";
import { fitForPaper } from "./downloads/fit.js";
import { offerable } from "./downloads/model.js";
import { paper } from "./downloads/paper.js";
import { figures } from "./figure/figure.js";
import { pictureTaking } from "./figure/take.js";
import { isPicture, pictureWidth, shownWidth } from "./figure/words.js";
import { drawFormulas } from "./formula/formula.js";
import { chooseLanguage, languageLine, question } from "./language/language.js";
import { lineOf } from "./language/model.js";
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
import { afterPress } from "./press.js";
import { documentActs, whyNot } from "./reading/acts.js";
import { announce as say } from "./reading/announce.js";
import { confirm } from "./reading/confirm.js";
import { follow as followReading } from "./reading/follow.js";
import { aboutDocument, finishedActs, readingPanel } from "./reading/panel.js";
import {
  live,
  announcement as readingAnnouncement,
  startingWords,
} from "./reading/words.js";
import { icon, sign } from "./signs.js";
import { refusal } from "./state.js";
import { cellAt, entered, figureColumns, placeIn } from "./table/grid.js";
import { cellNode, rowNode } from "./table/table.js";
import { named } from "./text/controls.js";
import { cutText, LIMITS } from "./text/limits.js";
import { marked } from "./text/marked.js";
import { markScrollers } from "./text/scroll.js";
import { pageText } from "./text/text.js";
import { darkSystem, themeButton, themeLine } from "./theme.js";
import { html, nothing, render } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./types.js").DocumentShape} DocumentShape */
/** @typedef {import("./types.js").PageShape} PageShape */
/** @typedef {import("./state.js").EngineAt} EngineAt */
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
// How long a part that was just read is said to be new, so that it appears.
const NEW_FOR = 600;
const PAGE_WORDS = {
  waiting: ", waiting",
  reading: ", being read",
  done: "",
  failed: ", not read",
};

const PROBLEMS = {
  gone: "The file is no longer where it was, so its pages cannot be shown. What was read is kept, on the right.",
  changed:
    "The file has changed since it was opened, so its pages are not shown: they could not be trusted to fit what was read.",
};

const PHONE = matchMedia("(max-width: 899px)");
// Between the line at hand and the panel under it, for its ring.
const AROUND_LINE = 6;

/** Whether something a person does in a pane scrolls it. @param {Event} event */
const scrolls = (event) =>
  !(event instanceof KeyboardEvent) ||
  (/^(Arrow|Page|Home|End| $)/.test(event.key) &&
    !(/** @type {Element} */ (event.target).closest("input, textarea")));
const LOW = matchMedia("(max-height: 699px)");
// The cell of what was read that a mark of "One at a time" is on.
const MARKED_CELL = ".reading :is(td, th):is([data-kind], [data-gap])";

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
 * @param {() => void} options.reopen Open the document anew, the page staying.
 * @param {ReturnType<typeof import("./language/chosen.js").chosenLanguage>}
 *   options.language The languages there are.
 * @returns {{ leave: () => void, show: (asked: Asked) => void }}
 */
export function openViewer({
  container,
  id,
  key,
  send,
  noKey,
  asked,
  reopen,
  language,
}) {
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
  let printing = false;
  // Whether every text is kept for the PDF that the app's button makes.
  let holding = false;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let looking;
  // How often a call failed while the app answered.
  let misses = 0;
  /** @type {Set<number>} Pages whose text could not be had. */
  const unread = new Set();
  let reading = false;
  /** @type {Set<number>} Pages that have changed since what is held of them. */
  const stale = new Set();
  /** @type {Set<string>} Parts that were read just now, as `page:at`. */
  const fresh = new Set();
  /** @type {"text" | "page"} */
  let side = "text";
  /** @type {View} */
  let view = asked.view;
  // Whether "One at a time" stays where the reading of the document ended.
  let rests = false;
  /** @type {Finding | null} The mark at hand. */
  let current = null;
  // The mark that a screen reader was told of, so that it is told once.
  let told = "";
  let letters = lettersOn();
  let unjudged = false;
  /** @type {{ page: number, element: string | undefined } | null} */
  let unreached = null;
  let listing = false;
  // The button that the app put the focus on after a change, so that Enter
  // leads on. Until the person takes the focus elsewhere, the arrows go on from
  // the place, as though it were still there.
  /** @type {Element | null} */
  let handedTo = null;
  // Where one was as it was let go of, and the page then on the screen.
  /** @type {{ spot: Spot, shown: number } | null} */
  let lastAt = null;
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
  // Where the line of the chosen row stands in a picture of the panel, in the
  // picture's own height.
  /** @type {WeakMap<Element, { top: number, height: number }>} */
  const pictureLines = new WeakMap();
  // What the panel is about, and the room it had when it was last placed.
  let panelOn = "";
  let placedIn = "";
  let share = 50;
  // The number of the last choice asked for, so that an older one is let go.
  let turn = 0;
  /** @type {HTMLElement | undefined} The pane the person is scrolling. */
  let leader;
  /** @type {Frame | undefined} The page last jumped to: its text is held at the
   *   top while what is around it fills, until the person moves. */
  let jumped;
  // Whether the line at hand is kept in sight as what is around it changes: from when
  // it is shown until the person scrolls away from it, or goes to a page.
  let kept = false;
  // Where the app itself left the text, and a table's own frame in it, scrolled to.
  /** @type {WeakMap<Element, number>} */
  const placed = new WeakMap();
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let again;
  /** @type {EngineAt | undefined} The engine of this start of the app. */
  let engine;
  let ribbonAsked = false;
  /** @type {IntersectionObserver[]} */
  let watches = [];
  /** @type {ResizeObserver | undefined} */
  let sizes;
  /** @type {ResizeObserver | undefined} */
  let panes;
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

  // One picture saved or copied: what is being made of it, and what is said at it.
  const ofPictures = pictureTaking({
    key,
    send,
    id,
    // As all that an answer changes: not under a press, which it would move.
    redraw: afterPress(() => {
      if (leaving.signal.aborted) return;
      for (const frame of frames) if (frame.textFilled) drawText(frame);
      drawOne();
    }, leaving.signal),
  });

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
      // An answer that arrives under a press waits for its end.
      redraw: afterPress(() => redrawAll(), leaving.signal),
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
      ended: () => lost !== null && forgets(),
      stay: () => {
        turn += 1;
      },
      going: () => going,
      reopen,
    },
  });

  // The move under way, until the window is there: what a key asks for meanwhile
  // is meant for where it goes. Each resolves to whether it got there.
  /** @type {Promise<boolean> | null} */
  let going = null;

  /** @param {Promise<boolean>} move */
  function under(move) {
    going = move;
    const over = () => {
      if (going === move) going = null;
    };
    void move.then(over, over);
    return move;
  }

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
    if (held) {
      const found = findingsOf(held.page)?.find((one) => one.id === held.id);
      // A mark of what was read that the check of a change took away is let go:
      // nothing is left to say of it.
      const taken =
        !found && data.get(held.page)?.findings.some((one) => one.id === held.id);
      current = taken ? null : (found ?? held);
    }
    refresh();
    for (const frame of frames) {
      if (data.has(frame.number)) label(frame);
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
      handedTo = next;
      // Where the browser would scroll to is not the same in each: the panel is
      // placed here.
      next.focus({ preventScroll: view === "side" });
      // What was changed stays in sight beside the way on.
      const changed = view === "side" ? textNode() : null;
      changed?.scrollIntoView({ block: "nearest", inline: "nearest" });
      placedHere();
      bringCell();
      placePanel();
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
    bringCell();
    placePanel();
  }

  /** Scroll the chosen cell's table sideways, so that what it now holds is seen.
   * What is above and below stays where it is. */
  function bringCell() {
    const cell =
      view === "one"
        ? /** @type {HTMLElement | null} */ (
            one(".stage").querySelector('.reading [aria-current="true"][data-column]')
          )
        : textNode();
    if (cell?.matches("td, th")) bringWithin(cell);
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

  // --- A reading, as it goes ---

  const follower = followReading({
    key,
    send,
    id,
    shown: () => shown,
    changed: followed,
    failed: (kind) => {
      if (kind === "no_key") sayLost("no_key");
      else if (kind === "gone") trouble();
      else location.hash = ""; // Deleted from elsewhere.
    },
  });

  const own = documentActs({
    key,
    send,
    id,
    name: () => shown?.name ?? "",
    changed: () => follower.now(),
    removed: () => {
      location.hash = "";
    },
    draw: () => {
      // The masthead says it of a whole reading, where no panel does.
      if (shown) draw();
      drawDock();
      drawOne();
    },
    settled: () => fixes.settled(),
    anew: () => {
      keptOf = undefined;
      ofPictures.forget();
      fixes.reset();
      letGo();
    },
    reading: () => shown?.reading,
    forget: () => fixes.forget(),
  });

  // --- The language ---

  // Whether the list is open, or a choice is on its way.
  /** @type {import("./language/model.js").Chosen | undefined} Chosen for this document,
   * and on its way. */
  let wanted;
  let held = false;
  let applying = false;
  // Whether the question was answered and what came of it is not yet said.
  let answering = false;
  // Why the last choice was not kept.
  let unnamed = "";

  /**
   * Name the document's language: `chosen`, or else what is chosen from the list.
   * What is typed is kept first, so that nothing of it is lost as the marks
   * change.
   *
   * @param {import("./language/model.js").Chosen} [chosen]
   */
  async function nameLanguage(chosen, fromQuestion = false) {
    if (!shown?.language) return;
    fixes.unwish();
    const picked = chosen ?? (await chooseHereLanguage(shown));
    if (!picked || leaving.signal.aborted) return;
    // Said as waiting while what was typed is on its way to the disk.
    held = fixes.holding();
    wanted = picked;
    answering ||= fromQuestion;
    if (held) drawNow();
    // One change at a time: the one under way takes the last that was chosen.
    if (applying) return;
    applying = true;
    try {
      while (wanted) {
        const found = await fixes.settled();
        if (leaving.signal.aborted) return;
        if (
          found.unsaved &&
          !(await confirm({
            head: "Change the language?",
            text: "Not all of what you typed is saved yet. It is held in this tab until it is.",
            action: "Change it anyway",
            keep: "Not yet",
            signal: leaving.signal,
          }))
        )
          break;
        if (leaving.signal.aborted) return;
        /** @type {import("./language/model.js").Chosen} */
        const next = wanted;
        const path = `${documentPath(id)}/language`;
        const answer = await act(key, send, "PUT", path, next);
        if (leaving.signal.aborted) return;
        unnamed = answer.kind === "ok" ? "" : (whyNot(answer) ?? "");
        if (answer.kind === "ok") fixes.named();
        if (wanted === next) wanted = undefined;
      }
    } finally {
      wanted = undefined;
      applying = false;
    }
    drawNow();
    follower.now();
  }

  /** The frame, the panel and the one mark, as they stand. */
  function drawNow() {
    draw();
    drawDock();
    drawOne();
  }

  /** The question was answered, or closed, and it is gone from the page: the
   * keyboard goes to the panel's headline, and what it says now is said once. */
  function answered() {
    if (!answering || !shown || shown.asks || shown.caution?.counting) return;
    answering = false;
    const panel = container.querySelector(view === "one" ? ".one-view" : ".dock");
    if (!panel) return;
    toHeadline(panel);
    const head = panel.querySelector("h2")?.textContent?.trim();
    if (head) say(head);
  }

  /** @param {DocumentShape} opened */
  async function chooseHereLanguage(opened) {
    if (!(await language.load())) {
      unnamed = "The app does not answer.";
      draw();
      return null;
    }
    const { code, several } = opened.language ?? {};
    return chooseLanguage({
      languages: language.languages,
      current: wanted ?? (several ? { several } : code ? { language: code } : {}),
      signal: leaving.signal,
      last: language.last?.language,
      offered: opened.asks?.languages,
      text: "Which language is this document in? Parts that came back in other letters are then marked. It is not read again.",
    });
  }

  /** The line of the language, for the panels. */
  const languageNow = () => {
    const line = namedNow();
    return line ? languageLine(line, () => void nameLanguage()) : undefined;
  };

  /** What is named: the one chosen, while it waits to be the document's.
   * @returns {import("./types.js").NamedLanguage | undefined} */
  const namedNow = () =>
    wanted && held
      ? { ...lineOf(wanted, language.languages), waiting: true }
      : shown?.language;

  /** Whether no reading of the document is under way. */
  const ended = () => Boolean(shown && !live(shown.state));

  /** A page whose picture is not asked for: nothing of it has been looked at,
   * in this reading or the one before. @param {number} number */
  const waits = (number) =>
    Boolean(shown && live(shown.state)) &&
    shown?.pages[number - 1]?.state === "waiting" &&
    !data.get(number)?.elements.length;

  /** Hold on to the word that the file was given again.
   * @param {DocumentShape} next */
  function noteKept(next) {
    // What is read anew is not what was kept, though it may read to the letter.
    if (live(next.state)) keptOf = undefined;
    if (!next.given_again) return;
    keptOf = next.reading;
    againClosed = false;
  }

  /** The document as the app has it now. @param {DocumentShape} next */
  function followed(next) {
    const before = shown;
    if (!before) return;
    stillThere([id]);
    // What was changed is of the reading that this one replaces. Before anything
    // is let go: nothing more of it is saved.
    if (live(next.state) && !live(before.state)) fixes.reset();
    if (live(next.state) || next.reading !== before.reading) ofPictures.forget();
    shown = next;
    noteKept(next);
    const said = readingAnnouncement(before, next);
    if (said) say(said);
    if (next.state === "waiting") own.whoIsRead();
    const changed = new Set(next.changed);
    for (const number of changed) {
      if (data.has(number) || loading.has(number)) stale.add(number);
      unread.delete(number);
    }
    for (const frame of frames) {
      const state = next.pages[frame.number - 1].state;
      const was = before.pages[frame.number - 1].state;
      if (state === was && live(next.state) === live(before.state)) continue;
      label(frame);
      if (frame.paperFilled) drawPaper(frame);
      if (frame.textFilled) drawText(frame);
      if (frame.thumbFilled) drawThumb(frame);
    }
    draw();
    drawDock();
    answered();
    // What was at hand is of the reading before, which this one replaces.
    if (live(next.state) && !live(before.state)) letGo();
    // "One at a time" showed no mark while it was read, and does not go to one by
    // itself: how the reading ended stays, with the way to the marks.
    if (view === "one" && !current && !live(next.state)) rests = true;
    readAhead();
    for (const number of changed) {
      const frame = frames[number - 1];
      if (frame.paperFilled || frame.textFilled) ensure(number);
    }
    // Nothing is corrected while it is read: what is kept is fetched at its end.
    if (live(next.state)) return;
    if (!fixes.loaded()) fixes.load();
    else if (changed.size) fixes.check();
  }

  /** Whether a part was not read, with nothing that a person typed standing in
   * its place. @param {import("./types.js").Element} element */
  const isUnreadPart = (element) =>
    element.status === "failed" && !fixes.changes(element)?.blocks.has(1);

  /** What a small page is called. @param {Frame} frame */
  function label(frame) {
    const state = shown?.pages[frame.number - 1]?.state ?? "done";
    // What was answered needs no look.
    const found = places(findingsOf(frame.number) ?? []).filter(
      (one) => !("state" in one) && !one.whole_document,
    );
    const failed = data.get(frame.number)?.elements.some(isUnreadPart);
    let words = state === "done" && failed ? ", not all read" : PAGE_WORDS[state];
    if (shown?.pages[frame.number - 1]?.in_part) words = ", partly read";
    // Of a page that was read to its end, what was marked says all of it.
    else if (state === "done" && found.length) {
      const unread = found.filter((one) => kindOf(one) === "failed").length;
      words = `, ${needing(found.length, unread)}`;
    }
    frame.thumb.setAttribute("aria-label", `Page ${frame.number}${words}`);
  }

  /** Note the parts that have been read since what was held of their page.
   * @param {PageShape | undefined} before @param {PageShape} after */
  function noteFresh(before, after) {
    if (!before || !shown || !live(shown.state)) return;
    after.elements.forEach((element, at) => {
      if (element.status === "waiting") return;
      if ((before.elements[at]?.status ?? "waiting") !== "waiting") return;
      const part = `${after.number}:${at}`;
      fresh.add(part);
      setTimeout(() => fresh.delete(part), NEW_FOR);
    });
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
    // What the check found on the corrected figures is stepped through as well.
    const counts = shown && fixes.places(shown.findings);
    // While it is read no page has a mark yet: the parts that have failed are
    // counted, and there is nothing to step to or to list.
    if (!counts || (shown && live(shown.state))) return 0;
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
    if (element && isUnreadPart(element)) found.push("failed");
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
    // One about the whole document is listed on the first page, which wears no
    // sign for it.
    const found = (marksOn(number)?.page ?? [])
      .filter((mark) => !mark.finding.whole_document)
      .map((mark) => kindOf(mark.finding));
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
    const whole = marks.find(
      ({ target }) =>
        target.level === "part" ||
        (target.level === "block" && target.block === cell.block),
    );
    // A row that a person added has the number of the row it is before, and none
    // of that row's marks.
    if (cell.added !== undefined) return whole?.finding ?? null;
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
      goToPart,
      unreached,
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
      nameLanguage: shown?.language ? () => void nameLanguage() : undefined,
      showKeys: () => {
        const dialog = /** @type {HTMLDialogElement} */ (one("dialog.keys"));
        if (!dialog.open) dialog.showModal();
      },
      download: () => void download(),
    };
  }

  // What brings all of the document before it is printed.
  const sheets = paper({
    count: () => frames.length,
    page: async (number) => {
      const read = await ensure(number);
      return Boolean(read) && !unread.has(number) && !stale.has(number);
    },
    lost: () => lost !== null,
    unshown: () => !fixes.shown(),
    fresh: async () => {
      // Another window may have read it again, or saved a change.
      await follower.now();
      if (!ended()) return "It is being read again, so nothing was printed.";
      const why = await fixes.current();
      if (why) return why;
      // Every page is asked for anew, with what is now found on it.
      for (const frame of frames) stale.add(frame.number);
      return "";
    },
    stamp: () => fixes.stamp(),
    hold: () => {
      holding = true;
      pictures.keepAll(true);
      for (const frame of frames) {
        settle(frame);
        drawFigures(frame);
      }
    },
    release: () => {
      holding = false;
      pictures.keepAll(false);
      if (!leaving.signal.aborted) for (const frame of frames) settle(frame);
    },
    unpictured: () =>
      frames.find(
        (frame) =>
          unpictured(frame) && data.get(frame.number)?.elements.some(isPicture),
      )?.number,
    texts: () => one(".texts"),
    at: ({ page, element, block, row, column, added }) => {
      const read = page === undefined ? undefined : data.get(page);
      const at = read?.elements.findIndex((one) => one.id === element) ?? -1;
      const part = one(".texts").querySelector(
        `.part[data-page="${page}"][data-at="${at}"]`,
      );
      // Where it is about no cell, its number stands after the part's last words.
      if (!part || block === undefined)
        return (
          [...(part?.querySelectorAll(".part-failed > *, .block > *") ?? [])].at(-1) ??
          part
        );
      if (column !== undefined && (row !== undefined || added !== undefined))
        return cellNode(part, { block, row: row ?? 0, column, added }) ?? part;
      return (
        (row === undefined ? null : rowNode(part, { block, row })?.cells[0]) ?? part
      );
    },
    retitle: () => {
      if (!leaving.signal.aborted) titled();
    },
  });

  // The screen is on its way, so that a second press opens no other.
  let taking = false;

  /** Open the files of the document. What is typed or on its way is saved first;
   * what still is not is said there. */
  async function download() {
    if (taking || document.querySelector("dialog.take")) return;
    // A field that a key still waits for would open behind the screen.
    fixes.unwish();
    taking = true;
    try {
      await fixes.settled();
    } finally {
      taking = false;
    }
    if (leaving.signal.aborted || !shown) return;
    openDownloads({
      key,
      send,
      id,
      name: shown.name,
      unsaved: () => fixes.unsaved(),
      print: sheets.print,
      left: leaving.signal,
    });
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
    const stood = location.hash;
    addressing = setTimeout(() => {
      // Another address since is one that a person has just asked for, by V, a link or
      // a file: the page is not told of it yet, and written over it would be lost.
      if (leaving.signal.aborted || location.hash !== stood) return;
      // Going back brings an older address for the same mark, so what stands there
      // is what is compared.
      if (href(view) === stood) return;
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
    // At once, as the app says it once and more may be asked for below.
    if (found.kind === "ok") noteKept(found.value);
    // It may only have been slow to answer.
    if (found.kind === "gone") again = setTimeout(load, LOOK_AGAIN);
    if (found.kind !== "ok") {
      cover(
        found.kind === "missing"
          ? html`<h1>Not here.</h1>
              <p class="lead">The app holds no such document. It may have been started again with another.</p>`
          : html`<h1>Stopped.</h1>
              <p class="lead">The app does not answer. ${
                notSaved().length && forgets()
                  ? NOT_TO_BE_SAVED
                  : notSaved().length
                    ? html`What you changed is not saved yet, and is only in this tab.
                      Start the app again with <code>${sameAgain()}</code> and paste
                      the address it prints into this tab.`
                    : html`Run ${appCommand()} again, and open the address it prints.`
              }</p>`,
      );
      return;
    }
    // Where pictures go is said before anything can be pressed that sends one.
    // The engine itself is not asked: looking at a document starts no machine.
    if (!engine) {
      const where = await ask(key, send, "/api/engine");
      if (leaving.signal.aborted) return;
      if (where.kind !== "ok") {
        again = setTimeout(load, LOOK_AGAIN);
        return;
      }
      engine = /** @type {EngineAt} */ (where.value);
    }
    stillThere([id]);
    shown = found.value;
    titled();
    draw();
    // For the question, whose buttons are the names of languages.
    if (shown.language) {
      language.load().then((got) => {
        if (got && !leaving.signal.aborted && shown?.asks) draw();
      });
    }
    if (shown.state === "opening") again = setTimeout(load, STILL_OPENING);
    else if (!refused(shown)) {
      begin();
      // Said here too, as nothing has changed that would say it.
      if (shown.engine_starting) say(startingWords);
      if (shown.state === "waiting") own.whoIsRead();
      follower.later();
    }
  }

  /** A document there is nothing of to look at: it was not opened.
   * @param {DocumentShape} opened */
  const refused = (opened) =>
    opened.state === "failed" &&
    (opened.source !== "library" || opened.pages.length === 0);

  function titled() {
    if (!shown) return;
    const words = view === "one" ? "one at a time" : "page beside text";
    document.title = `${cutText(named(shown.name), 200).text}, ${words}`;
  }

  // --- The frame of the desk ---

  /** Put the keyboard on the panel's headline. @param {Element} [dock] */
  function toHeadline(dock) {
    const head = dock?.querySelector("h2");
    head?.setAttribute("tabindex", "-1");
    head?.focus({ preventScroll: true });
  }

  function draw() {
    if (!shown) return;
    if (shown.state === "opening") {
      cover(html`<h1>Opening.</h1>
        <p class="lead" role="status">Opening <bdi>${marked(shown.name)}</bdi>. Its pages appear here as soon as they are counted.</p>`);
      return;
    }
    if (refused(shown) && shown.error) {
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
    // Asked before it is drawn: a button that is gone is in no masthead.
    const held = document.activeElement?.closest(".masthead")
      ? document.activeElement
      : null;
    render(desk(shown), container);
    drawOne();
    // The long lists draw what is near their sight: once drawn, they are looked at.
    if (lists.look(container)) {
      render(desk(shown), container);
      drawOne();
    }
    // A button of the masthead that was pressed may be gone, as Stop is once the
    // reading has stopped.
    if (held && !held.isConnected) {
      const panel = container.querySelector(view === "one" ? ".one-view" : ".dock");
      toHeadline(panel ?? undefined);
    }
    keepAddress();
  }

  // The app says once that the file was given again: this view holds on to it, of
  // the reading that it was said of, until it is closed.
  let againClosed = false;
  /** @type {string | undefined} */
  let keptOf;

  /** That the file was given again and this is the reading kept of it.
   * @param {DocumentShape} opened */
  const keptLine = (opened) => html`<div class="again" role="status">
    <p>This file was read before: this is the reading that was kept.</p>
    <button class="button" type="button" @click=${() => own.acts.read(opened)}>
      Read it again</button>
    <button class="button plain icon" type="button" aria-label="Close"
      @click=${() => {
        againClosed = true;
        draw();
      }}>${icon("close")}</button>
    ${own.said.notice ? html`<p role="alert">${own.said.notice}</p>` : nothing}
  </div>`;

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
    // A picture is cut from the document's own file, of which a sample has none.
    // Where there is one, the buttons at a picture have their room from the
    // start, so that nothing moves as the reading ends and they can be pressed.
    const room = opened.source !== "recording";
    return html`<div class="app" data-view=${side} data-mode=${view}
      ?data-room=${room} ?data-takes=${room && offerable(opened)}>
      <header class="masthead">
        <a class="button plain icon" href="#" aria-label="Documents" title="Documents">${icon("back")}</a>
        <div class="name">
          <h1 dir="auto">${marked(opened.name)}</h1>
          <span class="quiet">${about.filter(Boolean).join(", ")}</span>
        </div>
        <div class="place" data-place="remote">${place("remote", { document: opened, engine }, given)}</div>
        <div class="place" data-place="views">${place("views", opened, given)}</div>
        ${lost ? html`<p class="lost" role="alert">${saidLost()}</p>` : nothing}
        ${keptOf === opened.reading && keptOf && !againClosed ? keptLine(opened) : nothing}
        ${unnamed ? html`<p class="lost" role="alert">${unnamed}</p>` : nothing}
        ${fixes.trouble()}
        <div class="rest">
          ${fixes.saving()}
          <div class="place" data-place="progress">${place(
            "progress",
            // Side by side the panel has its own button to stop, but beside a
            // chosen part; "One at a time" has none.
            {
              document: opened,
              chosen: chosen !== null || view === "one",
              stop: own.acts.stop,
            },
            given,
          )}</div>
          <div class="place" data-place="found">${place("found", opened, given)}</div>
          <div class="place" data-place="search">${place("search", opened, given)}</div>
          <div class="place" data-place="downloads">${place("downloads", opened, given)}</div>
          <div class="place" data-place="keys">${place("keys", opened, given)}</div>
          ${themeButton(refresh)}
          ${aboutDocument({
            named: namedNow(),
            name: () => void nameLanguage(),
            document: readHere(opened) ? opened : undefined,
            acts: own.acts,
            // Said once: the panel says it where it has the same buttons.
            notice: actsBelow() ? undefined : own.said.notice,
            doing: actsBelow() ? undefined : own.said.doing,
            narrow: html`${themeLine(refresh)}
              <button class="button plain narrow-act" type="button"
                @click=${given.showKeys}>${icon("keys")} Keys</button>`,
          })}
        </div>
      </header>
      ${
        opened.asks && !live(opened.state)
          ? question({
              asks: opened.asks,
              languages: language.languages,
              choose: (chosen) => void nameLanguage(chosen, true),
              other: () => void nameLanguage(undefined, true),
            })
          : nothing
      }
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

  /** Which of its page's pictures a part is, from 1.
   * @param {import("./types.js").Element} element */
  function pictureNumber(element) {
    const all = data.get(current?.page ?? 0)?.elements.filter(isPicture) ?? [];
    return all.indexOf(element) + 1;
  }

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
      picture: element && isPicture(element) ? pictureNumber(element) : undefined,
      taking: element ? ofPictures.of(element.id) : undefined,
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
      reading: readingNow(),
      after: actsNow(),
      language: languageNow(),
      start,
      rests: rests || shown?.state !== "finished",
    };
  }

  /** The panel of the reading, where the document is not read to its end. */
  const readingNow = () =>
    shown ? readingPanel({ document: shown, ...own.said, acts: own.acts }) : undefined;

  /** Whether a document was read here to its end. @param {DocumentShape} opened */
  const readHere = (opened) =>
    opened.source === "library" && opened.state === "finished";

  /** What can be done with a whole document of the library is behind the dots above
   * both views, and at the foot of what is said of the document too, where nothing in
   * it is at hand. */
  const actsNow = () =>
    shown && readHere(shown)
      ? finishedActs(shown, own.acts, own.said.notice, own.said.doing)
      : undefined;

  const actsBelow = () => Boolean(actsNow()) && !current && (view === "one" || !chosen);

  function drawOne() {
    const root = /** @type {HTMLElement | null} */ (
      container.querySelector(".one-view")
    );
    if (!root || !shown) return;
    const before = shownOne;
    const open = view === "one" && frames.length > 0;
    const given = open ? oneTold() : undefined;
    render(given ? oneView(given) : nothing, root);
    // As below the text: the page's policy refuses a style in the markup.
    const done = /** @type {HTMLElement | null} */ (root.querySelector(".bar .done"));
    done?.style.setProperty("width", `${Number(done.dataset.share) * 100}%`);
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
    bringMarked(root, current.id);
  }

  // The mark that each table's frame was last scrolled for, so that what a person
  // scrolls to stays.
  /** @type {WeakMap<Element, string>} */
  const broughtFor = new WeakMap();

  /** Bring the marked cell of a wide table into sight, once for each mark.
   * @param {HTMLElement} root @param {string} mark */
  function bringMarked(root, mark) {
    const cell = /** @type {HTMLElement | null} */ (root.querySelector(MARKED_CELL));
    const frame = cell?.closest(".frame");
    if (!cell || !frame || broughtFor.get(frame) === mark) return;
    broughtFor.set(frame, mark);
    bringWithin(cell);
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

  /** What is said of an app that no longer answers. A start of the app has a
   * key of its own, so this page does not go on by itself; what is not saved is
   * only in this tab, and is saved once the new address is opened in it. */
  function saidLost() {
    const unsaved = fixes.unsaved();
    if (forgets()) return forgotten(lost === "no_key", unsaved);
    if (lost === "no_key") {
      return unsaved
        ? "The app was started again, and this page's key is from before. What you changed is not saved yet, and is only in this tab: paste the address that the app printed into this tab."
        : "The app was started again, and this page's key is from before. Open the address it printed; what you see here is all this page can show.";
    }
    // The server wrote a document that it was given into the command.
    const command = appCommand();
    return unsaved
      ? html`The app has stopped. What you changed is not saved yet, and is only in this
          tab. To save it, start the app again in a terminal with
          <code>${sameAgain(command)}</code> and paste the address it prints into this
          tab.`
      : html`The app has stopped; what you see is kept. To go on, start it again in a
          terminal with <code>${command}</code> and open the address it prints.`;
  }

  // --- When a call fails ---

  /** A call failed: see whether the app is there, at once the first time. */
  function trouble() {
    if (looking !== undefined || lost || leaving.signal.aborted) return;
    looking = setTimeout(look, misses ? Math.min(8000, 1000 * 2 ** misses) : 0);
  }

  async function look() {
    const found = await ask(key, send, "/api/engine");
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
    follower.now();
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
      thumb.addEventListener("click", () => goToPage(number), listen);
      thumb.setAttribute(
        "aria-label",
        `Page ${number}${PAGE_WORDS[shown?.pages[number - 1]?.state ?? "done"]}`,
      );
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
          (event) => {
            leader = pane;
            jumped = undefined;
            if (scrolls(event)) kept = false;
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
    // A long wide table scrolls in its own frame, within the text.
    one(".texts").addEventListener(
      "scroll",
      (event) => {
        const { target, currentTarget } = event;
        if (kept) lookedAway(/** @type {Element} */ (target));
        if (target !== currentTarget) ribbon();
      },
      { ...listen, capture: true, passive: true },
    );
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
    // The panel grows as its pictures come and as more is said in it, and takes its
    // room from the text: the line at hand stays above it.
    let high = one(".textpane").clientHeight;
    panes = new ResizeObserver(([{ target }]) => {
      const was = high;
      high = target.clientHeight;
      if (high >= was) return;
      keepLine();
      ribbon();
    });
    panes.observe(one(".textpane"));
    document.addEventListener("keydown", keys, listen);
    container.addEventListener(
      "take-picture",
      (event) => ofPictures.take(/** @type {CustomEvent} */ (event).detail),
      listen,
    );
    document.addEventListener("focusin", uncover, listen);
    window.addEventListener("beforeprint", () => forPaper(true), listen);
    window.addEventListener("afterprint", () => forPaper(false), listen);
    document.addEventListener(
      "focusin",
      (event) => {
        if (event.target !== handedTo) handedTo = null;
      },
      listen,
    );
    document.addEventListener(
      "pointerdown",
      () => {
        handedTo = null;
      },
      { ...listen, capture: true },
    );
    container.addEventListener("scroll", listScrolled, {
      ...listen,
      capture: true,
      passive: true,
    });
    darkSystem.addEventListener("change", draw, listen);
    drawDock();
    markShown();
    readAhead();
    // Nothing is corrected while it is read.
    if (!live(shown.state)) fixes.load();
    // The browser asks before what is not saved is lost.
    window.addEventListener(
      "beforeunload",
      (event) => {
        if (fixes.atRisk()) event.preventDefault();
      },
      listen,
    );
    arrive(asked.at);
  }

  /** Go to the mark the address names, or, one at a time, to the first.
   * @param {string | null} at */
  function arrive(at) {
    return under(arriving(at));
  }

  /** @param {string | null} at */
  async function arriving(at) {
    const mine = turn;
    const named = /^(\d{1,6})\.(\d{1,6})$/.exec(at ?? "");
    const number = Number(named?.[1]);
    if (named && number >= 1 && number <= frames.length) {
      const read = await ensure(number);
      // A place that was chosen meanwhile is not left for the one of the address.
      if (!read || mine !== turn) return false;
      const found = read.findings[Number(named[2]) - 1];
      if (found && !current) return toMark(found, "step");
    }
    if (view === "one" && !current) return stepping(1, 1);
    return true;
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
  // chosen, and all their texts are there while they are printed. `settle` alone fills and empties them. Whatever scrolls a pane is
  // told by the observers, and whatever changes the choice tells it here.

  /** @param {Frame} frame */
  function settle(frame) {
    const held = (chosen?.page ?? current?.page) === frame.number;
    const paper = held || frame.paperNear;
    const text = held || frame.textNear || printing || holding;
    if (paper && !frame.paperFilled) drawPaper(frame);
    else if (!paper && frame.paperFilled) emptyPaper(frame);
    if (text && !frame.textFilled) drawText(frame);
    else if (!text && frame.textFilled) emptyText(frame);
    if (paper || text) ensure(frame.number);
  }

  /** For paper every page's text is there, near the pane or not. @param {boolean} now */
  function forPaper(now) {
    printing = now;
    for (const frame of frames) settle(frame);
    // Paper cannot scroll: what is wider than it is made to fit.
    if (now) fitForPaper(one(".texts"));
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
    const read = data.get(frame.number);
    const found = places(findingsOf(frame.number) ?? [])
      .filter((one) => !one.whole_document)
      .map(kindOf);
    // Of one that is being read, the parts that failed are not yet marked.
    if (read?.elements.some(isUnreadPart)) found.push("failed");
    const kinds = KINDS.filter((kind) => found.includes(kind)).slice(0, 3);
    // A page the reading did not get to the end of.
    const page = shown?.pages[frame.number - 1];
    const unread = page?.state === "failed" || Boolean(page?.in_part);
    render(
      html`<span class="sheet"><img alt="" hidden /></span><span class="signs"
        aria-hidden="true">${kinds.map(sign)}${
          unread ? html`<span class="ended">${icon("minus")}</span>` : nothing
        }</span><span class="number">${frame.number}</span>`,
      frame.thumb,
    );
    frame.thumb.toggleAttribute("data-unread", unread);
    frame.thumbFilled = true;
    const sheet = /** @type {HTMLElement} */ (frame.thumb.querySelector(".sheet"));
    sheet.style.setProperty("aspect-ratio", `${frame.width} / ${frame.height}`);
    const image = /** @type {HTMLImageElement} */ (sheet.firstElementChild);
    if (problem || waits(frame.number)) {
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
    if (number < 1 || number > frames.length) return Promise.resolve(found);
    let coming = loading.get(number);
    // One that is on its way is waited for: what is held of it is old.
    if (found && !coming && !stale.has(number)) return Promise.resolve(found);
    if (!coming) {
      stale.delete(number);
      coming = ask(key, send, `${documentPath(id)}/pages/${number}`).then((answer) => {
        loading.delete(number);
        if (leaving.signal.aborted) return undefined;
        if (answer.kind !== "ok") {
          unread.add(number);
          // What is held is still shown, and is asked for again.
          if (found) stale.add(number);
          trouble();
          return found;
        }
        unread.delete(number);
        const read = /** @type {PageShape} */ (answer.value);
        noteFresh(found, read);
        data.set(number, read);
        arrived(number, Boolean(found));
        // It may have changed again while it was on its way.
        return stale.has(number) ? ensure(number) : read;
      });
      loading.set(number, coming);
    }
    return coming;
  }

  /** Every page's text, in order, so that the strip and the keys know them all. */
  async function readAhead() {
    if (reading) return;
    reading = true;
    const wanting = () =>
      frames.find(
        ({ number }) =>
          !unread.has(number) &&
          !loading.has(number) &&
          (!data.has(number) || stale.has(number)),
      );
    const take = async () => {
      for (let frame = wanting(); frame; frame = wanting()) {
        if (lost || leaving.signal.aborted) return;
        await ensure(frame.number);
      }
    };
    await Promise.all([take(), take()]);
    reading = false;
  }

  /** @param {number} number
   * @param {boolean} anew Whether it takes the place of what was held of it. */
  function arrived(number, anew) {
    const frame = frames[number - 1];
    // A reading that ended before the page asked about it left no live state to
    // tell of it: a mark that its page no longer has is let go.
    const gone =
      current?.page === number &&
      !data.get(number)?.findings.some((one) => one.id === current?.id);
    if (gone) letGo();
    if (frame.textFilled) drawText(frame);
    if (frame.paperFilled) drawPaper(frame);
    label(frame);
    if (frame.thumbFilled) drawThumb(frame);
    // The part that is chosen may have been read.
    // What a person changed or answered is counted off the marks of the pages
    // held: with another page in place of one, what is said of the whole is too.
    const counted = anew && fixes.entries().length > 0;
    if (listing || current || view === "one" || counted) refreshSoon();
    else if (chosen?.page === number) drawDock();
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
    // What a picture for paper waits on: that it is there, or that it failed.
    delete image.dataset.failed;
    pictures.show(image, asked, (url, why) => {
      if (why) image.dataset.failed = why;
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
    // A blank sheet until the page has been looked at.
    const bare = !unpictured(frame) && waits(number);
    const read = unpictured(frame) || bare ? undefined : data.get(number);
    const before = frame.paper.querySelector("img");
    if (before && (unpictured(frame) || bare)) pictures.release(before);
    render(
      html`${
        unpictured(frame)
          ? blank(frame)
          : bare
            ? nothing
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
              ended: ended(),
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
              ended(),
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

  // A write to where a pane is scrolled, even one that moves nothing, ends a
  // scroll that the person's hand began and that is still gliding. So a pane is
  // written to, as things are drawn, only where something is to move.

  /** Put the text of a page at the top of its pane. @param {Frame} frame */
  function toTop(frame) {
    const pane = one(".texts");
    // As far as it goes: near the end of the document it cannot be at the top.
    const most = pane.scrollHeight - pane.clientHeight;
    const top = Math.max(0, Math.min(most, frame.text.offsetTop - 8));
    if (Math.abs(pane.scrollTop - top) >= 1) pane.scrollTop = top;
  }

  /**
   * Change what a section of the text holds without moving what is on the screen:
   * what is first in sight stays where it is, as does what was jumped to, and the
   * line at hand stays whole.
   *
   * @param {() => void} change
   */
  function steady(change) {
    const pane = one(".texts");
    // Before the browser has told of a scroll, and before anything is moved here.
    if (kept) {
      const frame = lineAtHand().cell?.closest(".frame");
      for (const scrolled of [frame, pane]) if (scrolled) lookedAway(scrolled);
    }
    const top = pane.getBoundingClientRect().top;
    // At the very top nothing is above what is seen.
    const anchor = pane.scrollTop
      ? [...pane.querySelectorAll(".folio, .part")].find(
          (node) => node.getBoundingClientRect().bottom > top + 1,
        )
      : undefined;
    const was = anchor?.getBoundingClientRect().top ?? 0;
    change();
    // Near the end of the document it could not be at the top until it, or what
    // is after it, had filled.
    if (jumped) toTop(jumped);
    else if (anchor?.isConnected) {
      const moved = anchor.getBoundingClientRect().top - was;
      if (Math.abs(moved) >= 0.5) pane.scrollTop += moved;
    }
    placedHere();
    // A long and wide table may have got a frame of its own, which cuts the line off.
    keepLine();
  }

  /** @param {Frame} frame */
  function drawText(frame) {
    const number = frame.number;
    steady(() => {
      render(
        pageText(number, frames.length, fixes.page(data.get(number)), {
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
          state: shown?.pages[number - 1]?.state,
          live: Boolean(shown && live(shown.state)),
          inPart: shown?.pages[number - 1]?.in_part,
          fresh: (at) => fresh.has(`${number}:${at}`),
          stale: stale.has(number) || loading.has(number),
          cell: (at) => (same(chosen, { page: number, at }) && chosen?.cell) || null,
          chooseCell: (at, cell, from) =>
            choose(number, at, from === "key" ? "key" : "text", cell),
          enter: (at) => enterTable(number, at),
          // Escape while something is typed leaves what is typed, and not the cell.
          leave: (at) => (fixes.typing() ? fixes.leave() : choose(number, at, "key")),
          pictured: !unpictured(frame),
          taking: (element) => ofPictures.of(element),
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
      steady(() => {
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
      // Where the text is not on screen, as one mark at a time, a picture for
      // paper is still cut as wide as it is shown.
      const shownAt = crop.clientWidth || (holding ? shownWidth(box, frame) : 1);
      wide = Math.max(wide, pictureWidth(shownAt, box[2] - box[0], devicePixelRatio));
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
  function choose(number, at, from, cell, within) {
    return under(toPlace(number, at, from, cell, within));
  }

  /** @param {number} number @param {number} at
   * @param {"page" | "text" | "key"} from @param {Cell} [cell]
   * @param {Partial<Spot>} [within] */
  async function toPlace(number, at, from, cell, within = {}) {
    // To look at the page while typing is part of typing.
    if (fixes.typingAt(number, at) && from === "page") return true;
    fixes.settle();
    const mine = ++turn;
    if (!data.has(number)) await ensure(number);
    if (mine !== turn || leaving.signal.aborted || !elementAt({ page: number, at }))
      return false;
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
    return true;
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
  function goTo(finding, from) {
    return under(toMark(finding, from));
  }

  /** @param {Finding} finding @param {"page" | "text" | "key" | "step"} from */
  async function toMark(finding, from) {
    const number = finding.page;
    if (number < 1 || number > frames.length) return true;
    fixes.settle();
    const mine = ++turn;
    // As it is now: a page that has changed since it was held is asked for.
    const read = await ensure(number);
    if (mine !== turn || leaving.signal.aborted || !read) return false;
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
    return true;
  }

  /** To a part, marked or not, chosen as from the text.
   * @param {number} number @param {string | undefined} element */
  function goToPart(number, element) {
    return under(toPart(number, element));
  }

  /** @param {number} number @param {string | undefined} element */
  async function toPart(number, element) {
    if (number < 1 || number > frames.length) return true;
    const read = await ensure(number);
    if (!read || leaving.signal.aborted) return false;
    const at = read.elements.findIndex((one) => one.id === element);
    // Of a very large page not all is drawn: the list stays, and says so there.
    unreached = at >= LIMITS.parts ? { page: number, element } : null;
    if (unreached) {
      refresh();
      return true;
    }
    listing = false;
    if (at >= 0) return toPlace(number, at, "key");
    refresh();
    goToPage(number);
    return true;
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
  function stepFrom(start, by) {
    return under(stepping(start, by));
  }

  /** @param {number} start @param {1 | -1} by */
  async function stepping(start, by) {
    if (!total()) return true;
    const mine = turn;
    let number = start;
    for (let gone = 0; gone <= frames.length; gone += 1) {
      // As it is now: a page that has changed since it was held is asked for.
      const read = fixes.page(await ensure(number));
      if (mine !== turn || leaving.signal.aborted || !read) return false;
      let found;
      if (gone === 0 && current?.page === number) {
        found = neighbour(read.findings, current.id, by, unjudged);
      } else if (gone === 0 && !current && chosen?.page === number) {
        const marks = marksOn(number)?.all ?? [];
        const row = (chosen.cell?.via ?? chosen.cell)?.row ?? 0;
        found = beyond(marks, chosen.at, row, by, unjudged)?.finding;
      } else found = neighbour(read.findings, null, by, unjudged);
      if (found) return toMark(found, "step");
      number = ((number - 1 + by + frames.length) % frames.length) + 1;
    }
    return true;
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
    listing = open && !(shown && live(shown.state));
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

  /** Let go of the mark, the part and the list of the marks. What is looked at
   * is not moved. */
  function letGo() {
    listing = false;
    rests = false;
    if (chosen || current) unchoose();
    else draw();
  }

  function unchoose() {
    fixes.settle();
    turn += 1;
    const left = chosen?.page ?? current?.page;
    if (chosen) lastAt = { spot: chosen, shown: pageShown() };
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
      // Also where the mark is the one that the table was last scrolled for.
      const marked = stage.querySelector(MARKED_CELL);
      if (marked) bringWithin(/** @type {HTMLElement} */ (marked));
      return;
    }
    kept = true;
    const number = chosen?.page ?? current?.page;
    if (number === undefined) return;
    const node = textNode();
    if (node) {
      // A frame that scrolls both ways is brought into the pane whole, with its
      // headings, and then the cell within it.
      const frame = node.matches("td, th") ? node.closest(".frame.tall") : null;
      bring(one(".texts"), /** @type {HTMLElement} */ (frame ?? node), 0.36);
      if (node.matches("td, th")) bringWithin(node);
      placedHere();
      keepLine();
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

  /**
   * Bring the whole of the line that is at hand clear of the panel and of the headings
   * over it: the one that is typed in, or else the marked one. No further than needed,
   * and of one that does not fit, its start. A part that is no line of a table is
   * brought only where it fits. Once the person scrolls, it is left where it is.
   */
  function keepLine() {
    if (!kept || view !== "side" || !(chosen || current)) return;
    const pane = one(".texts");
    const { cell, line } = lineAtHand();
    if (!cell || !line) return;
    downWithin(line);
    const room = pane.getBoundingClientRect();
    const found = line.getBoundingClientRect();
    // A tall frame holds its own headings.
    const top = room.top + (cell.closest(".frame.tall") ? 0 : heldOver(cell));
    const under = found.bottom + AROUND_LINE - room.bottom;
    if (line === cell && found.height > room.bottom - top) return;
    if (under > 0) pane.scrollTop += Math.ceil(Math.min(under, found.top - top));
    else if (found.top < top) pane.scrollTop -= Math.ceil(top - found.top);
    placedHere();
  }

  /** The cell or part that is typed in, or else the marked one, and its line. */
  function lineAtHand() {
    const cell = one(".texts").querySelector(".edit") ?? textNode();
    return { cell, line: cell?.closest("tr") ?? cell };
  }

  /** Note where the app has scrolled to, to know it from where a person goes. */
  function placedHere() {
    const pane = one(".texts");
    placed.set(pane, pane.scrollTop);
    const frame = lineAtHand().cell?.closest(".frame");
    if (frame) placed.set(frame, frame.scrollTop);
  }

  /**
   * Take a scroll that is not the app's own, and that leaves the line cut or out of
   * sight, for the person's, also where no wheel, bar or key says so: a search in the
   * page and a screen reader scroll too. One that keeps the line in sight may be the
   * browser's, which holds still what is shown as what is above it changes.
   *
   * @param {Element} scrolled The pane, or a table's own frame.
   */
  function lookedAway(scrolled) {
    const { line } = lineAtHand();
    if (!line || !scrolled.contains(line)) return;
    if (Math.abs(scrolled.scrollTop - (placed.get(scrolled) ?? 0)) < 1) return;
    const view = scrolled.getBoundingClientRect();
    const found = line.getBoundingClientRect();
    if (found.top < view.top - 1 || found.bottom > view.bottom + 1) kept = false;
  }

  /** The height of the headings that are held over `node`, a cell below them.
   * @param {Element} node */
  function heldOver(node) {
    const head = node.closest(".frame.held")?.querySelector("thead");
    return head && !head.contains(node) ? head.offsetHeight : 0;
  }

  /** Scroll a frame that scrolls both ways down or up to `node`, a cell or a row,
   * under its headings. Of one that is higher than the frame, its start is shown.
   * @param {Element} node */
  function downWithin(node) {
    const frame = node.closest(".frame.tall");
    if (!frame) return;
    const found = node.getBoundingClientRect();
    // Inside the frame's rule.
    const inside = frame.getBoundingClientRect().top + frame.clientTop;
    const top = inside + heldOver(node);
    const under = found.bottom - inside - frame.clientHeight;
    if (found.top < top) frame.scrollTop += Math.floor(found.top - top) - 1;
    else if (under > 0)
      frame.scrollTop += Math.ceil(Math.min(under, found.top - top)) + 1;
  }

  /** Scroll a table's own frame to `cell`: past the column that stays, clear of
   * what fades at a side that has more, and, of one that scrolls both ways, under
   * its headings. Of a changed cell what was put is brought: where the cell is wider
   * than what is free, its end, and never past the start of what was put where
   * that fits.
   * @param {HTMLElement} cell */
  function bringWithin(cell) {
    const frame = cell.closest(".frame");
    if (!frame) return;
    downWithin(cell);
    const view = frame.getBoundingClientRect();
    const found = cell.getBoundingClientRect();
    if (frame.scrollWidth <= frame.clientWidth) return;
    const pinned = frame.classList.contains("pinned")
      ? (frame.querySelector(".first")?.getBoundingClientRect().width ?? 0)
      : 0;
    // The column that stays is at the left, or at the right of a table that runs
    // from right to left.
    const rtl = frame.getAttribute("dir") === "rtl";
    const fade = parseFloat(getComputedStyle(frame).getPropertyValue("--fade")) || 0;
    const left = view.left + (rtl ? 0 : pinned) + fade;
    const right = view.right - (rtl ? pinned : 0) - fade;
    const put = cell.querySelector(".now")?.getBoundingClientRect();
    if (cell.classList.contains("first") && (pinned || !put)) {
      frame.scrollLeft = 0;
      return;
    }
    // How far the frame is to move: above nothing, further to the right.
    let by = 0;
    // The end of what was put, by the way its own text runs: a number ends at the
    // right also in a table that runs from right to left.
    if (put && found.width > right - left)
      by =
        getComputedStyle(cell).direction === "rtl"
          ? found.left - left
          : found.right - right;
    else if (found.left < left) by = found.left - left;
    else if (found.right > right) by = found.right - right;
    if (put && put.width <= right - left) {
      if (put.left - by < left) by = put.left - left;
      else if (put.right - by > right) by = put.right - right;
    }
    // In whole pixels, and past the edge: WebKit would else leave a part of one.
    if (by) frame.scrollLeft += by < 0 ? Math.floor(by) - 1 : Math.ceil(by) + 1;
  }

  /** Scroll `node` to `at` of the pane's height, unless it is in sight.
   * @param {HTMLElement} pane @param {HTMLElement} node @param {number} at */
  function bring(pane, node, at) {
    const found = node.getBoundingClientRect();
    const view = pane.getBoundingClientRect();
    // What headings held to the pane stand over is not in sight; a tall frame
    // holds its own.
    const over = node.closest(".frame.tall") ? 0 : heldOver(node);
    if (found.top >= view.top + over + 24 && found.bottom <= view.bottom - 24) return;
    const tall = Math.min(found.height, view.height * 0.6);
    pane.scrollTop += found.top - view.top - over - (view.height - over - tall) * at;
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
    // On from where one was, unless another page has been gone to since.
    const from = chosen ?? (lastAt?.shown === pageShown() ? lastAt.spot : null);
    let number = from?.page ?? pageShown();
    let at = from ? from.at + by : by > 0 ? 0 : Number.POSITIVE_INFINITY;
    while (number >= 1 && number <= frames.length) {
      // As it is now: a page that has changed since it was held is asked for.
      const read = await ensure(number);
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
    const turned = number !== front;
    if (turned) {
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
    // Brought into sight as the page on the screen changes, and not otherwise:
    // the person may be looking further along the strip.
    if (turned && out) strip.scrollTop = offsetTop - strip.clientHeight / 2;
  }

  /** @param {number} number */
  function goToPage(number) {
    const frame = frames[number - 1];
    leader = undefined;
    jumped = frame;
    kept = false;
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
    rests = false;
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
    const held = node.contains(document.activeElement);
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
            touched: element ? touched(element) : false,
            pictured: chosen ? !unpictured(frames[chosen.page - 1]) : !problem,
            addedLast: element ? fixes.addedAfterLast(element, chosen?.cell) : [],
            showLarger: larger,
            start,
            reading: readingNow(),
            after: actsNow(),
            language: languageNow(),
          }),
      node,
    );
    const kind = current
      ? kindOf(current)
      : element && isUnreadPart(element)
        ? "failed"
        : undefined;
    node.classList.toggle("field", Boolean(kind) && view === "side");
    if (kind) node.dataset.kind = kind;
    else delete node.dataset.kind;
    // The bar of a long document is filled as far as it has been read: the page's
    // policy refuses a style in the markup, and lets one be set from here.
    const done = /** @type {HTMLElement | null} */ (node.querySelector(".bar .done"));
    done?.style.setProperty("width", `${Number(done.dataset.share) * 100}%`);
    // Another mark, or another place, is shown from the top.
    const on = current?.id ?? (chosen ? JSON.stringify(chosen) : "");
    if (on !== panelOn) node.scrollTop = 0;
    panelOn = on;
    // A button that was pressed may be gone: the keyboard stays in the panel, on
    // the headline, which says what is so now.
    if (held && !node.contains(document.activeElement)) {
      toHeadline(node);
    }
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
      // Before they are measured, as one half alone may be shown.
      if (block?.kind === "table" && current)
        namedHalf(node, block.table, changedColumn(element) ?? current.columns?.[0]);
      // The pictures are measured without their heights, and the panel, which is
      // shorter meanwhile, would be left scrolled less far.
      const at = node.scrollTop;
      for (const image of images) {
        const holder = /** @type {HTMLElement} */ (image.parentElement?.parentElement);
        pictureLines.delete(holder);
        holder.style.removeProperty("height");
        holder.style.removeProperty("max-height");
        holder.scrollTop = 0;
        const crop = /** @type {HTMLElement} */ (image.parentElement);
        crop.style.removeProperty("width");
        crop.style.removeProperty("margin-inline");
        placeCrop(image, box, frame);
        want(image, chosen.page, width(frame.paper));
        if (!line) continue;
        if (LOW.matches && holder.closest(".peek.both")) {
          // The row that is missing with the one below it, or a row with the one above.
          const lost = current?.missing_above && chosen.cell?.added !== undefined;
          twoLines(image, line.row, line.rows, lost ? line.row : line.row - 1);
        } else nearRow(image, line.row, line.rows);
      }
      fitPeek(node);
      node.scrollTop = at;
    }
    // The way on stays in sight where the person is at it, also as a save that
    // arrives later adds to what is said.
    const way = node.querySelector(".next");
    if (way && document.activeElement === way && roomOf(node) !== placedIn)
      placePanel();
  }

  /** @param {Element} panel */
  const roomOf = (panel) => `${panel.clientHeight} ${panel.scrollHeight}`;

  /**
   * Scroll the panel, no further than needed, so that the changed line is in its
   * picture and in sight above what stays at the panel's foot. Where there is not
   * room for the line in both pictures of it, they get lower and keep it.
   */
  function placePanel() {
    const panel = /** @type {HTMLElement | null} */ (container.querySelector(".dock"));
    if (!panel || view !== "side") return;
    const halves = /** @type {HTMLElement[]} */ (
      [...panel.querySelectorAll(".peek .half")].filter(
        (one) => one.getBoundingClientRect().height,
      )
    );
    const way = panel.querySelector(".foot")?.getBoundingClientRect().height ?? 0;
    // Whatever else is gone to stays clear of the foot too.
    panel.style.setProperty("scroll-padding-bottom", `${way}px`);
    const room = panel.clientHeight - way;
    // Of each picture the line of the row, or, where no row is named, its top.
    const lines = () => {
      const from =
        panel.getBoundingClientRect().top + panel.clientTop - panel.scrollTop;
      let top = Infinity;
      let bottom = -Infinity;
      for (const holder of halves) {
        const crop = holder.firstElementChild;
        if (!crop) continue;
        const line = pictureLines.get(holder);
        const at = line
          ? crop.getBoundingClientRect().top + line.top
          : holder.getBoundingClientRect().top;
        top = Math.min(top, at - from);
        bottom = Math.max(bottom, at - from + (line?.height ?? 0));
      }
      return { top, bottom };
    };
    let { top, bottom } = lines();
    if (bottom - top > room) {
      for (const holder of halves) {
        const line = pictureLines.get(holder);
        if (!line) continue;
        holder.style.setProperty("height", `${Math.ceil(line.height)}px`);
        holder.scrollTop = line.top;
      }
      ({ top, bottom } = lines());
    }
    if (bottom !== -Infinity) {
      const lowest = bottom - room;
      // Some space at both ends, as far as there is room for it.
      const space = Math.max(0, Math.min(8, (top - lowest) / 2));
      const least = Math.ceil(lowest + space);
      const most = Math.max(least, Math.floor(top - space));
      panel.scrollTop = Math.max(least, Math.min(panel.scrollTop, most));
    }
    placedIn = roomOf(panel);
  }

  /** Whether a person changed what is chosen of this part, or added it, and
   * whether its table was checked again with it.
   * @param {import("./types.js").Element} element
   * @returns {false | "checked" | "unchecked"} */
  function touched(element) {
    const changes = fixes.changes(element);
    if (!changes) return false;
    const cell = chosen?.cell;
    const table = (/** @type {number} */ block) =>
      changes.checked.has(block) ? "checked" : "unchecked";
    if (!cell) {
      const block = chosen?.block;
      if (block !== undefined && !changes.blocks.has(block)) return false;
      return elementChecked(changes) ? "checked" : "unchecked";
    }
    if (cell.added !== undefined) return table(cell.block);
    const here = changes.cells.get(cell.block)?.has(`${cell.row},${cell.column}`);
    return here ? table(cell.block) : false;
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
   * On a phone one half of a wide table's picture is shown, twice as large: the one
   * that holds the cell that is named, or else the figures. Both are shown while a
   * person types, and at a row that is missing: the panel's words name the row, and
   * what else is in it is on the page alone.
   *
   * @param {HTMLElement} node The panel.
   * @param {import("./types.js").Table} table
   * @param {number | undefined} column The named one.
   */
  function namedHalf(node, table, column) {
    // Which half a column is in is not known: figures stand to the right.
    const figured = figureColumns(table);
    const right =
      column === undefined
        ? figured.size > 0
        : figured.has(column) || column - 1 >= table.columns / 2;
    const both = Boolean(current?.missing_above) || fixes.typing();
    const look = node.querySelector(".peek.broad");
    look?.classList.toggle("both", both);
    look?.classList.toggle("right-first", right && !both);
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

  /** Show two whole lines of an enlarged picture of a table, where there is no room
   * for more. @param {HTMLImageElement} image @param {number} row @param {number} rows
   * @param {number} first The upper one of them. */
  function twoLines(image, row, rows, first) {
    const crop = /** @type {HTMLElement} */ (image.parentElement);
    const holder = /** @type {HTMLElement} */ (crop.parentElement);
    const line = crop.offsetHeight / rows;
    if (!line || !holder.clientHeight) return;
    const top = Math.max(0, Math.min(rows - 2, first - 1)) * line;
    const height = Math.ceil(2 * line);
    holder.style.setProperty("max-height", `${height}px`);
    holder.style.setProperty("height", `${height}px`);
    holder.scrollTop = top;
    pictureLines.set(holder, { top: (row - 1) * line, height: line });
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
    pictureLines.set(holder, { top: (row - 1) * line, height: line });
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

  /**
   * An arrow right after a change, with the focus still where the app put it, or
   * on nothing since what held it was drawn anew: it is the place's.
   *
   * @param {KeyboardEvent} event @param {Element} target
   * @returns {boolean} Whether it was dealt with.
   */
  function handedArrow(event, target) {
    const { key } = event;
    if (!handedTo || !key.startsWith("Arrow")) return false;
    if (target !== handedTo && target !== document.body) return false;
    handedTo = null;
    if (chosen || current) {
      focusAt("place");
      const place = document.activeElement;
      if (!place || place === target) return false;
      event.preventDefault();
      const again = { key, bubbles: true, cancelable: true };
      place.dispatchEvent(new KeyboardEvent("keydown", again));
      return true;
    }
    // Let go of meanwhile.
    const by = key === "ArrowDown" ? 1 : key === "ArrowUp" ? -1 : 0;
    if (!by || view === "one") return false;
    event.preventDefault();
    partBy(by);
    return true;
  }

  /** @param {KeyboardEvent} event */
  function keys(event) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey)
      return;
    const target = /** @type {Element} */ (event.target);
    if (target.closest?.("dialog, textarea, select, input:not([type=checkbox])"))
      return;
    // Until what a key asked for is done, no other one does anything: what is
    // typed meanwhile is not taken.
    const { key } = event;
    if (fixes.waiting() && (key === "Escape" || (key.length === 1 && key !== " "))) {
      event.preventDefault();
      if (key === "Escape") fixes.leave();
      return;
    }
    if (fixes.typing() && typingKeys(event, target)) return;
    if (handedArrow(event, target)) return;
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
    // arrows are its own. Not on the button of the keys, where the focus is left
    // once their list is closed, and where they would do nothing.
    const own = "button, a, input, [role=separator], .texts [role=region]";
    const taken = target.closest?.(own) && !target.closest?.(".keys-button");
    if (!by || view === "one" || taken) return;
    event.preventDefault();
    partBy(by);
  }

  cover(html`<p class="lead" role="status">Opening.</p>`);
  load();

  return {
    leave: () => {
      sheets.release();
      fixes.close();
      leaving.abort();
      follower.stop();
      clearTimeout(again);
      clearTimeout(looking);
      for (const observer of watches) observer.disconnect();
      sizes?.disconnect();
      panes?.disconnect();
      pictures.close();
      render(nothing, container);
      document.title = "Avikala";
    },
    show: showView,
  };
}
