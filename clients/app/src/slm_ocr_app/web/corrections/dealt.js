// What a person has done, as the parts of the screen are told of it (14.8): each
// finding with where it was left, the counts of what still needs a look, and what
// each part is drawn with.

import { changedOn, stateOf, touches } from "./model.js";

/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").Correction} Correction */
/** @typedef {import("../types.js").RowAdded} RowAdded */
/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("./model.js").TableAt} TableAt */
/** @typedef {import("../state.js").Counts} Counts */

/**
 * @typedef {object} Changes What one part was changed in, by block.
 * @property {Map<number, Correction>} blocks A block's text, formula or caption.
 * @property {Map<number, Map<string, Correction>>} cells By "row,column".
 * @property {Map<number, RowAdded[]>} rows Added rows, in the file's order.
 */

/**
 * The findings with `state` on those a person has changed or left as read; the
 * same list where there are none.
 *
 * @param {Finding[]} findings @param {Entry[]} entries
 * @param {TableAt} [tableAt] The tables of the findings' parts.
 */
export function dealt(findings, entries, tableAt) {
  if (!entries.length) return findings;
  let any = false;
  const told = findings.map((finding) => {
    const state = stateOf(finding, entries, tableAt);
    // Said to be right after part of it was changed: it is changed, and the rest
    // of it is what the person said was right.
    const rest = state === "looked_at" && touches(finding, entries, tableAt);
    // What an open mark says was worked out before anything was changed.
    const since = state !== "changed" && !rest && changedOn(finding, entries);
    if (state === "open" && !since) return finding;
    any = true;
    if (rest) return { ...finding, state: /** @type {const} */ ("changed"), rest };
    return {
      ...finding,
      ...(state === "open" ? {} : { state }),
      ...(since ? { since } : {}),
    };
  });
  return any ? told : findings;
}

/** Whether anything that was read was changed, or a row added: what was checked
 * was checked without it. @param {Entry[]} entries */
export const changedAny = (entries) => entries.some((entry) => !("finding" in entry));

/** @typedef {Finding & { state?: "changed" | "looked_at" | "open" }} Told */

/**
 * The counts without what a person has answered, and how many were changed and
 * how many left as read.
 *
 * @param {Counts} counts Of the result as read.
 * @param {Told[]} told Those that have arrived, as `dealt` gives them.
 */
export function openCounts(counts, told) {
  const open = { ...counts };
  const done = { changed: 0, left: 0 };
  for (const { kind, state } of told) {
    if (!state || kind === "could_not_be_judged") continue;
    if (Object.hasOwn(open, kind)) open[kind] = Math.max(0, open[kind] - 1);
    done[state === "changed" ? "changed" : "left"] += 1;
  }
  return { counts: open, ...done };
}

/** @template T @param {Map<number, T>} map @param {number} block
 * @param {() => T} made */
function at(map, block, made) {
  let found = map.get(block);
  if (found === undefined) {
    found = made();
    map.set(block, found);
  }
  return found;
}

/**
 * What the part `element` is drawn with, or nothing where it was not changed.
 *
 * @param {Entry[]} entries @param {string} element
 * @returns {Changes | undefined}
 */
export function changesOf(entries, element) {
  /** @type {Changes} */
  const found = { blocks: new Map(), cells: new Map(), rows: new Map() };
  let any = false;
  for (const entry of entries) {
    if ("row_added" in entry) {
      if (entry.row_added.element !== element) continue;
      at(found.rows, entry.row_added.block, () => /** @type {RowAdded[]} */ ([])).push(
        entry,
      );
    } else if ("place" in entry) {
      const { place } = entry;
      if (place.element !== element) continue;
      if (place.row === undefined) found.blocks.set(place.block, entry);
      else
        at(found.cells, place.block, () => new Map()).set(
          `${place.row},${place.column}`,
          entry,
        );
    } else continue;
    any = true;
  }
  return any ? found : undefined;
}
