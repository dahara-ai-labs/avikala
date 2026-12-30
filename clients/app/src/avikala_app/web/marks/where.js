// Where a mark is, in words: its page, and the row by its own words, or the kind of
// part it is on.

import { nameOf } from "../text/text.js";
import { fillsPage, rowName } from "./model.js";

/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").PageShape} PageShape */

/**
 * What on its page a mark is about, or nothing where the page has not arrived.
 *
 * @param {Finding} finding
 * @param {PageShape | undefined} data
 */
export function what(finding, data) {
  if (finding.whole_document) return "the whole document";
  if (!data) return undefined;
  if (finding.element === undefined) return "the whole page";
  const element = data.elements.find((one) => one.id === finding.element);
  if (!element) return "a part that is not on this page";
  const block = element.blocks[(finding.block ?? 0) - 1];
  if (block?.kind === "table") {
    const name = rowName(block.table, finding.rows ?? [], finding.columns ?? []);
    if (name) return name;
  }
  return fillsPage(element) ? "the whole page" : nameOf(element);
}

/** @param {Finding} finding @param {PageShape | undefined} data */
export const where = (finding, data) =>
  // One about every page is not said to be on the page it is listed on.
  finding.whole_document
    ? "the whole document"
    : [`page ${finding.page}`, what(finding, data)].filter(Boolean).join(", ");
