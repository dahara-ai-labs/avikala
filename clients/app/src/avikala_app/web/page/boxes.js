// The boxes of a page (C307): an SVG over its picture, whose coordinates are the
// fractions of the result, with outlines that keep their width at every zoom. No box
// is computed in pixels, so none can drift.

import { gallery } from "../look/look.js";
import { WORDS } from "../marks/model.js";
import { icon, sign } from "../signs.js";
import { html, nothing, svg } from "../vendor/lit-html/lit-html.js";

/** @typedef {import("../types.js").Element} Part */

/** @typedef {import("../marks/model.js").ShownKind} ShownKind */

/**
 * @typedef {object} Marking
 * @property {(at: number) => boolean} chosen
 * @property {(at: number) => boolean} hovered
 * @property {(at: number) => ShownKind | undefined} kind The meaning a part's
 *   box is drawn in.
 * @property {(at: number) => void} choose
 * @property {(at: number | null) => void} hover
 * @property {boolean} [ended] Whether the reading of the document has ended.
 */

/** @param {[number, number, number, number]} box */
const rect = ([x0, y0, x1, y1]) => ({ x: x0, y: y0, width: x1 - x0, height: y1 - y0 });

/**
 * @param {number} number The page's.
 * @param {number} ratio Its width over its height.
 * @param {Part[]} elements
 * @param {Marking} marking
 */
export function boxes(number, ratio, elements, marking) {
  const hatch = `hatch-${number}`;
  const step = 0.014;
  return html`<svg class="boxes" viewBox="0 0 1 1" preserveAspectRatio="none"
    aria-hidden="true">
    <defs>
      <pattern id=${hatch} width=${step} height=${step * ratio}
        patternUnits="userSpaceOnUse">
        <path d=${`M0 ${step * ratio}L${step} 0`} stroke="var(--page-failed)"
          stroke-width="0.0011" opacity="0.65" />
      </pattern>
    </defs>
    ${elements.map((element, at) => {
      if (element.whole_page) return nothing;
      const { x, y, width, height } = rect(element.box);
      // Found, and never read: marked apart from what was read and marked.
      const unread = element.status === "waiting" && marking.ended;
      const kind = marking.kind(at) ?? (unread ? "unread" : undefined);
      const state = [
        marking.chosen(at) ? "chosen" : "",
        marking.hovered(at) ? "hover" : "",
        element.status === "waiting" && !unread ? "waiting" : "",
      ].join(" ");
      const outline = (/** @type {string} */ name) =>
        svg`<rect class=${name} x=${x} y=${y} width=${width} height=${height} />`;
      return svg`<g class=${state} data-at=${at} data-kind=${kind ?? nothing}>
        ${
          // The light stays on the part at hand, and the rest of the page steps back.
          gallery() && marking.chosen(at)
            ? svg`<path class="veil" fill-rule="evenodd"
                d=${`M0 0H1V1H0ZM${x} ${y}H${x + width}V${y + height}H${x}Z`} />`
            : nothing
        }
        ${outline("ring-halo")}
        ${kind ? [outline("halo"), outline("edge")] : outline("edge plain")}
        ${kind === "does_not_add_up" ? outline("core") : nothing}
        ${
          kind === "failed"
            ? svg`<rect class="fill" x=${x} y=${y} width=${width} height=${height}
                fill=${`url(#${hatch})`} />`
            : nothing
        }
        ${outline("ring")}
        <rect class="hit" x=${x} y=${y} width=${width} height=${height}
          @click=${() => marking.choose(at)}
          @pointerenter=${() => marking.hover(at)}
          @pointerleave=${() => marking.hover(null)} />
      </g>`;
    })}
  </svg>`;
}

/** A sign on the page, for the pointer: the text side is what a keyboard and a
 * screen reader go through.
 *
 * @param {ShownKind} kind
 * @param {number} left As a fraction of the page's width.
 * @param {number} top
 * @param {number} beside Which of the signs at this place, from 0.
 * @param {() => void} choose
 */
const pin = (kind, left, top, beside, choose) =>
  html`<button class="pin" type="button" tabindex="-1" aria-hidden="true"
    title=${WORDS[kind]} data-kind=${kind} data-left=${left} data-top=${top}
    data-beside=${beside} @click=${choose}>${sign(kind)}</button>`;

/**
/**
 * The signs at the corners of the marked parts, one for each meaning of a part, and
 * at the page's own corner those of what stands on no box: the page as a whole, a
 * page read whole, and what names a part that is not there. A part that the
 * reading ended before has a sign of its own. Each is put where it goes by
 * `placePins`, as the policy allows no style in markup.
 *
 * @param {Part[]} elements
 * @param {(at: number) => ShownKind[]} kinds Those of a part, the most pressing
 *   first.
 * @param {ShownKind[]} ofPage
 * @param {(at: number | null, kind: ShownKind) => void} choose
 * @param {boolean} [ended] Whether the reading of the document has ended.
 */
export function pins(elements, kinds, ofPage, choose, ended = false) {
  const whole = new Set(ofPage);
  const onBoxes = elements.map((element, at) => {
    if (element.whole_page) {
      for (const kind of kinds(at)) whole.add(kind);
      return nothing;
    }
    const [x, y] = element.box;
    const found = kinds(at);
    if (!found.length && ended && element.status === "waiting")
      return html`<button class="pin" type="button" tabindex="-1" aria-hidden="true"
        title="Not read: the reading ended" data-kind="unread" data-left=${x}
        data-top=${y} data-beside="0"
        @click=${() => choose(at, "failed")}>${icon("minus")}</button>`;
    return found.map((kind, beside) => pin(kind, x, y, beside, () => choose(at, kind)));
  });
  const atCorner = [...whole].map((kind, beside) =>
    pin(kind, 0.03, 0.02, beside, () => choose(null, kind)),
  );
  return [onBoxes, atCorner];
}

/** @param {Element} paper */
export function placePins(paper) {
  for (const found of /** @type {NodeListOf<HTMLElement>} */ (
    paper.querySelectorAll(".pin")
  )) {
    const { left, top, beside } = found.dataset;
    found.style.setProperty(
      "left",
      `calc(${Number(left) * 100}% + ${Number(beside) * 22}px)`,
    );
    found.style.setProperty("top", `${Number(top) * 100}%`);
  }
}
