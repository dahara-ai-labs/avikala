// The ribbon, the one thing to remember (DESIGN.md): a band in the mark's colour
// from a part of the page, across the fold, to what was read there.

import { nothing, render, svg } from "../vendor/lit-html/lit-html.js";

/**
 * @typedef {object} Tie
 * @property {Element} paper The page's picture.
 * @property {[number, number, number, number]} box The part's, as fractions.
 * @property {Element} node What was read there.
 * @property {string} [kind] Its meaning, if it has one.
 * @property {"now" | "hover"} how Chosen, or pointed at. A part that is neither has
 *   no ribbon: one drawn from the pane's edge would hang short of its box.
 */

/**
 * How much of the pane `node` can be seen in: a table's own frame takes from it, and
 * so do headings that are held over its rows.
 *
 * @param {Element} node
 * @param {{ top: number, bottom: number }} pane
 */
function seenIn(node, pane) {
  const frame = node.closest(".frame.held");
  if (!frame) return pane;
  const outer = frame.classList.contains("tall") ? frame.getBoundingClientRect() : pane;
  const head = frame.querySelector("thead");
  const under =
    head && !head.contains(node) ? head.getBoundingClientRect().bottom : outer.top;
  return {
    top: Math.max(pane.top, outer.top, under),
    bottom: Math.min(pane.bottom, outer.bottom),
  };
}

/**
 * @param {Element} bands The SVG over the desk.
 * @param {Element} desk
 * @param {Element} left The pane of the page.
 * @param {Element} right The pane of what was read.
 * @param {Tie[]} ties
 */
export function drawRibbon(bands, desk, left, right, ties) {
  const frame = desk.getBoundingClientRect();
  const view = left.getBoundingClientRect();
  const words = right.getBoundingClientRect();
  const made = ties.map(({ paper, box, node, kind, how }) => {
    const sheet = paper.getBoundingClientRect();
    const target = node.getBoundingClientRect();
    const [, y0, x1, y1] = box;
    const from = [sheet.top + y0 * sheet.height, sheet.top + y1 * sheet.height];
    const to = [target.top, target.bottom];
    const seenLeft = from[1] > view.top && from[0] < view.bottom;
    const inside = seenIn(node, words);
    const seenRight = to[1] > inside.top && to[0] < inside.bottom;
    if (how === "now" ? !seenLeft && !seenRight : !seenLeft || !seenRight)
      return nothing;
    const clamp = (
      /** @type {number} */ value,
      /** @type {{ top: number, bottom: number }} */ pane,
    ) => Math.min(pane.bottom, Math.max(pane.top, value)) - frame.top;
    const [a0, a1] = from.map((value) => clamp(value, view));
    const [b0, b1] = to.map((value) => clamp(value, inside));
    // Held inside the pane: a page enlarged and scrolled sideways can have the
    // box beyond either edge.
    const edge = sheet.left + x1 * sheet.width;
    const startX = Math.min(view.right, Math.max(view.left, edge)) - frame.left;
    const [gx0, gx1] = [view.right - frame.left, words.left - frame.left];
    const endX = Math.max(words.left, target.left) - frame.left;
    const bend = (gx1 - gx0) * 0.55;
    const across = (/** @type {number} */ y, /** @type {number} */ z) =>
      `C${gx0 + bend} ${y} ${gx1 - bend} ${z} ${gx1} ${z}`;
    const back = (/** @type {number} */ z, /** @type {number} */ y) =>
      `C${gx1 - bend} ${z} ${gx0 + bend} ${y} ${gx0} ${y}`;
    // Over the page's picture, which is never dark, in the page's own colours.
    const over = Math.max(startX, Math.min(gx0, sheet.right - frame.left));
    const body = `M${over} ${a0}H${gx0}${across(a0, b0)}H${endX}V${b1}H${gx1}${back(b1, a1)}H${over}Z`;
    const rim = `M${over} ${a0}H${gx0}${across(a0, b0)}H${endX}M${endX} ${b1}H${gx1}${back(b1, a1)}H${over}`;
    return svg`<g class=${`tie ${how}`} data-kind=${kind ?? nothing}>
      <path class="body" d=${body} />
      <path class="rim" d=${rim} />
      ${
        over > startX
          ? [
              svg`<path class="over" d=${`M${startX} ${a0}H${over}V${a1}H${startX}Z`} />`,
              svg`<path class="over-rim" d=${`M${startX} ${a0}H${over}M${startX} ${a1}H${over}`} />`,
            ]
          : nothing
      }
    </g>`;
  });
  render(svg`${made}`, /** @type {HTMLElement} */ (bands));
}
