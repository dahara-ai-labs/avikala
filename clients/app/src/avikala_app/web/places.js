// The named places of the document view (milestone 14 breakdown, "Where each piece
// lives"). A later part provides what stands in its place and is imported by the
// shell; until then a place holds nothing, not even a button that does nothing.

import { nothing } from "./vendor/lit-html/lit-html.js";

/**
 * @typedef {"views" | "remote" | "found" | "search" | "downloads" | "keys"
 *   | "overview" | "progress" | "actions" | "lesser" | "way"} Place
 *
 * - `views`, the switch between the two views (14.7)
 * - `remote`, that pictures go to an engine elsewhere (14.5)
 * - `found`, the button that counts what was found (14.7)
 * - `search`, finding in the document (14.10)
 * - `downloads`, the button by which the document is taken away (14.9)
 * - `keys`, the list of the keys (14.7)
 * - `overview`, everything that was found (14.7)
 * - `progress`, how far the reading is (14.5)
 * - `actions`, what can be done with what is chosen (14.7, 14.8)
 * - `lesser`, those of them that a phone has in a menu
 */

/** @typedef {(context: unknown, desk?: unknown) => unknown} Draw */

/** @type {Map<Place, Draw>} */
const provided = new Map();

/** @param {Place} name @param {Draw} draw */
export function provide(name, draw) {
  provided.set(name, draw);
}

/**
 * What stands in a place, drawn from what it is about and, in the document view,
 * from what that view holds (`marks/desk.js`).
 *
 * @param {Place} name
 * @param {unknown} [context]
 * @param {unknown} [desk]
 */
export const place = (name, context, desk) =>
  provided.get(name)?.(context, desk) ?? nothing;
