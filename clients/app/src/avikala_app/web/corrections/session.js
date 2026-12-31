// The changes of one document in the browser (14.8): each is saved as it is made,
// can be taken back and made again while the page is open, and is put together with
// another window's where both saved.

import { refuse } from "./held.js";
import { history, merge, setBack } from "./model.js";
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
  const kept = saver({ send, key, id, changed: () => tell(), aside });
  let made = history([]);

  /**
   * Take what the app does not keep out of every step, so that neither undo nor
   * redo brings it back, and note what went of what stands: also where the
   * document has been left.
   *
   * @param {import("./save.js").Refused[]} refused @param {Entry[]} base
   */
  function aside(refused, base) {
    const stood = new Set(made.entries);
    const out = refused.map(({ entry }) => entry);
    const entries = made.rebase((step) => setBack(step, out, base));
    refuse(
      id,
      refused.filter(({ entry }) => stood.has(entry)),
    );
    return entries;
  }

  /** @type {Promise<boolean> | undefined} */
  let loading;
  // Whether a look was asked for while the file is fetched.
  let look = false;

  /** The file, fetched once more where what came may be of the reading before;
   * whether it was of another. */
  async function fetched() {
    let another = false;
    for (;;) {
      look = false;
      await kept.load();
      // Asked for while the document was read: by now there may be something.
      if (look && kept.state.status === "none") continue;
      made = history(kept.state.entries);
      tell();
      if (!look || !(await kept.check())) return another;
      made = history([]);
      tell();
      another = true;
    }
  }

  // One at a time: a second would put aside what was done since the first.
  function load() {
    loading ??= fetched().finally(() => {
      loading = undefined;
      // What was held back while it was fetched can be offered now.
      tell();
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
    /** The fetching that is under way, which resolves to whether it was found
     * that another reading had ended meanwhile. */
    get fetching() {
      return loading;
    },
    /** Shown again, after what showed it was left: who is told from now on, and
     * with which key. @param {string | null} key @param {() => void} changed */
    use(key, changed) {
      tell = changed;
      kept.use(key);
    },
    /** See that what is kept is still of the reading these are of; whether it was
     * of another, and was loaded anew. */
    async check() {
      // What is on its way may be of the reading before: looked at once here.
      if (loading) {
        look = true;
        return loading;
      }
      if (!(await kept.check())) return false;
      made = history([]);
      tell();
      await load();
      return true;
    },
    /** See that what stands here is what the app keeps, at the same revision.
     * See `renew` of the saving. */
    async renew() {
      await loading;
      await kept.settled();
      const found = await kept.renew();
      if (found === "renewed") {
        made = history(kept.state.entries);
        tell();
      }
      return found;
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
    retry: () =>
      kept.state.status === "unread" ? load().then(() => undefined) : kept.retry(),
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
