// The boxes of a page (C307): an SVG over its picture, whose coordinates are the
// fractions of the result, with outlines that keep their width at every zoom. No box
// is computed in pixels, so none can drift.

import { icon, sign } from "../signs.js";
import { html, nothing, svg } from "../vendor/lit-html/lit-html.js";

/** @typedef {import("../types.js").Element} Part */

/**
 * @typedef {object} Marking
 * @property {(at: number) => boolean} chosen
 * @property {(at: number) => boolean} hovered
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
      const failed = element.status === "failed";
      // Found, and never read: marked apart from what was read and failed.
      const unread = element.status === "waiting" && marking.ended;
      const state = [
        marking.chosen(at) ? "chosen" : "",
        marking.hovered(at) ? "hover" : "",
        element.status === "waiting" && !unread ? "waiting" : "",
      ].join(" ");
      const outline = (/** @type {string} */ name) =>
        svg`<rect class=${name} x=${x} y=${y} width=${width} height=${height} />`;
      const kind = failed ? "failed" : unread ? "unread" : nothing;
      return svg`<g class=${state} data-at=${at} data-kind=${kind}>
        ${outline("ring-halo")}
        ${
          failed
            ? [
                outline("halo"),
                outline("edge"),
                svg`<rect class="fill" x=${x} y=${y} width=${width} height=${height}
                  fill=${`url(#${hatch})`} />`,
              ]
            : unread
              ? [outline("halo"), outline("edge")]
              : outline("edge plain")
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

/**
 * The signs at the corners of the parts that were not read, those that failed and
 * those the reading ended before: for the pointer, as the text side is what a
 * keyboard and a screen reader go through. Each is put where its box starts by
 * `placePins`, as the policy allows no style in markup.
 *
 * @param {Part[]} elements
 * @param {(at: number) => void} choose
 * @param {boolean} [ended] Whether the reading of the document has ended.
 */
export function pins(elements, choose, ended = false) {
  return elements.map((element, at) => {
    const failed = element.status === "failed";
    const unread = element.status === "waiting" && ended;
    if ((!failed && !unread) || element.whole_page) return nothing;
    return html`<button class="pin" type="button" tabindex="-1" aria-hidden="true"
      title=${failed ? "Not read" : "Not read: the reading ended"}
      data-kind=${failed ? "failed" : "unread"} data-left=${element.box[0]}
      data-top=${element.box[1]}
      @click=${() => choose(at)}>${failed ? sign("failed") : icon("minus")}</button>`;
  });
}

/** @param {Element} paper */
export function placePins(paper) {
  for (const pin of /** @type {NodeListOf<HTMLElement>} */ (
    paper.querySelectorAll(".pin")
  )) {
    pin.style.setProperty("left", `${Number(pin.dataset.left) * 100}%`);
    pin.style.setProperty("top", `${Number(pin.dataset.top) * 100}%`);
  }
}
