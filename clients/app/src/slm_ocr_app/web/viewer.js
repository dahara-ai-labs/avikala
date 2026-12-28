// A document, the page on the left and what was read on it on the right, "Side by
// side" (DESIGN.md). Every page has its place from the start, and only those near the
// screen are filled with a picture and text (C321). Choosing on either side shows the
// other at once, and never opens anything.

import { appCommand, ask, documentPath, fetchPicture } from "./api.js";
import { dockContent, placeCrop } from "./dock.js";
import { figures } from "./figure/figure.js";
import { pictureWidth, shownWidth } from "./figure/words.js";
import { drawFormulas } from "./formula/formula.js";
import { boxes, pins, placePins } from "./page/boxes.js";
import { pictureStore } from "./page/pictures.js";
import { drawRibbon } from "./page/ribbon.js";
import { place } from "./places.js";
import { documentActs } from "./reading/acts.js";
import { announce } from "./reading/announce.js";
import { follow as followReading } from "./reading/follow.js";
import { finishedActs, readingPanel } from "./reading/panel.js";
import { announcement, live, startingWords } from "./reading/words.js";
import { icon, sign } from "./signs.js";
import { refusal } from "./state.js";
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
/** @typedef {import("./state.js").EngineAt} EngineAt */
/** @typedef {{ block: number, row: number, column: number }} Cell */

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
 * @typedef {{ page: number, at: number, cell?: Cell }} Spot A part, by its page and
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

/** @param {number} count */
const counted = (count) => `${count} ${count === 1 ? "page" : "pages"}`;

/**
 * Show a document. The returned function leaves it, and releases what it holds.
 *
 * @param {object} options
 * @param {HTMLElement} options.container
 * @param {string} options.id
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {() => void} options.noKey The key is refused.
 * @returns {() => void}
 */
export function openViewer({ container, id, key, send, noKey }) {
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
  /** @type {Set<number>} Pages that have changed since what is held of them. */
  const stale = new Set();
  /** @type {Set<string>} Parts that were read just now, as `page:at`. */
  const fresh = new Set();
  /** @type {"text" | "page"} */
  let side = "text";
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
  /** @type {EngineAt | undefined} The engine of this start of the app. */
  let engine;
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

  // --- A reading, as it goes ---

  const follower = followReading({
    key,
    send,
    id,
    shown: () => shown,
    changed: moved,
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
    draw: () => drawDock(),
  });

  /** Whether no reading of the document is under way. */
  const ended = () => Boolean(shown && !live(shown.state));

  /** A page whose picture is not asked for: nothing of it has been looked at,
   * in this reading or the one before. @param {number} number */
  const waits = (number) =>
    Boolean(shown && live(shown.state)) &&
    shown?.pages[number - 1]?.state === "waiting" &&
    !data.get(number)?.elements.length;

  /** The document as the app has it now. @param {DocumentShape} next */
  function moved(next) {
    const before = shown;
    if (!before) return;
    shown = next;
    const said = announcement(before, next);
    if (said) announce(said);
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
    readAhead();
    for (const number of changed) {
      const frame = frames[number - 1];
      if (frame.paperFilled || frame.textFilled) ensure(number);
    }
  }

  /** What a small page is called. @param {Frame} frame */
  function label(frame) {
    const state = shown?.pages[frame.number - 1]?.state ?? "done";
    const failed = data
      .get(frame.number)
      ?.elements.some((element) => element.status === "failed");
    let words = state === "done" && failed ? ", not all read" : PAGE_WORDS[state];
    if (shown?.pages[frame.number - 1]?.in_part) words = ", partly read";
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
              <p class="lead">The app does not answer. Run ${appCommand()} again, and open the address it prints.</p>`,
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
    shown = found.value;
    document.title = `${cutText(named(shown.name), 200).text}, page beside text`;
    draw();
    if (shown.state === "opening") again = setTimeout(load, STILL_OPENING);
    else if (!refused(shown)) {
      begin();
      // Said here too, as nothing has changed that would say it.
      if (shown.engine_starting) announce(startingWords);
      if (shown.state === "waiting") own.whoIsRead();
      follower.later();
    }
  }

  /** A document there is nothing of to look at: it was not opened.
   * @param {DocumentShape} opened */
  const refused = (opened) =>
    opened.state === "failed" &&
    (opened.source !== "library" || opened.pages.length === 0);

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
    const held = document.activeElement;
    render(desk(shown), container);
    // A button of the masthead that was pressed may be gone, as Stop is once the
    // reading has stopped.
    if (held && held !== document.body && !held.isConnected)
      toHeadline(container.querySelector(".dock") ?? undefined);
  }

  /** @param {DocumentShape} opened */
  function desk(opened) {
    const about = [counted(opened.pages.length), opened.made_up ? "a sample" : ""];
    const tab = (/** @type {"text" | "page"} */ name, /** @type {string} */ words) =>
      html`<button type="button" aria-pressed=${String(side === name)}
        @click=${() => setSide(name)}>${words}</button>`;
    return html`<div class="app" data-view=${side}>
      <header class="masthead">
        <a class="button plain icon" href="#" aria-label="Documents" title="Documents">${icon("back")}</a>
        <div class="name">
          <h1 dir="auto">${marked(opened.name)}</h1>
          <span class="quiet">${about.filter(Boolean).join(", ")}</span>
        </div>
        <div class="place" data-place="remote">${place("remote", { document: opened, engine })}</div>
        <div class="place" data-place="views">${place("views", opened)}</div>
        ${lost ? html`<p class="lost" role="alert">${saidLost(opened)}</p>` : nothing}
        <div class="rest">
          <div class="place" data-place="progress">${place("progress", {
            document: opened,
            chosen: chosen !== null,
            stop: own.acts.stop,
          })}</div>
          <div class="place" data-place="found">${place("found", opened)}</div>
          <div class="place" data-place="search">${place("search", opened)}</div>
          <div class="place" data-place="downloads">${place("downloads", opened)}</div>
          <div class="place" data-place="keys">${place("keys", opened)}</div>
          ${themeButton(draw)}
        </div>
      </header>
      <nav class="switch tabs" aria-label="What to show">
        ${tab("text", "Text")} ${tab("page", "Page")}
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
        <aside class="place overview" data-place="overview">${place("overview", opened)}</aside>
      </main>
    </div>`;
  }

  /** What is said of an app that no longer answers. @param {DocumentShape} opened */
  function saidLost(opened) {
    if (lost === "no_key") {
      return "The app was started again, and this page's key is from before. Open the address it printed; what you see here is all this page can show.";
    }
    const command =
      opened.source === "opened"
        ? `${appCommand()} DOCUMENT --result RESULT.json`
        : appCommand();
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
      ribbon();
    });
    sizes.observe(one(".desk"));
    document.addEventListener("keydown", keys, listen);
    darkSystem.addEventListener("change", draw, listen);
    drawDock();
    markShown();
    readAhead();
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
    const held = chosen?.page === frame.number;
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
    const read = data.get(frame.number);
    const failed = read?.elements.some((element) => element.status === "failed");
    // A page the reading did not get to the end of.
    const page = shown?.pages[frame.number - 1];
    const unread = page?.state === "failed" || Boolean(page?.in_part);
    render(
      html`<span class="sheet"><img alt="" hidden /></span><span class="signs"
        aria-hidden="true">${failed ? sign("failed") : nothing}${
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
    if (found && !stale.has(number)) return Promise.resolve(found);
    let coming = loading.get(number);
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
        arrived(number);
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

  /** @param {number} number */
  function arrived(number) {
    const frame = frames[number - 1];
    if (frame.textFilled) drawText(frame);
    if (frame.paperFilled) drawPaper(frame);
    label(frame);
    if (frame.thumbFilled) drawThumb(frame);
    // The part that is chosen may have been read.
    if (chosen?.page === number) drawDock();
    ribbon();
  }

  // --- The pages ---

  /** The width of picture to ask for, in pixels, for what holds it. */
  function width(/** @type {Element} */ holder) {
    const wanted = holder.clientWidth * devicePixelRatio;
    return Math.min(WIDEST, Math.max(200, Math.ceil(wanted / 200) * 200));
  }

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
  }

  /** @param {Frame} frame */
  function tryAgain(frame) {
    frame.undrawn = false;
    retrying.add(frame.number);
    drawPaper(frame);
    // Its figures can be cut from it again.
    if (frame.textFilled) drawText(frame);
    drawDock();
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
              choose: (at) => choose(number, at, "page"),
              hover: (at) => hover(at === null ? null : { page: number, at }),
              ended: ended(),
            })
          : nothing
      }
      ${read ? pins(drawnOf(read), (at) => choose(number, at, "page"), ended()) : nothing}`,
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
   * what is first in sight stays where it is, as does what was jumped to.
   *
   * @param {() => void} change
   */
  function steady(change) {
    const pane = one(".texts");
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
  }

  /** @param {Frame} frame */
  function drawText(frame) {
    const number = frame.number;
    steady(() => {
      render(
        pageText(number, frames.length, data.get(number), {
          chosen: (at) => same(chosen, { page: number, at }),
          hovered: (at) => same(hovered, { page: number, at }),
          stop: chosen ? (chosen.page === number ? chosen.at : null) : 0,
          choose: (at) => choose(number, at, "text"),
          hover: (at) => hover(at === null ? null : { page: number, at }),
          away: lost !== null,
          state: shown?.pages[number - 1]?.state,
          live: Boolean(shown && live(shown.state)),
          inPart: shown?.pages[number - 1]?.in_part,
          fresh: (at) => fresh.has(`${number}:${at}`),
          cell: (at) => (same(chosen, { page: number, at }) && chosen?.cell) || null,
          chooseCell: (at, cell, from) =>
            choose(number, at, from === "key" ? "key" : "text", cell),
          enter: (at) => enterTable(number, at),
          leave: (at) => choose(number, at, "key"),
          pictured: !unpictured(frame),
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

  /** The pictures of the figures of a page's text, each cut from the page's
   * picture: one picture of the page, wide enough for them all.
   * @param {Frame} frame */
  function drawFigures(frame) {
    const found = figures(frame.text);
    const images = found.map((one) => one.image);
    for (const old of frame.pictured) if (!images.includes(old)) pictures.release(old);
    frame.pictured = images;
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
    for (const image of images) {
      // While the app does not answer, only what is held already can be shown.
      if (!lost || image.getAttribute("src"))
        want(image, frame.number, wide, false, true);
    }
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

  /**
   * @param {number} number
   * @param {number} at
   * @param {"page" | "text" | "key"} from
   * @param {Cell} [cell]
   */
  async function choose(number, at, from, cell) {
    const mine = ++turn;
    if (!data.has(number)) await ensure(number);
    if (mine !== turn || leaving.signal.aborted || !elementAt({ page: number, at }))
      return;
    const before = chosen?.page;
    chosen = { page: number, at, ...(cell ? { cell } : {}) };
    leader = undefined;
    jumped = undefined;
    if (before && before !== number) settle(frames[before - 1]);
    settle(frames[number - 1]);
    redraw();
    reveal(from);
    draw();
    drawDock();
    ribbon();
  }

  /** Into the first table of a part, at its first cell. */
  function enterTable(/** @type {number} */ number, /** @type {number} */ at) {
    const element = elementAt({ page: number, at });
    if (!element) return;
    const block = element.blocks.findIndex((one) => one.kind === "table") + 1;
    if (block) choose(number, at, "key", { block, row: 1, column: 1 });
  }

  function unchoose() {
    turn += 1;
    const left = chosen?.page;
    chosen = null;
    if (left) settle(frames[left - 1]);
    redraw();
    draw();
    drawDock();
    ribbon();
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

  /** Show what is chosen, on the side it was not chosen on. */
  function reveal(/** @type {"page" | "text" | "key"} */ from) {
    if (!chosen) return;
    const node = partNode(chosen);
    const element = elementAt(chosen);
    if (!node || !element) return;
    const cell = chosen.cell && cellNode(node, chosen.cell);
    bring(one(".texts"), cell ?? node, 0.36);
    if (cell) bringAcross(cell);
    if (from !== "page") {
      const box = element.whole_page ? [0, 0, 1, 0.5] : element.box;
      bringBox(frames[chosen.page - 1], box);
    }
    if (from === "key") (cell ?? node).focus({ preventScroll: true });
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
    draw();
    if (chosen) reveal("text");
    ribbon();
  }

  // --- The ribbon and the panel ---

  function ribbon() {
    if (ribbonAsked) return;
    ribbonAsked = true;
    requestAnimationFrame(() => {
      ribbonAsked = false;
      if (leaving.signal.aborted || !container.querySelector(".bands")) return;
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
      const node = (found && spot.cell && rowNode(found, spot.cell)) || found;
      if (!element || !node || !frame.paperFilled || unpictured(frame)) return [];
      const kind = element.status === "failed" ? "failed" : undefined;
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
    const findings = chosen ? (data.get(chosen.page)?.findings ?? []) : [];
    render(
      dockContent({
        document: shown,
        chosen: chosen && element ? { ...chosen, element } : null,
        marked: Boolean(element && findings.some((one) => one.element === element.id)),
        larger: zoom > 1,
        pictured: chosen ? !unpictured(frames[chosen.page - 1]) : !problem,
        showLarger: larger,
        showFirst,
        live: live(shown.state),
        reading: readingPanel({
          document: shown,
          ...own.said,
          acts: own.acts,
        }),
        after:
          shown.source === "library" && shown.state === "finished"
            ? finishedActs(shown, own.acts, own.said.notice)
            : undefined,
      }),
      node,
    );
    const failed = element?.status === "failed";
    node.classList.toggle("field", failed);
    if (failed) node.dataset.kind = "failed";
    else delete node.dataset.kind;
    // The bar of a long document is filled as far as it has been read: the page's
    // policy refuses a style in the markup, and lets one be set from here.
    const done = /** @type {HTMLElement | null} */ (node.querySelector(".bar .done"));
    done?.style.setProperty("width", `${Number(done.dataset.share) * 100}%`);
    // A button that was pressed may be gone: the keyboard stays in the panel, on
    // the headline, which says what is so now.
    if (held && !node.contains(document.activeElement)) {
      toHeadline(node);
    }
    const images = [...node.querySelectorAll("img")];
    for (const old of before) if (!images.includes(old)) pictures.release(old);
    if (chosen && element && !unpictured(frames[chosen.page - 1])) {
      for (const image of images) {
        placeCrop(image, element.box, frames[chosen.page - 1]);
        want(image, chosen.page, width(frames[chosen.page - 1].paper));
      }
    }
  }

  async function showFirst() {
    for (const frame of frames) {
      const read = await ensure(frame.number);
      if (!read && lost) return;
      const at = read?.elements.findIndex((element) => element.status === "failed");
      if (at === undefined || at < 0) continue;
      // One past what is drawn of a very long page leads to its page.
      return at < LIMITS.parts
        ? choose(frame.number, at, "key")
        : goToPage(frame.number);
    }
  }

  // --- Keys ---

  /** @param {KeyboardEvent} event */
  function keys(event) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey)
      return;
    if (event.key === "Escape") {
      if (chosen) unchoose();
      return;
    }
    const by = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    // On a button, a link and the fold, and in what scrolls inside the text, the
    // arrows are its own.
    const target = /** @type {Element} */ (event.target);
    const own = "button, a, input, [role=separator], .texts [role=region]";
    if (!by || target.closest?.(own)) return;
    event.preventDefault();
    partBy(by);
  }

  cover(html`<p class="lead" role="status">Opening.</p>`);
  load();

  return () => {
    leaving.abort();
    follower.stop();
    clearTimeout(again);
    clearTimeout(looking);
    for (const observer of watches) observer.disconnect();
    sizes?.disconnect();
    pictures.close();
    render(nothing, container);
    document.title = "slm-ocr";
  };
}
