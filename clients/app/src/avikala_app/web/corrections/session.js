// The changes of one document in the browser (14.8): each is saved as it is made,
// can be taken back and made again while the page is open, and is put together with
// another window's where both saved.

import { history, merge } from "./model.js";
import { saver } from "./save.js";

/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("./model.js").Clash} Clash */

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when the changes or the saving are other.
 */
export function session({ send, key, id, changed }) {
  let tell = changed;
  const kept = saver({ send, key, id, changed: () => tell() });
  let made = history([]);

  /** @type {Promise<void> | undefined} */
  let loading;

  // One at a time: a second would put aside what was done since the first.
  function load() {
    loading ??= kept
      .load()
      .then(() => {
        made = history(kept.state.entries);
        tell();
      })
      .finally(() => {
        loading = undefined;
      });
    return loading;
  }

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
    load,
    /** Shown again, after what showed it was left: who is told from now on, and
     * with which key. @param {string | null} key @param {() => void} changed */
    use(key, changed) {
      tell = changed;
      kept.use(key);
    },
    /** See that what is kept is still of the reading these are of; whether it was
     * of another, and was loaded anew. */
    async check() {
      if (!(await kept.check())) return false;
      made = history([]);
      tell();
      await load();
      return true;
    },
    settled: () => kept.settled(),
    stamp: () => kept.stamp(),
    maybe: () => kept.maybe(),
    drop: () => kept.drop(),
    onDisk: () => kept.onDisk(),
    /** @param {Entry[]} next */
    change(next) {
      made.change(next);
      return kept.keep(made.entries);
    },
    undo: () => kept.keep(made.undo()),
    redo: () => kept.keep(made.redo()),
    /** Try again what did not work: the fetching, or the saving. */
    retry: () => (kept.state.status === "unread" ? load() : kept.retry()),
    /**
     * Put mine into what the other window saved; where both changed one thing,
     * theirs stays and mine is given back, before anything is sent.
     *
     * @param {(clashes: Clash[]) => void} [said]
     * @returns {Promise<Clash[]>}
     */
    async keepBoth(said) {
      const { status, base, theirs } = kept.state;
      if (status !== "conflict" || !theirs) return [];
      const { clashes } = merge(base, made.entries, theirs);
      // Every step is put onto what they saved, so that none takes it away.
      made.rebase((step) => merge(base, step, theirs).entries);
      said?.(clashes);
      await kept.resolve(made.entries);
      return clashes;
    },
    /** @param {() => void} [said] */
    async useTheirs(said) {
      const { status, theirs } = kept.state;
      if (status !== "conflict" || !theirs) return;
      made = history(theirs);
      said?.();
      await kept.resolve(theirs);
    },
  };
}
