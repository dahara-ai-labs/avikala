// The panel below the text: what is chosen and what can be done with it, or, with
// nothing chosen, what can be said of the document. It never says that anything is
// correct.

import { sentence } from "./figure/words.js";
import { place } from "./places.js";
import { icon, sign } from "./signs.js";
import { verdict } from "./state.js";
import { marked, markedUpTo } from "./text/marked.js";
import { nameOf } from "./text/text.js";
import { html, nothing } from "./vendor/lit-html/lit-html.js";

/**
 * @typedef {object} Told
 * @property {import("./types.js").DocumentShape} document
 * @property {{ page: number, at: number, cell?: { row: number, column: number },
 *   element: import("./types.js").Element } | null} chosen
 * @property {boolean} marked Whether a check has a finding about what is chosen.
 * @property {boolean} larger Whether the page is shown larger than it fits.
 * @property {boolean} pictured Whether the pages' pictures can be shown.
 * @property {() => void} showLarger
 * @property {() => void} showFirst
 * @property {unknown} [reading] The panel of a document that is not read to its end.
 * @property {unknown} [after] What can be done with a whole document.
 * @property {boolean} [live] Whether it is still being read.
 */

/** A headline. One that holds a figure is not set in the display face, whose 1 looks
 * like an I. @param {string} text */
const headline = (text) =>
  html`<h2 class=${/\d/.test(text) ? "counted" : ""}>${text}</h2>`;

/** @param {Told} told */
function ofNothing({ document, showFirst, reading, after }) {
  // Nothing is said to have been found, or not, of a reading that has not ended.
  if (reading) return reading;
  const { head, text, first } = verdict(document);
  return html`<div class="head">${headline(head)}</div>
    <p>${marked(text)}</p>
    ${
      first || after
        ? html`<div class="acts">
          ${first ? html`<button class="button main" type="button" @click=${showFirst}>Show the first</button>` : nothing}
          ${after ?? nothing}
        </div>`
        : nothing
    }`;
}

/**
 * The part of the page's picture that is chosen, enlarged. A wide one has its right
 * half a second time, which a phone shows below the left one, both twice as large.
 *
 * @param {[number, number, number, number]} box
 */
function peek([x0, , x1]) {
  const broad = x1 - x0 > 0.6;
  const half = (/** @type {string} */ name, /** @type {string} */ label) =>
    html`<div class=${`half ${name}`} aria-hidden=${label ? nothing : "true"}>
      <div class="crop"><img alt=${label} hidden /></div>
    </div>`;
  return html`<div class=${broad ? "peek broad" : "peek"} role="group"
    aria-label="On the page">
    ${half("left", "This part of the page")} ${broad ? half("right", "") : nothing}
  </div>`;
}

/** @param {Told & { chosen: NonNullable<Told["chosen"]> }} told */
function ofElement({ chosen, marked: checked, larger, pictured, showLarger, live }) {
  const { element, page, cell } = chosen;
  const whole = element.whole_page === true;
  const zoom =
    whole || !pictured
      ? nothing
      : html`<button class="button plain" type="button" @click=${showLarger}>
        ${icon(larger ? "smaller" : "larger")} ${larger ? "Whole page" : "Show larger"}
      </button>`;
  const acts = html`<div class="acts">${zoom}<div class="place" data-place="actions">${place("actions", chosen)}</div></div>`;
  if (element.status === "failed") {
    return html`<div class="head">
        ${sign("failed")}
        <h2 class="cut">Not read</h2>
        <span class="quiet">page ${page}</span>
      </div>
      <p class="reason" dir="auto">This part could not be read: ${markedUpTo(element.error ?? "", 500)}</p>
      ${pictured && !whole ? peek(element.box) : nothing}
      ${acts}`;
  }
  const said =
    element.status === "waiting"
      ? live
        ? "Not read yet."
        : "The reading ended before this part was read."
      : whole
        ? "This page was read in one go, so where this stands on it is not known."
        : checked
          ? "A check has something to say about this part. Its marks are not drawn in this version."
          : element.type === "figure"
            ? sentence(element)
            : element.blocks.length === 0
              ? "Nothing was read here."
              : "No problem found here.";
  // What a part is, is known once it is read.
  const kind = element.status === "waiting" ? "Part" : nameOf(element);
  const unread = element.status === "waiting" && !live;
  const where = cell ? `, row ${cell.row}, column ${cell.column}` : "";
  return html`<div class="head">
      <h2>${whole ? "Page" : kind}</h2>
      <span class="quiet">page ${page}${where}</span>
    </div>
    <p class="quiet">${said}</p>
    ${unread && pictured && !whole ? peek(element.box) : nothing}
    ${acts}`;
}

/** @param {Told} told */
export function dockContent(told) {
  const { chosen } = told;
  return chosen ? ofElement({ ...told, chosen }) : ofNothing(told);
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
