// What a person puts in place of what was read (C317), as entries of the file that
// keeps it: one for each place that was changed, row that was added and finding
// that was looked at and left. Every change gives a new list and leaves the one it
// was made from, so that a change is taken back by going to the list before.

/** @typedef {import("../types.js").Place} Place */
/** @typedef {import("../types.js").Correction} Correction */
/** @typedef {import("../types.js").RowAdded} RowAdded */
/** @typedef {import("../types.js").LookedAt} LookedAt */
/** @typedef {Correction | RowAdded | LookedAt} Entry */
/** @typedef {import("../types.js").Finding} Finding */

/** @param {Place} place */
const placeKey = ({ element, block, row, column }) =>
  JSON.stringify([element, block, row ?? null, column ?? null]);

/** What an entry is about: the file has one of each. @param {Entry} entry */
function about(entry) {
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

/** @param {Entry[]} entries @param {{ element: string, block: number, before: number }} place
 * @param {string[]} now A text for each column of the table. @param {string} at */
export function addRow(entries, place, now, at) {
  // Above every number in use, so that no ID is that of a row that is there.
  const last = entries.reduce((most, entry) => {
    const number = "row_added" in entry ? /^a(\d+)$/.exec(entry.row_added.id) : null;
    return number ? Math.max(most, Number(number[1])) : most;
  }, 0);
  const id = `a${last + 1}`;
  const made = { row_added: { id, ...place }, now, at };
  return { entries: /** @type {Entry[]} */ ([...entries, made]), id };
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

/** Whether an entry changes what a finding is about. @param {Finding} finding */
const changes = (finding) => (/** @type {Entry} */ entry) => {
  const { element, block = 1, rows, columns, missing_above } = finding;
  if ("finding" in entry || element === undefined) return false;
  if ("row_added" in entry) {
    const added = entry.row_added;
    return (
      Boolean(missing_above) &&
      added.element === element &&
      added.block === block &&
      added.before === Math.min(...(rows ?? []))
    );
  }
  const { place } = entry;
  if (place.element !== element) return false;
  if (finding.block !== undefined && place.block !== block) return false;
  if (rows && !rows.includes(/** @type {number} */ (place.row))) return false;
  return !columns || columns.includes(/** @type {number} */ (place.column));
};

/**
 * Where a mark stands with a person: their change of its place, their word that it
 * is right as read, or neither. A change is not checked again here.
 *
 * @param {Finding} finding @param {Entry[]} entries
 * @returns {"open" | "changed" | "looked_at"}
 */
export function stateOf(finding, entries) {
  if (entries.some(changes(finding))) return "changed";
  const left = entries.some(
    (entry) => "finding" in entry && entry.finding === finding.id,
  );
  return left ? "looked_at" : "open";
}

const same = (/** @type {unknown} */ a, /** @type {unknown} */ b) =>
  JSON.stringify(a) === JSON.stringify(b);

/** The changes of this session, to be taken back and made again.
 * @param {Entry[]} start */
export function history(start) {
  /** @type {Entry[][]} */
  const before = [];
  /** @type {Entry[][]} */
  const after = [];
  let entries = start;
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
      after.length = 0;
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
  };
}

/**
 * What another window saved with what was changed here put into it, from the file
 * both started at. Where both changed one thing, theirs stays and mine is among
 * the clashes, so that neither is lost unseen; a clash where I took an entry out
 * is theirs as I had it before.
 *
 * @param {Entry[]} base @param {Entry[]} mine @param {Entry[]} theirs
 * @returns {{ entries: Entry[], clashes: Entry[] }}
 */
export function merge(base, mine, theirs) {
  const byWhat = (/** @type {Entry[]} */ list) =>
    new Map(list.map((entry) => [about(entry), entry]));
  const [was, kept] = [byWhat(base), byWhat(theirs)];
  const made = byWhat(mine);
  const entries = byWhat(theirs);
  /** @type {Entry[]} */
  const clashes = [];
  for (const what of new Set([...was.keys(), ...made.keys()])) {
    const [from, my, their] = [was.get(what), made.get(what), kept.get(what)];
    if (same(my, from) || same(my, their)) continue;
    if (!same(their, from)) clashes.push(/** @type {Entry} */ (my ?? from));
    else if (my) entries.set(what, my);
    else entries.delete(what);
  }
  return { entries: [...entries.values()], clashes };
}
