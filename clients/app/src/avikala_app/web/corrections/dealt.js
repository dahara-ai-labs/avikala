// What a person has done, as the parts of the screen are told of it (14.8): each
// finding with where it was left, the counts of what still needs a look, and what
// each part is drawn with. What the check of tables says on the corrected figures
// (14.9) stands in place of what it said of them before.

import { changedOn, stateOf, touches } from "./model.js";

/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").Correction} Correction */
/** @typedef {import("../types.js").RowAdded} RowAdded */
/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("./model.js").TableAt} TableAt */
/** @typedef {import("../state.js").Counts} Counts */
/** @typedef {import("../types.js").Checked} Checked */

/**
 * @typedef {object} Changes What one part was changed in, by block.
 * @property {Map<number, Correction>} blocks A block's text, formula or caption.
 * @property {Map<number, Map<string, Correction>>} cells By "row,column".
 * @property {Map<number, RowAdded[]>} rows Added rows, in the file's order.
 * @property {Set<number>} checked The blocks whose table was checked again with
 *   these changes in it.
 */

/** Whether a block's table was checked again. @param {Checked | undefined} again
 * @param {string} element @param {number} block */
const lookedAgain = (again, element, block) =>
  Boolean(again?.tables.some((one) => one.element === element && one.block === block));

/** Whether an entry changed a cell or a row of a table that was checked again.
 * @param {Entry} entry @param {Checked | undefined} again */
const checkedAgain = (entry, again) => {
  if ("finding" in entry) return false;
  if ("row_added" in entry)
    return lookedAgain(again, entry.row_added.element, entry.row_added.block);
  const { element, block, row } = entry.place;
  return row !== undefined && lookedAgain(again, element, block);
};

/**
 * Whether every change is of a cell or a row of a table that was checked again,
 * so that nothing was changed that no check has looked at since.
 *
 * @param {Entry[]} entries @param {Checked | undefined} again
 */
export const allChecked = (entries, again) =>
  // What a person has answered changes nothing.
  entries.every((entry) => "finding" in entry || checkedAgain(entry, again));

/** Whether any change is.
 * @param {Entry[]} entries @param {Checked | undefined} again */
export const someChecked = (entries, again) =>
  entries.some((entry) => checkedAgain(entry, again));

/** The findings newly found on a page, each after the last of its part's.
 * @param {Told[]} told @param {Told[]} added */
function withNew(told, added) {
  for (const one of added) {
    let at = told.length;
    for (let number = told.length - 1; number >= 0; number -= 1) {
      if (told[number].element === one.element) {
        at = number + 1;
        break;
      }
    }
    told.splice(at, 0, one);
  }
  return told;
}

/**
 * The findings with `state` on those a person has changed or left as read, and
 * with what was found again on the corrected figures; the same list where there
 * is neither.
 *
 * @param {Finding[]} findings @param {Entry[]} entries
 * @param {TableAt} [tableAt] The tables of the findings' parts.
 * @param {Checked} [again] What the check of tables found again.
 * @param {number} [page] Whose findings these are, for those found anew.
 * @returns {Told[]}
 */
export function dealt(findings, entries, tableAt, again, page) {
  if (!entries.length) return findings;
  const replaced = new Map();
  /** @type {Finding[]} */
  const found = [];
  for (const one of again?.findings ?? []) {
    if (one.replaces) replaced.set(one.replaces, one);
    else if (one.finding && one.finding.page === page) found.push(one.finding);
  }
  const left = new Set(
    entries.flatMap((entry) => ("finding" in entry ? [entry.finding] : [])),
  );
  /** @param {Finding} finding */
  const answeredAs = (finding) =>
    left.has(finding.id) && finding.kind !== "could_not_be_judged"
      ? { state: /** @type {const} */ ("looked_at") }
      : {};
  let any = found.length > 0;
  /** @type {Told[]} */
  const told = [];
  for (const finding of findings) {
    const anew = replaced.get(finding.id);
    const { outcome, finding: now } = anew ?? {};
    // Only the outcome says that a sum holds, or that a fault is gone.
    if (outcome === "holds" || outcome === "gone") {
      any = true;
      // Of what could not be judged nothing was claimed: it is just gone.
      if (finding.kind !== "could_not_be_judged")
        told.push({ ...finding, state: outcome });
      continue;
    }
    // Open, whatever was changed: nothing shows that it is settled.
    if (outcome === "kept") {
      any = true;
      told.push({ ...finding, ...answeredAs(finding), unsettled: true });
      continue;
    }
    if (now) {
      any = true;
      told.push({ ...now, ...answeredAs(now), again: true });
      continue;
    }
    const state = stateOf(finding, entries, tableAt);
    // Said to be right after part of it was changed: it is changed, and the rest
    // of it is what the person said was right.
    const rest = state === "looked_at" && touches(finding, entries, tableAt);
    // What an open mark says was worked out before anything was changed.
    const since = state !== "changed" && !rest && changedOn(finding, entries);
    if (state === "open" && !since) {
      told.push(finding);
      continue;
    }
    any = true;
    if (rest) told.push({ ...finding, state: "changed", rest });
    else
      told.push({
        ...finding,
        ...(state === "open" ? {} : { state }),
        ...(since ? { since } : {}),
      });
  }
  if (!any) return findings;
  return withNew(
    told,
    found.map((one) => ({ ...one, ...answeredAs(one), again: true, added: true })),
  );
}

/** Whether anything that was read was changed, or a row added: what was checked
 * was checked without it. @param {Entry[]} entries */
export const changedAny = (entries) => entries.some((entry) => !("finding" in entry));

/**
 * @typedef {Finding & { state?: "changed" | "looked_at" | "open" | "holds" | "gone",
 *   rest?: boolean, since?: boolean, unsettled?: boolean, again?: boolean,
 *   added?: boolean }} Told
 */

/**
 * The counts without what a person has answered, and how many were changed and
 * how many left as read. What the check found again is counted from its answer,
 * so that it counts before its page is here.
 *
 * @param {Counts} counts Of the result as read.
 * @param {Told[]} told Those that have arrived, as `dealt` gives them.
 * @param {Checked} [again] What the check of tables found again.
 */
export function openCounts(counts, told, again) {
  const open = { ...counts };
  // `lost` are the sums that did not add up and can no longer be judged: open.
  const done = { changed: 0, left: 0, lost: 0 };
  const add = (
    /** @type {Exclude<keyof Counts, "gathered">} */ kind,
    /** @type {number} */ by,
  ) => {
    if (Object.hasOwn(open, kind)) open[kind] = Math.max(0, open[kind] + by);
  };
  for (const { replaces, was, finding, outcome } of again?.findings ?? []) {
    if (outcome === "kept") continue;
    if (!replaces && finding) add(finding.kind, 1);
    else if (was && (outcome === "holds" || outcome === "gone")) {
      add(was, -1);
      if (was !== "could_not_be_judged") done.changed += 1;
    } else if (was && finding && was !== finding.kind) {
      add(was, -1);
      add(finding.kind, 1);
      if (finding.kind === "could_not_be_judged") done.lost += 1;
    }
  }
  for (const { kind, state } of told) {
    // What holds or is gone was counted from the outcome above.
    if (!state || state === "holds" || state === "gone") continue;
    if (kind === "could_not_be_judged") continue;
    add(kind, -1);
    done[state === "changed" ? "changed" : "left"] += 1;
  }
  return { counts: open, ...done };
}

/**
 * The counts of the places there are to step through: those of the result as
 * read, with what the check found again. What was answered, or now holds, is
 * among them still; of what could not be judged nothing was claimed, and where
 * it holds it is gone.
 *
 * @param {Counts} counts Of the result as read.
 * @param {Checked} [again]
 * @returns {Counts}
 */
export function placeCounts(counts, again) {
  const all = { ...counts };
  const add = (
    /** @type {Exclude<keyof Counts, "gathered">} */ kind,
    /** @type {number} */ by,
  ) => {
    if (Object.hasOwn(all, kind)) all[kind] = Math.max(0, all[kind] + by);
  };
  for (const { replaces, was, finding, outcome } of again?.findings ?? []) {
    if (!replaces && finding) add(finding.kind, 1);
    else if (
      was === "could_not_be_judged" &&
      (outcome === "holds" || outcome === "gone")
    )
      add(was, -1);
    else if (was && finding && was !== finding.kind) {
      add(was, -1);
      add(finding.kind, 1);
    }
  }
  return all;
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

/** Whether all that was changed of a part is in tables that were checked again.
 * @param {Changes} changes */
export const elementChecked = ({ blocks, cells, rows, checked }) =>
  !blocks.size && [...cells.keys(), ...rows.keys()].every((one) => checked.has(one));

/**
 * What the part `element` is drawn with, or nothing where it was not changed.
 *
 * @param {Entry[]} entries @param {string} element
 * @param {Checked} [again] What was checked again.
 * @returns {Changes | undefined}
 */
export function changesOf(entries, element, again) {
  /** @type {Changes} */
  const found = {
    blocks: new Map(),
    cells: new Map(),
    rows: new Map(),
    checked: new Set(
      (again?.tables ?? []).flatMap((one) =>
        one.element === element ? [one.block] : [],
      ),
    ),
  };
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
