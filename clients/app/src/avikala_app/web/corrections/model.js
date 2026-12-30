// What a person puts in place of what was read (C317), as entries of the file that
// keeps it: one for each place that was changed, row that was added and finding
// that was looked at and left. Every change gives a new list and leaves the one it
// was made from, so that a change is taken back by going to the list before.

import { cellAt } from "../table/grid.js";

/** @typedef {import("../types.js").Place} Place */
/** @typedef {import("../types.js").Table} Table */
/** @typedef {import("../types.js").Correction} Correction */
/** @typedef {import("../types.js").RowAdded} RowAdded */
/** @typedef {import("../types.js").LookedAt} LookedAt */
/** @typedef {Correction | RowAdded | LookedAt} Entry */
/** @typedef {import("../types.js").Finding} Finding */

/** @param {Place} place */
const placeKey = ({ element, block, row, column }) =>
  JSON.stringify([element, block, row ?? null, column ?? null]);

/** What an entry is about: the file has one of each. @param {Entry} entry */
export function about(entry) {
  if ("place" in entry) return `place ${placeKey(entry.place)}`;
  if ("row_added" in entry) return `row ${entry.row_added.id}`;
  return `finding ${entry.finding}`;
}

/** The correction at a place, if it was changed.
 * @param {Entry[]} entries @param {Place} place */
export function correctionAt(entries, place) {
  const sought = placeKey(place);
  return /** @type {Correction | undefined} */ (
    entries.find((entry) => "place" in entry && placeKey(entry.place) === sought)
  );
}

/**
 * The entries with `now` at a place. What was first read there is kept, whatever
 * is passed as `read` after; putting that back takes the entry out.
 *
 * @param {Entry[]} entries @param {Place} place @param {string} read
 * @param {string} now @param {string} at
 * @returns {Entry[]}
 */
export function put(entries, place, read, now, at) {
  const held = correctionAt(entries, place);
  const first = held ? held.read : read;
  if (now === first) return entries.filter((entry) => entry !== held);
  const made = { place, read: first, now, at };
  if (!held) return [...entries, made];
  return entries.map((entry) => (entry === held ? made : entry));
}

/** The rows added to a table, in the order of the file.
 * @param {Entry[]} entries @param {string} element @param {number} block
 * @returns {RowAdded[]} */
export const addedRows = (entries, element, block) =>
  /** @type {RowAdded[]} */ (
    entries.filter(
      (entry) =>
        "row_added" in entry &&
        entry.row_added.element === element &&
        entry.row_added.block === block,
    )
  );

/** An ID for an added row that no other window of the document gives, as each
 * knows nothing of what the others added. */
const newRowId = () =>
  `r${Array.from(crypto.getRandomValues(new Uint8Array(12)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("")}`;

/** @param {Entry[]} list @param {string | undefined} id */
const rowIndex = (list, id) =>
  list.findIndex((entry) => "row_added" in entry && entry.row_added.id === id);

/**
 * Rows before the same one stand in the order of the file, so a new one is put
 * last, or next to the added row that it is to stand beside.
 *
 * @param {Entry[]} entries @param {{ element: string, block: number, before: number }} place
 * @param {string[]} now A text for each column of the table. @param {string} at
 * @param {{ ahead?: string, behind?: string }} [beside] The added row that it
 *   stands above, or below.
 */
export function addRow(entries, place, now, at, beside = {}) {
  const id = newRowId();
  const made = { row_added: { id, ...place }, now, at };
  const [ahead, behind] = [beside.ahead, beside.behind].map((one) =>
    rowIndex(entries, one),
  );
  const next = [.../** @type {Entry[]} */ (entries)];
  next.splice(ahead >= 0 ? ahead : behind >= 0 ? behind + 1 : next.length, 0, made);
  return { entries: next, id };
}

/**
 * `list` with each row that only `mine` adds ahead of the row that follows it
 * there, where the two stand before the same one.
 *
 * @param {Entry[]} list @param {Entry[]} mine @param {Set<string>} new_
 */
function beside(list, mine, new_) {
  const slot = (/** @type {RowAdded} */ { row_added: { element, block, before } }) =>
    JSON.stringify([element, block, before]);
  const next = [...list];
  // From the last, so that a row is placed before those that follow it.
  for (let number = mine.length - 1; number >= 0; number -= 1) {
    const row = mine[number];
    if (!("row_added" in row) || !new_.has(row.row_added.id)) continue;
    const after = mine
      .slice(number + 1)
      .find(
        (one) =>
          "row_added" in one &&
          slot(one) === slot(row) &&
          rowIndex(next, one.row_added.id) >= 0,
      );
    if (!after || !("row_added" in after)) continue;
    next.splice(rowIndex(next, row.row_added.id), 1);
    next.splice(rowIndex(next, after.row_added.id), 0, row);
  }
  return next;
}

/** @param {Entry[]} entries @param {string} id @param {string[]} now @param {string} at */
export const changeRow = (entries, id, now, at) =>
  entries.map((entry) =>
    "row_added" in entry && entry.row_added.id === id ? { ...entry, now, at } : entry,
  );

/** @param {Entry[]} entries @param {string} id */
export const removeRow = (entries, id) =>
  entries.filter((entry) => !("row_added" in entry && entry.row_added.id === id));

/** The entries with a finding looked at and left as it is ("Right as read").
 * @param {Entry[]} entries @param {string} finding @param {string} at
 * @returns {Entry[]} */
export function lookAt(entries, finding, at) {
  if (entries.some((entry) => "finding" in entry && entry.finding === finding))
    return entries;
  return [...entries, { finding, looked_at: true, at }];
}

/**
 * @typedef {object} Index What was done, looked up by where it was done: a
 *   document can have very many findings and very many changes.
 * @property {Map<string, import("../types.js").Correction[]>} places By element.
 * @property {RowAdded[]} rows
 * @property {Set<string>} left The findings looked at and left.
 */

/** @type {WeakMap<Entry[], Index>} */
const indexes = new WeakMap();

/** @param {Entry[]} entries @returns {Index} */
function indexed(entries) {
  let index = indexes.get(entries);
  if (index) return index;
  index = { places: new Map(), rows: [], left: new Set() };
  for (const entry of entries) {
    if ("finding" in entry) index.left.add(entry.finding);
    else if ("row_added" in entry) index.rows.push(entry);
    else {
      const found = index.places.get(entry.place.element);
      if (found) found.push(entry);
      else index.places.set(entry.place.element, [entry]);
    }
  }
  indexes.set(entries, index);
  return index;
}

/** @typedef {(element: string, block: number) => Table | undefined} TableAt */

/** Whether the change at `place`, which names its cell by where it starts, is of
 * the row and column named; `null` stands for any.
 * @param {Place} place @param {number | null} row @param {number | null} column
 * @param {Table | undefined} table */
function reaches(place, row, column, table) {
  if (place.row === undefined || place.column === undefined) return false;
  const cell = table && cellAt(table, place.row, place.column);
  const within = (
    /** @type {number | null} */ named,
    /** @type {number} */ from,
    /** @type {number} */ span,
  ) => named === null || (named >= from && named < from + span);
  return (
    within(row, place.row, cell?.row_span ?? 1) &&
    within(column, place.column, cell?.column_span ?? 1)
  );
}

/**
 * Whether what was changed answers a finding: a row that is missing by a row added
 * where it is missing, and no other change; cells and rows that it names when all
 * of them were changed; a text or a part by a change of it; and a table as a
 * whole by no change of one place. Nothing answers what could not be judged, of
 * which nothing is claimed.
 *
 * @param {Finding} finding
 * @param {Index} index
 * @param {TableAt | undefined} tableAt
 */
function answered(finding, index, tableAt) {
  const { element, block, rows, columns, missing_above } = finding;
  if (finding.kind === "could_not_be_judged" || element === undefined) return false;
  if (missing_above && rows?.length) {
    const before = Math.min(...rows);
    return index.rows.some(
      ({ row_added: added }) =>
        added.element === element &&
        added.block === (block ?? 1) &&
        added.before === before,
    );
  }
  const changed = (index.places.get(element) ?? [])
    .map((entry) => entry.place)
    .filter((place) => block === undefined || place.block === block);
  if (!changed.length) return false;
  if (!rows?.length && !columns?.length)
    return changed.some(
      (place) => place.row === undefined && !tableAt?.(element, place.block),
    );
  const table = block === undefined ? undefined : tableAt?.(element, block);
  return (rows?.length ? rows : [null]).every((row) =>
    (columns?.length ? columns : [null]).every((column) =>
      changed.some((place) => reaches(place, row, column, table)),
    ),
  );
}

/**
 * Whether anything that a finding names was changed, if not all of it.
 *
 * @param {Finding} finding @param {Entry[]} entries @param {TableAt} [tableAt]
 */
export function touches(finding, entries, tableAt) {
  const { element, block, rows, columns, missing_above } = finding;
  if (element === undefined) return false;
  const index = indexed(entries);
  const changed = (index.places.get(element) ?? [])
    .map((entry) => entry.place)
    .filter((place) => block === undefined || place.block === block);
  if (!rows?.length && !columns?.length)
    // As in `answered`, a change of one place is no change of a table as a whole.
    return changed.some((place) => !tableAt?.(element, place.block));
  if (missing_above && rows?.length && answered(finding, index, tableAt)) return true;
  const table = block === undefined ? undefined : tableAt?.(element, block);
  return (rows?.length ? rows : [null]).some((row) =>
    (columns?.length && !missing_above ? columns : [null]).some((column) =>
      changed.some((place) => reaches(place, row, column, table)),
    ),
  );
}

/** Whether the part, or the block, that a finding is on was changed, in any place
 * of it. @param {Finding} finding @param {Entry[]} entries */
export function changedOn(finding, entries) {
  const { element, block } = finding;
  if (element === undefined) return false;
  const index = indexed(entries);
  const on = (/** @type {number} */ one) => block === undefined || one === block;
  return (
    (index.places.get(element) ?? []).some((entry) => on(entry.place.block)) ||
    index.rows.some(
      ({ row_added: added }) => added.element === element && on(added.block),
    )
  );
}

/**
 * Where a mark stands with a person: their change of what it names, their word
 * that it is right as read, or neither. A change is not checked again here.
 *
 * @param {Finding} finding @param {Entry[]} entries @param {TableAt} [tableAt]
 * @returns {"open" | "changed" | "looked_at"}
 */
export function stateOf(finding, entries, tableAt) {
  const index = indexed(entries);
  if (answered(finding, index, tableAt)) return "changed";
  const left = finding.kind !== "could_not_be_judged" && index.left.has(finding.id);
  return left ? "looked_at" : "open";
}

/** An entry as text, whatever the order of its fields. @param {unknown} value
 * @returns {string} */
const written = (value) =>
  JSON.stringify(value, (_, held) =>
    held && typeof held === "object" && !Array.isArray(held)
      ? Object.fromEntries(Object.entries(held).sort())
      : held,
  );

const same = (/** @type {unknown} */ a, /** @type {unknown} */ b) =>
  a === b || (a !== undefined && b !== undefined && written(a) === written(b));

/**
 * `list` without the entries that are written as one of `out`: each such place
 * holds again what `base` holds there, or nothing. The same list where it holds
 * none of them.
 *
 * @param {Entry[]} list @param {Entry[]} out @param {Entry[]} base
 * @returns {Entry[]}
 */
export function setBack(list, out, base) {
  if (!list.some((entry) => out.some((one) => same(one, entry)))) return list;
  const was = new Map(base.map((entry) => [about(entry), entry]));
  return list.flatMap((entry) => {
    if (!out.some((one) => same(one, entry))) return [entry];
    const held = was.get(about(entry));
    return held ? [held] : [];
  });
}

/** Whether two lists hold the same entries, in whatever order.
 * @param {Entry[]} a @param {Entry[]} b */
export function alike(a, b) {
  if (a.length !== b.length) return false;
  const held = new Map(b.map((entry) => [about(entry), written(entry)]));
  return a.every((entry) => held.get(about(entry)) === written(entry));
}

/** The changes of this session, to be taken back and made again.
 * @param {Entry[]} start */
export function history(start) {
  /** @type {Entry[][]} */
  let before = [];
  /** @type {Entry[][]} */
  let after = [];
  let entries = start;
  /** Without the steps that would change nothing, going from what stands now.
   * @param {Entry[][]} steps The nearest last. */
  const apart = (steps) => {
    let last = entries;
    return steps
      .toReversed()
      .filter((step) => {
        if (alike(step, last)) return false;
        last = step;
        return true;
      })
      .toReversed();
  };
  return {
    get entries() {
      return entries;
    },
    get canUndo() {
      return before.length > 0;
    },
    get canRedo() {
      return after.length > 0;
    },
    /** @param {Entry[]} next */
    change(next) {
      if (same(next, entries)) return;
      before.push(entries);
      after = [];
      entries = next;
    },
    undo() {
      const last = before.pop();
      if (last) {
        after.push(entries);
        entries = last;
      }
      return entries;
    },
    redo() {
      const next = after.pop();
      if (next) {
        before.push(entries);
        entries = next;
      }
      return entries;
    },
    /** Put every step onto what another has saved, so that taking back and making
     * again touch only what was done here.
     * @param {(step: Entry[]) => Entry[]} onto */
    rebase(onto) {
      entries = onto(entries);
      before = apart(before.map(onto));
      after = apart(after.map(onto));
      return entries;
    },
  };
}

/**
 * What another window saved with what was changed here put into it, from the file
 * both started at. Where both changed one thing, theirs stays and what was done
 * here is among the clashes, so that neither is lost unseen.
 *
 * @typedef {object} Clash
 * @property {Entry} entry What was put here; where it was taken out here, what had
 *   been there.
 * @property {boolean} removed
 *
 * @param {Entry[]} base @param {Entry[]} mine @param {Entry[]} theirs
 * @returns {{ entries: Entry[], clashes: Clash[] }}
 */
export function merge(base, mine, theirs) {
  const byWhat = (/** @type {Entry[]} */ list) =>
    new Map(list.map((entry) => [about(entry), entry]));
  const [was, kept] = [byWhat(base), byWhat(theirs)];
  const made = byWhat(mine);
  const entries = byWhat(theirs);
  /** @type {Clash[]} */
  const clashes = [];
  for (const what of new Set([...was.keys(), ...made.keys()])) {
    const [from, my, their] = [was.get(what), made.get(what), kept.get(what)];
    if (same(my, from) || same(my, their)) continue;
    if (!same(their, from))
      clashes.push({ entry: /** @type {Entry} */ (my ?? from), removed: !my });
    else if (my) entries.set(what, my);
    else entries.delete(what);
  }
  const added = new Set(
    mine.flatMap((entry) =>
      "row_added" in entry && !kept.has(about(entry)) && entries.has(about(entry))
        ? [entry.row_added.id]
        : [],
    ),
  );
  return { entries: beside([...entries.values()], mine, added), clashes };
}
