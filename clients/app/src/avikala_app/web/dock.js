// The panel below the text: the mark at hand, with its reason and the part of the
// page it is about; or what is chosen and what can be done with it; or, with nothing
// chosen, what can be said of the document. It never says that anything is
// correct.

import { isPicture, sentence } from "./figure/words.js";
import {
  expectation,
  FROM_BEFORE,
  fillsPage,
  foundIn,
  kindOf,
  NOT_CHECKED,
  REST_AS_READ,
  sinceWords,
  wordOf,
} from "./marks/model.js";
import { place } from "./places.js";
import { closeMenu } from "./reading/panel.js";
import { live } from "./reading/words.js";
import { icon, sign } from "./signs.js";
import { unchecked, verdict } from "./state.js";
import { ofThoseAfter } from "./table/grid.js";
import { told as number } from "./text/limits.js";
import { marked, markedUpTo } from "./text/marked.js";
import { isPrint, nameOf, printNotRead } from "./text/text.js";
import { html, nothing } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./marks/desk.js").Desk} Desk */
/** @typedef {import("./types.js").Element} Element */
/** @typedef {import("./types.js").Finding} Finding */

/**
 * @typedef {object} Told
 * @property {Desk} desk
 * @property {{ page: number, at: number, cell?: { row: number, column: number },
 *   element: Element } | null} chosen
 * @property {import("./marks/model.js").Target | null} target Where the mark at
 *   hand stands.
 * @property {string} where Where the mark at hand is, in words.
 * @property {number | undefined} at Which of the document's places it is, from 1.
 * @property {number} total How many places are stepped through.
 * @property {number} marksHere How many marks stand on the part chosen.
 * @property {boolean} larger Whether the page is shown larger than it fits.
 * @property {false | "checked" | "unchecked"} touched Whether what is chosen was
 *   changed by a person, and whether its table was checked again with it.
 * @property {boolean} pictured Whether the pages' pictures can be shown.
 * @property {string[]} addedLast The rows added after the last of the table that is
 *   chosen in, by their IDs.
 * @property {() => void} showLarger
 * @property {() => void} start To the first place of all.
 * @property {unknown} [reading] The panel of a document that is not read to its end.
 * @property {unknown} [after] What can be done with a whole document.
 * @property {unknown} [language] The line of its language, where it can be named.
 */

// A headline that is a sentence is set smaller, so that it wraps beside the way
// from mark to mark and not above it.
const SENTENCE = 36;

/** A headline. One that holds a figure is not set in the display face, whose 1 looks
 * like an I. @param {string} text */
const headline = (text) =>
  html`<h2 class=${[
    /\d/.test(text) ? "counted" : "",
    text.length > SENTENCE ? "sentence" : "",
  ].join(" ")}>${text}</h2>`;

/** The key that does what a button does, where letters are keys.
 * @param {Desk} desk @param {string} key */
export const hint = (desk, key) =>
  desk.letters ? html`<kbd aria-hidden="true">${key}</kbd>` : nothing;

/**
 * The buttons to the mark before and the next, with where one stands among them.
 *
 * @param {Desk} desk
 * @param {number | undefined} at
 * @param {number} total
 */
export function walk(desk, at, total) {
  if (!total) return nothing;
  const button = (
    /** @type {1 | -1} */ by,
    /** @type {string} */ words,
    /** @type {string} */ key,
  ) =>
    html`<button class="button icon" type="button" aria-label=${words}
      title=${desk.letters ? `${words} (${key})` : words}
      @click=${() => desk.step(by)}>${icon(by < 0 ? "left" : "right")}</button>`;
  return html`<div class="walk" role="group" aria-label="Marks">
    ${button(-1, "Mark before", "K")}
    <span class="quiet at">${at ? `${number(at)} of ${number(total)}` : number(total)}</span>
    ${button(1, "Next mark", "J")}
  </div>`;
}

/** @param {Told} told */
function ofNothing({ desk, total, start, reading, after, language }) {
  const seeAll = (/** @type {string} */ words) =>
    html`<button class="button plain" type="button" @click=${() => desk.list(true)}>
      ${words}</button>`;
  const toFirst = html`<button class="button main" type="button" @click=${start}>
    Start with the first ${hint(desk, "J")}</button>`;
  // Nothing is said to have been found, or not, of a reading that has not ended:
  // its panel says how it stands, and what was marked of it is under that.
  if (reading) {
    return html`${reading}${
      total
        ? html`<div class="head">${walk(desk, undefined, total)}</div>
          <div class="acts">${toFirst}${seeAll("See them all")}</div>`
        : nothing
    }${language}`;
  }
  const { head, text, first } = verdict(desk.document);
  const unjudged = desk.document.findings.could_not_be_judged;
  return html`<div class="head">${headline(head)}${walk(desk, undefined, total)}</div>
    <p dir="auto">${marked(text)}${
      first && desk.letters
        ? html`<span class="wide-only"> Press J to go from one to the next.</span>`
        : nothing
    }</p>
    ${
      first || unjudged
        ? html`<div class="acts">
          ${first ? [toFirst, seeAll("See them all")] : unjudged ? seeAll("See what could not be judged") : nothing}
        </div>`
        : nothing
    }
    ${language}
    ${after ? html`<div class="acts of-whole">${after}</div>` : nothing}`;
}

/** A part or page that was not read: all of it is what a person has to see.
 * @param {Element} element */
const notRead = (element) => element.status === "failed" || fillsPage(element);

/**
 * The part of the page's picture that is chosen, enlarged. A wide one has its right
 * half a second time, which a phone shows below the left one, both twice as large.
 *
 * @param {[number, number, number, number]} box
 * @param {boolean} whole Whether all of it is shown, however small.
 */
function peek([x0, , x1], whole) {
  const broad = !whole && x1 - x0 > 0.6;
  const half = (/** @type {string} */ name, /** @type {string} */ label) =>
    html`<div class=${`half ${name}`} aria-hidden=${label ? nothing : "true"}>
      <div class="crop"><img alt=${label} hidden /></div>
    </div>`;
  const look = whole ? "peek whole" : broad ? "peek broad" : "peek";
  return html`<div class=${look} role="group" aria-label="On the page">
      ${half("left", "This part of the page")} ${broad ? half("right", "") : nothing}
    </div>
    <p class="note peek-cut" hidden>More of this part is on the page.</p>`;
}

/**
 * On a phone, what can be done less often, behind a button at the end of the others.
 *
 * @param {string} id
 * @param {unknown} buttons
 */
export const others = (id, buttons) =>
  html`<div class="others"><button class="button icon" type="button"
      aria-label="More to do here" title="More to do here"
      popovertarget=${id}>${icon("more")}</button>
    <div id=${id} class="menu" popover @click=${closeMenu}>${buttons}</div></div>`;

/** @param {Told} told */
function acts(told) {
  const { desk, chosen, larger, showLarger, pictured } = told;
  const zoom =
    !chosen || chosen.element.whole_page || !pictured
      ? nothing
      : html`<button class="button plain" type="button" @click=${showLarger}>
          ${icon(larger ? "smaller" : "larger")} ${larger ? "Whole page" : "Show larger"}
          ${hint(desk, "Z")}</button>`;
  return html`<div class="foot">${place("way", chosen, desk)}<div class="acts"><div class="place" data-place="actions">${place("actions", chosen, desk)}</div><span class="lesser">${zoom}</span></div>${others("others-side", html`${place("lesser", chosen, desk)}${zoom}`)}</div>`;
}

/** What is said where a mark stands less exactly than it names, or where no place on
 * the page is known. @param {Told} told */
function notes({ chosen, target, desk }) {
  const said = [];
  if (target?.why === "no_part")
    said.push("The part that this names is not among those of the page.");
  else if (target?.why === "undrawn")
    said.push("It is not drawn here, as the page is very large. The result holds it.");
  else if (target?.why)
    said.push(
      "The exact place that this names is not there, so the mark stands on more of the part.",
    );
  else if (target?.level === "page") {
    const all = desk.current?.whole_document;
    said.push(`This is about the ${all ? "document" : "page"} as a whole.`);
  }
  if (chosen?.element.whole_page)
    said.push("This page was read in one go, so where this stands on it is not known.");
  return said.map((text) => html`<p class="note">${text}</p>`);
}

/** The checks that did not run, said beside a mark too. @param {Told} told */
function notRun({ desk }) {
  const missed = unchecked(desk.document.checks);
  const names = missed
    .filter((check) => !["changed", "totals"].includes(check.id))
    .map(
      ({ name, state }) =>
        name.charAt(0).toLowerCase() +
        name.slice(1) +
        (state === "incomplete" ? " (in part)" : ""),
    );
  // What did not run again on a change is said in its own words, which claim
  // nothing of the change having gone unchecked.
  const since = missed.find((check) => check.id === "changed")?.why;
  const unsummed = missed.find((check) => check.id === "totals")?.why;
  return [
    names.length
      ? html`<p class="note" dir="auto">Not everything was checked: ${markedUpTo(names.join("; "), 300)}.</p>`
      : undefined,
    ...[unsummed, since].map((words) =>
      words
        ? html`<p class="note" dir="auto">${markedUpTo(words, 500)}</p>`
        : undefined,
    ),
  ].filter((one) => one !== undefined);
}

/**
 * That some places could not be judged, with the way to step through them too:
 * they are no marks, and nothing else beside a mark would say it.
 *
 * @param {Desk} desk
 * @param {string} name Of its place.
 */
export function unjudgedToo(desk, name) {
  const count = desk.document.findings.could_not_be_judged;
  if (!count) return nothing;
  const [places, them] = count === 1 ? ["place", "it"] : ["places", "them"];
  return html`<label class=${`toggle ${name}`}><input type="checkbox"
    .checked=${desk.unjudged}
    @change=${(/** @type {Event} */ event) =>
      desk.setUnjudged(/** @type {HTMLInputElement} */ (event.currentTarget).checked)}
    /><span>${number(count)} ${places} could not be judged. Step through ${them}
    too.</span></label>`;
}

/** Why, in the finding's words; a long message of a part that was not read is quoted
 * short there, and the part's own is said instead, with what is cut of it.
 * @param {Told["chosen"]} chosen @param {Finding} finding */
function reasonOf(chosen, finding) {
  const element = chosen?.element;
  const quoted = kindOf(finding) === "failed" && finding.reason.endsWith("…");
  if (!quoted || element?.status !== "failed" || !element.error)
    return markedUpTo(finding.reason, 1000);
  const what = fillsPage(element) ? "page" : "part";
  return [`This ${what} could not be read: `, markedUpTo(element.error, 500)];
}

/** The notes that hold. @param {[unknown, string, string][]} all Whether each holds,
 * its words and what it is of. */
const said = (all) =>
  all
    .filter(([holds]) => holds)
    .map(([, words, of]) => html`<p class=${`note ${of}`}>${words}</p>`);

/** @param {Told} told @param {Finding} finding */
function ofMark(told, finding) {
  const { desk, chosen, where, at, total, pictured } = told;
  const kind = kindOf(finding);
  const dealt = kind === "corrected" || kind === "settled";
  const expected = dealt ? "" : expectation(finding);
  // The first of what is said beside the reason stands with it, and the rest below
  // what can be done, so that no number of notes pushes that out of sight.
  const [first, ...more] = [
    ...said([
      ["rest" in finding && finding.rest, REST_AS_READ, ""],
      ["since" in finding && finding.since, FROM_BEFORE, "since"],
      [kind === "could_not_be_judged", "Nothing is claimed about this.", ""],
      [sinceWords(finding), sinceWords(finding), "since"],
      [dealt, foundIn(finding), ""],
    ]),
    ...notes(told),
    ...notRun(told),
  ];
  return html`<div class="head">
      ${sign(kind)}
      <h2 class="cut">${wordOf(finding)}</h2>
      ${walk(desk, at, total)}
      <span class="quiet where" dir="auto">${marked(where)}</span>
    </div>
    <p class="reason" dir="auto">${reasonOf(chosen, finding)}</p>
    ${expected ? html`<p class="figures" dir="auto">${marked(expected)}</p>` : nothing}
    ${first ? html`<div class="notes">${first}</div>` : nothing}
    ${chosen && pictured && !chosen.element.whole_page ? peek(chosen.element.box, notRead(chosen.element)) : nothing}
    ${acts(told)}
    ${more.length ? html`<div class="notes">${more.map((one) => html`${one} `)}</div>` : nothing}
    ${unjudgedToo(desk, "note")}`;
}

/** What is said of a part that is chosen and has no mark at hand.
 * @param {Told} told @param {NonNullable<Told["chosen"]>} chosen */
function saidOf({ desk, marksHere, touched }, { element, page, cell }) {
  if (touched === "checked") return "Changed by you. Its table was checked again.";
  if (touched) return `Changed by you. ${NOT_CHECKED}`;
  if (element.status === "waiting")
    return live(desk.document.state)
      ? "Not read yet."
      : "The reading ended before this part was read.";
  if (isPrint(element)) return printNotRead(element);
  if (element.status === "failed") return "This part could not be read.";
  if (element.whole_page)
    return "This page was read in one go, so where this stands on it is not known.";
  if (marksHere) {
    const count = marksHere === 1 ? "1 mark is" : `${number(marksHere)} marks are`;
    return `This ${cell ? "cell" : "part"} is not marked. ${count} elsewhere in it.`;
  }
  if (isPicture(element)) return sentence(element);
  if (element.blocks.length === 0) return "Nothing was read here.";
  // Of a document that is still being read, or was stopped, more may come.
  if (desk.document.state !== "finished")
    return "Not marked. The document has not been read to its end.";
  // One that a check could not judge has no mark, and says so where it is chosen.
  const unjudged = desk.document.checks
    .flatMap((check) => check.unjudged ?? [])
    .find((place) => place.page === page && place.element === element.id);
  if (unjudged) return `Not marked. ${unjudged.reason}`;
  if (unchecked(desk.document.checks).length)
    return "Not marked. Not everything was checked.";
  const { caution } = desk.document;
  if (caution?.counting) return `Not marked. ${caution.head}`;
  return caution
    ? "Nothing was marked here. No check reads the words: compare them with the page."
    : "No problem found here.";
}

/** @param {Told} told @param {NonNullable<Told["chosen"]>} chosen */
function ofElement(told, chosen) {
  const { desk, total, pictured } = told;
  const { element, page, cell } = chosen;
  const held = cell
    ? element.blocks[
        /** @type {{ block: number }} */ (/** @type {unknown} */ (cell)).block - 1
      ]
    : undefined;
  const table = held?.kind === "table" ? held.table : undefined;
  const row =
    table && cell && cell.row > table.rows
      ? ofThoseAfter(
          told.addedLast,
          /** @type {{ added?: string }} */ (cell).added ?? "",
        )
      : `row ${cell?.row}`;
  const named = cell ? `, ${row}, column ${cell.column}` : "";
  // What a part is, is known once it is read.
  const waiting = element.status === "waiting";
  const kind = waiting ? "Part" : nameOf(element);
  // Of one that failed and has no mark, as while its document is read, the reason
  // is said here; of one the reading ended before, where it stands is shown. What
  // a person typed stands in the place of what was not read.
  const failed = element.status === "failed" && !told.touched;
  const unread = waiting && !live(desk.document.state);
  return html`<div class="head">
      ${failed ? sign("failed") : nothing}
      <h2>${fillsPage(element) ? "Page" : kind}</h2>
      ${walk(desk, undefined, total)}
      <span class="quiet where">page ${page}${named}</span>
    </div>
    ${
      failed && element.error && !isPrint(element)
        ? html`<p class="reason" dir="auto">This part could not be read: ${markedUpTo(element.error, 500)}</p>`
        : html`<p class="quiet" dir="auto">${marked(saidOf(told, chosen))}</p>`
    }
    ${(failed || unread) && pictured && !element.whole_page ? peek(element.box, failed) : nothing}
    ${acts(told)}`;
}

/** @param {Told} told */
export function dockContent(told) {
  const { desk, chosen } = told;
  if (desk.current) return ofMark(told, desk.current);
  return chosen ? ofElement(told, chosen) : ofNothing(told);
}

// What is shown around a part, as a share of the page's longer side.
const AROUND = 0.006;

/**
 * The box with a little of the page around it, as far as the page goes.
 *
 * @param {[number, number, number, number]} box
 * @param {{ width: number, height: number }} page
 * @returns {[number, number, number, number]}
 */
export function padded([x0, y0, x1, y1], { width, height }) {
  const by = AROUND * Math.max(width, height);
  const [x, y] = [by / width, by / height];
  return [
    Math.max(0, x0 - x),
    Math.max(0, y0 - y),
    Math.min(1, x1 + x),
    Math.min(1, y1 + y),
  ];
}

/**
 * Put the page's picture so that its holder shows the part at `box` alone. Its
 * styles are set here, as the policy allows none in markup.
 *
 * @param {HTMLImageElement} image
 * @param {[number, number, number, number]} box
 * @param {{ width: number, height: number }} page
 */
export function placeCrop(image, [x0, y0, x1, y1], page) {
  const [wide, high] = [x1 - x0, y1 - y0];
  image.parentElement?.style.setProperty(
    "aspect-ratio",
    `${wide * page.width} / ${high * page.height}`,
  );
  image.style.setProperty("width", `${100 / wide}%`);
  image.style.setProperty("left", `${(-x0 / wide) * 100}%`);
  image.style.setProperty("top", `${(-y0 / high) * 100}%`);
}
