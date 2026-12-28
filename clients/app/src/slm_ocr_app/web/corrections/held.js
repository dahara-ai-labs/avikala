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
 * @typedef {object} Note What became of a clash with another window, which stays
 *   until the person closes it, also after the document is left and opened again.
 * @property {boolean} threw Whether the person chose what the other window saved
 *   in place of their own.
 * @property {import("./model.js").Clash[]} clashes What was here and is not kept.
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

/** Whether any note names what is nowhere else. */
export const anyNote = () => [...notes.values()].some((note) => note.clashes.length);
