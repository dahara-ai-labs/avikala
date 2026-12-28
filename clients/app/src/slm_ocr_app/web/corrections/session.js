// The changes of one document in the browser (14.8): each is saved as it is made,
// can be taken back and made again while the page is open, and is put together with
// another window's where both saved.

import { history, merge } from "./model.js";
import { saver } from "./save.js";

/** @typedef {import("./model.js").Entry} Entry */

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when the changes or the saving are other.
 */
export function session({ send, key, id, changed }) {
  const kept = saver({ send, key, id, changed });
  let made = history([]);
  return {
    get state() {
      return kept.state;
    },
    get entries() {
      return made.entries;
    },
    get canUndo() {
      return made.canUndo;
    },
    get canRedo() {
      return made.canRedo;
    },
    async load() {
      await kept.load();
      made = history(kept.state.entries);
      changed();
    },
    /** @param {Entry[]} next */
    change(next) {
      made.change(next);
      return kept.keep(made.entries);
    },
    undo: () => kept.keep(made.undo()),
    redo: () => kept.keep(made.redo()),
    retry: () => kept.retry(),
    /** Put mine into what the other window saved; where both changed one thing,
     * theirs stays and mine is given back. @returns {Promise<Entry[]>} */
    async keepBoth() {
      const { status, base, theirs } = kept.state;
      if (status !== "conflict" || !theirs) return [];
      const together = merge(base, made.entries, theirs);
      made.change(together.entries);
      await kept.resolve(made.entries);
      return together.clashes;
    },
    async useTheirs() {
      const { status, theirs } = kept.state;
      if (status !== "conflict" || !theirs) return;
      made = history(theirs);
      await kept.resolve(theirs);
    },
  };
}
