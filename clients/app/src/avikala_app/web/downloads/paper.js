// A document made ready for paper. A browser prints what stands in the page at that
// moment, and waits for nothing: a page whose text is not fetched yet, a picture
// that is on its way or a formula that is not drawn would be missing from the
// sheets without a word. So every page, picture and formula is brought first, and
// the browser's print window opens only once they are all there. Where one cannot
// be had, nothing is printed, and why is said.

import { drawFormulas, formulasMissing } from "../formula/formula.js";
import { markScrollers } from "../text/scroll.js";
import { html, render } from "../vendor/lit-html/lit-html.js";
import { said } from "./downloads.js";
import { fitForPaper } from "./fit.js";

/** @typedef {import("../types.js").Line} Line */
/** @typedef {import("../types.js").Offer} Offer */
/** @typedef {import("../types.js").PaperPlace} PaperPlace */

// How often the pictures on their way are looked at.
const LOOKED = 60;

/** Why nothing was printed, as it is said to a person. */
export class NotPrinted extends Error {}

/** @param {string} why */
const nothing = (why) => new NotPrinted(`${why}, so nothing was printed.`);

/**
 * `waited`, unless a person stops it first.
 *
 * @template T
 * @param {Promise<T>} waited @param {AbortSignal} signal
 * @returns {Promise<T>}
 */
function until(waited, signal) {
  signal.throwIfAborted();
  return new Promise((done, failed) => {
    const stopped = () => failed(signal.reason);
    signal.addEventListener("abort", stopped, { once: true });
    waited.then(done, failed).finally(() => {
      signal.removeEventListener("abort", stopped);
    });
  });
}

/**
 * Wait until every picture cut from a page is there, saying how far that is.
 *
 * @param {HTMLImageElement[]} images @param {Sheets} sheets
 * @param {AbortSignal} signal @param {(words: string) => void} told
 */
async function pictured(images, sheets, signal, told) {
  const there = (/** @type {HTMLImageElement} */ image) =>
    Boolean(image.getAttribute("src")) && image.complete && image.naturalWidth > 0;
  for (;;) {
    const failed = images.find((image) => image.dataset.failed);
    if (failed) {
      const page = /** @type {HTMLElement} */ (failed.closest("[data-page]"));
      throw nothing(`A picture of page ${page.dataset.page} could not be had`);
    }
    const come = images.filter(there).length;
    if (come === images.length) return;
    if (sheets.lost()) throw nothing("The app does not answer");
    told(`Getting picture ${come + 1} of ${images.length}…`);
    await until(new Promise((done) => setTimeout(done, LOOKED)), signal);
  }
}

/**
 * @typedef {object} Sheets What paper needs of the view of a document.
 * @property {() => number} count How many pages it has.
 * @property {(number: number) => Promise<boolean>} page Whether the page's text is
 *   here, as it is now.
 * @property {() => boolean} lost Whether the app has stopped answering.
 * @property {() => boolean} unshown Whether what a person changed before is not on
 *   the screen.
 * @property {() => Promise<string>} fresh Bring what the screen holds up to what
 *   the app holds now, which another window may have changed; why that cannot be,
 *   where it cannot.
 * @property {() => { result: string, revision: number } | undefined} stamp Which
 *   reading and revision of the changes stand on the screen, where that is known.
 * @property {() => void} hold Draw every page's text, with its pictures, and keep
 *   them all.
 * @property {() => void} release Let go of what is far from the screen again.
 * @property {() => number | undefined} unpictured The first page with a picture
 *   that cannot be cut, as the page cannot be drawn.
 * @property {() => HTMLElement} texts Where the pages' texts stand.
 * @property {(place: PaperPlace) => Element | null} at What of those texts a
 *   listed mark is about: a cell, a row or a part; `null` where none is shown.
 * @property {() => void} retitle Give the window its own title back.
 */

const CHANGED = "It changed while the pages were gathered";
const ELSEWHERE = "It was read again in another window";

/** Whether two answers of the app are of the same moment of the document.
 * @param {Offer} one @param {Offer} other */
const same = (one, other) =>
  one.result === other.result &&
  one.revision === other.revision &&
  one.language === other.language;

/**
 * The marks on the last sheet, and at what each is about the number it has there.
 *
 * @param {Sheets} sheets @param {PaperPlace[]} places
 */
function listed(sheets, places) {
  const section = document.createElement("section");
  section.className = "paper-places";
  for (const [at, place] of places.entries()) {
    const node = /** @type {HTMLElement | null} */ (sheets.at(place));
    if (!node) continue;
    const before = node.dataset.paperRef;
    node.dataset.paperRef = before ? `${before}, ${at + 1}` : `${at + 1}`;
  }
  render(
    html`<h2>Places to look at</h2><ol>${places.map(
      (place) => html`<li dir="auto">${place.words}</li>`,
    )}</ol>`,
    section,
  );
  sheets.texts().append(section);
  return section;
}

/** @param {Sheets} sheets */
export function paper(sheets) {
  /** @type {(() => void) | undefined} What puts the view back as it was. */
  let held;

  function release() {
    held?.();
    held = undefined;
  }

  /** Every formula as it will be: drawn, or its source where it cannot be.
   * @param {AbortSignal} signal */
  async function formulas(signal) {
    const texts = sheets.texts();
    const waiting = drawFormulas(texts);
    if (waiting) {
      await until(waiting, signal);
      drawFormulas(texts);
    }
    if (formulasMissing() && texts.querySelector(".tex"))
      throw nothing("The formulas could not be drawn");
    markScrollers(texts);
  }

  /**
   * Bring all of the document, then open the browser's print window.
   *
   * @param {object} asked
   * @param {AbortSignal} asked.signal Aborted as a person stops it.
   * @param {(words: string) => void} asked.told How far it is.
   * @param {() => Promise<Offer>} asked.look What the app says of the document's
   *   files now: the lines for the top of the first sheet, and of which reading
   *   and revision they are.
   * @param {string} asked.name What a browser calls the PDF, from the window's
   *   title, where the app names it nothing.
   */
  async function print({ signal, told, look, name }) {
    release();
    const why = await until(sheets.fresh(), signal);
    if (why) throw new NotPrinted(why);
    const first = await until(look(), signal);
    if (first.changes > 0 && sheets.unshown())
      throw nothing("Your changes could not be loaded");
    /** Whether the screen holds what `found` speaks of.
     * @param {Offer} found */
    const heldTo = (found) => {
      const at = sheets.stamp();
      if (!at) return;
      if (found.result !== at.result) throw nothing(ELSEWHERE);
      if (found.revision !== at.revision) throw nothing(CHANGED);
    };
    heldTo(first);
    const count = sheets.count();
    for (let number = 1; number <= count; number += 1) {
      told(`Getting page ${number} of ${count}…`);
      if (!(await until(sheets.page(number), signal)))
        throw nothing(`Page ${number} could not be had`);
    }
    const notes = document.createElement("section");
    notes.className = "paper-notes";
    /** @type {HTMLElement | undefined} */
    let places;
    held = () => {
      notes.remove();
      places?.remove();
      for (const node of sheets.texts().querySelectorAll("[data-paper-ref]"))
        delete (/** @type {HTMLElement} */ (node).dataset.paperRef);
      for (const node of sheets.texts().querySelectorAll("[data-too-wide]"))
        delete (/** @type {HTMLElement} */ (node).dataset.tooWide);
      sheets.release();
      sheets.retitle();
    };
    try {
      sheets.hold();
      const page = sheets.unpictured();
      if (page) throw nothing(`Page ${page} cannot be drawn, and it has a picture`);
      told("Drawing the formulas…");
      await formulas(signal);
      const images = /** @type {HTMLImageElement[]} */ ([
        ...sheets.texts().querySelectorAll(".picture .crop img"),
      ]);
      await pictured(images, sheets, signal, told);
      await until(Promise.all(images.map((image) => image.decode())), signal);
      await until(document.fonts.ready, signal);
    } catch (error) {
      release();
      throw error;
    }
    // The notes and the figures are of one moment, or nothing is printed.
    let found;
    try {
      found = await until(look(), signal);
      if (!same(found, first)) throw nothing(CHANGED);
      heldTo(found);
    } catch (error) {
      release();
      throw error;
    }
    render(html`<h2>Read by Avikala</h2><ul>${found.changed.map(said)}</ul>`, notes);
    sheets.texts().prepend(notes);
    if (found.places?.length) places = listed(sheets, found.places);
    document.title = found.paper ?? name;
    fitForPaper(sheets.texts());
    window.print();
    // A browser may go on while its print window is open, and lay the sheets out
    // later: all is kept until a person is at the page again.
    const at = new AbortController();
    const put = held;
    held = () => {
      at.abort();
      put();
    };
    for (const type of ["pointerdown", "keydown"])
      window.addEventListener(type, release, { capture: true, signal: at.signal });
  }

  return { print, release };
}
