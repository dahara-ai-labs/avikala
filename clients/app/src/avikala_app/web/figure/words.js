// What the text says of a figure, and the size of its picture. Nothing here touches
// the page.

/** @typedef {import("../types.js").Element} Element */
/** @typedef {[number, number, number, number]} Box */
/** @typedef {{ width: number, height: number, unit: "point" | "pixel" }} Sized */

// The pictures of a header or footer, such as a logo or an emblem, by their
// layout labels: core types them as the header or footer that they stand in.
const OF_FURNITURE = new Set(["header_image", "footer_image"]);
const FURNITURE = new Set(["page_header", "page_footer"]);

/**
 * Whether a part is a picture: a figure of the body, or the picture of a header or
 * footer, as core's `has_figure_line` takes it.
 *
 * @param {Element} element
 */
export const isPicture = ({ type, label }) =>
  type === "figure" || (FURNITURE.has(type) && OF_FURNITURE.has(label ?? ""));

/**
 * The kind of a figure, by its layout label: one of ours whatever the string.
 *
 * @param {Element} element
 */
export const kindWord = (element) =>
  element.label === "chart" ? "Chart" : element.label === "seal" ? "Seal" : "Picture";

/** What was read of a figure, which is at most its lettering. @param {Element} element */
export function sentence(element) {
  const word = kindWord(element).toLowerCase();
  if (element.status === "waiting") return `This ${word} is not read yet.`;
  if (element.status === "failed") return `This ${word} could not be read.`;
  return element.blocks.length
    ? `Only the lettering of this ${word} was read, not what it shows.`
    : `What this ${word} shows was not read.`;
}

// A page of a picture is counted as at most this wide, in pixels of the screen.
const WIDEST_PAGE = 1000;

/**
 * How wide the picture of a figure is shown, in CSS pixels, where the text has room
 * for it: as large as on the page at its true size, and for a page of pixels as on a
 * page at most 1000 wide, so that a logo stays small.
 *
 * @param {Box} box
 * @param {Sized} page
 */
export function shownWidth([x0, , x1], page) {
  const across =
    page.unit === "point" ? (page.width * 4) / 3 : Math.min(page.width, WIDEST_PAGE);
  return Math.max(12, (x1 - x0) * across);
}

// The pipeline draws no page wider than this.
const WIDEST = 3500;

/**
 * The width of page picture that keeps a figure shown `shown` CSS pixels wide sharp.
 *
 * @param {number} shown
 * @param {number} across The figure's width, as a fraction of the page's.
 * @param {number} ratio The screen's pixels to a CSS pixel.
 */
export const pictureWidth = (shown, across, ratio) =>
  Math.min(WIDEST, Math.max(200, Math.ceil((shown * ratio) / across / 200) * 200));
