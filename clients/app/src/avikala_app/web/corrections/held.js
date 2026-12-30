// What is not on the disk yet outlives the view it was made in (14.8): leaving a
// document with a save that failed, waits or has not come back keeps it here, the
// list of documents says so, and the document takes it up again when it is opened.

/** @typedef {ReturnType<typeof import("./session.js").session>} Session */

/** @type {Map<string, { name: string, kept: Session }>} By the document's ID. */
const held = new Map();
/** @type {Set<() => void>} */
const told = new Set();

const tell = () => {
  for (const one of told) one();
};

/**
 * Keep what a view that is left has not saved; nothing where all of it is.
 *
 * @param {string} id
 * @param {string} name Of the document.
 * @param {string | null} key
 * @param {Session} kept
 */
export function hold(id, name, key, kept) {
  if (!kept.state.unsaved) return;
  held.set(id, { name, kept });
  kept.use(key, () => {
    if (!kept.state.unsaved) held.delete(id);
    tell();
  });
  tell();
}

/** What was held of a document, which its view takes up. @param {string} id */
export function take(id) {
  const found = held.get(id);
  if (!found) return undefined;
  held.delete(id);
  tell();
  return found.kept;
}

/** Let go of all that is held of a document, as it is deleted.
 * @param {string} id */
export function forget(id) {
  notes.delete(id);
  if (held.delete(id)) tell();
}

// Those that this window is deleting, or may have deleted where no answer came:
// what goes with them goes on the person's word, and is not said. Each with
// whether its delete is still on its way.
/** @type {Map<string, boolean>} */
const ordered = new Map();

/** These are to be deleted, as the person said. @param {string[]} ids */
export function ordering(ids) {
  for (const id of ids) ordered.set(id, true);
}

/** The app has said what became of them. @param {string[]} ids */
export function answered(ids) {
  for (const id of ids) ordered.delete(id);
}

/** No answer came: they may have been deleted. @param {string[]} ids */
export function unanswered(ids) {
  for (const id of ids) if (ordered.has(id)) ordered.set(id, false);
}

/** The app has these: a delete of theirs that got no answer did not happen.
 * @param {string[]} ids */
export function stillThere(ids) {
  for (const id of ids) if (ordered.get(id) === false) ordered.delete(id);
}

/** @param {string} id */
export const isOrdered = (id) => ordered.has(id);

// The names of those that were deleted with a change that was not saved, by
// their ID: kept here, so that going to another page does not take the word away.
/** @type {Map<string, string>} */
const went = new Map();

/**
 * Let go of what is held of documents that the app says were deleted; the names
 * of those of which something was not saved, which are said until closed.
 *
 * @param {string[]} ids
 */
export function forgetDeleted(ids) {
  const lost = [];
  for (const id of ids) {
    const found = held.get(id);
    if (found && !ordered.has(id)) {
      lost.push(found.name);
      went.set(id, found.name);
    }
    forget(id);
  }
  return lost;
}

/** What went with a deleted document and is not closed yet: ID and name. */
export const wentWith = () => [...went];

/** @param {string} id */
export function closeWent(id) {
  went.delete(id);
}

/** The documents with changes that are not saved, and whether they are on their
 * way. */
export const notSaved = () =>
  Array.from(held, ([id, { name, kept }]) => ({
    id,
    name,
    saving: kept.state.status === "saving",
  }));

/** Be told when that list changes. @param {() => void} one @returns {() => void} */
export function onNotSaved(one) {
  told.add(one);
  return () => told.delete(one);
}

/**
 * @typedef {object} Lost What was not saved, for a note.
 * @property {unknown} words Where it was and what it was, as the page says it.
 * @property {string} text What the person had put there, to be copied; empty where
 *   there is none.
 */

/**
 * @typedef {object} Note What became of changes that are not kept as they were
 *   made, which stays until the person closes it, also after the document is left
 *   and opened again.
 * @property {boolean} answered Whether a clash with another window was answered.
 * @property {boolean} threw Whether the person chose what the other window saved
 *   in place of their own.
 * @property {import("./model.js").Clash[]} clashes What was here and is not kept.
 * @property {Lost[]} gone What was not saved of a reading that was replaced.
 * @property {NotKept[]} refused What the app would not keep.
 */

/**
 * @typedef {import("./save.js").Refused & { text: string }} NotKept An entry
 *   that the app would not keep, with what the person had put, to be copied;
 *   empty for an answer.
 */

/** @type {Map<string, Note>} By the document's ID. */
const notes = new Map();

/** @param {string} id */
export const noteOf = (id) => notes.get(id);

/** @param {string} id @param {Note | undefined} note */
export function setNote(id, note) {
  if (note) notes.set(id, note);
  else notes.delete(id);
}

/** Note what the app would not keep of a document; a note that is still open
 * keeps what it says.
 * @param {string} id @param {import("./save.js").Refused[]} more */
export function refuse(id, more) {
  if (!more.length) return;
  const before = notes.get(id) ?? {
    answered: false,
    threw: false,
    clashes: [],
    gone: [],
    refused: [],
  };
  const added = more.map((one) => ({ ...one, text: putBy(one.entry) }));
  notes.set(id, { ...before, refused: [...before.refused, ...added] });
  tell();
}

/** What a person had put, as text. @param {import("./model.js").Entry} entry */
const putBy = (entry) =>
  "finding" in entry ? "" : "row_added" in entry ? entry.now.join("\t") : entry.now;

/** The documents of which the app would not keep something, said until the
 * note is closed. */
export const notKept = () =>
  [...notes].filter(([, note]) => note.refused.length).map(([id]) => id);

/** Whether a note names what is nowhere else. @param {Note | undefined} note */
export const onlyThere = (note) =>
  Boolean(note?.clashes.length || note?.gone.length || note?.refused.length);

/** Whether any note names what is nowhere else. */
export const anyNote = () => [...notes.values()].some(onlyThere);
