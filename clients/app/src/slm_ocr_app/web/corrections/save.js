// Saving a document's corrections at once, without a button (14.8): the whole file
// each time, one request at a time, with the revision last seen. What could not be
// saved is kept and said; what another window saved first is never written over.

import { documentPath } from "../api.js";
import { alike } from "./model.js";

/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("../types.js").CorrectionsFile} CorrectionsFile */

/**
 * `unread` where the file kept cannot be had, so that nothing is saved over it;
 * `conflict` where another window saved, until the person has said what to keep;
 * `stale` where the document was read again, so that these are of a reading that
 * is no longer shown.
 *
 * @typedef {object} State
 * @property {"loading" | "idle" | "saving" | "saved" | "failed" | "conflict" | "unread"
 *   | "stale"} status
 * @property {Entry[]} entries As they stand here, saved or not.
 * @property {Entry[]} base As they are kept, as far as is known.
 * @property {Entry[]} [theirs] What another window saved.
 * @property {string} [message]
 * @property {boolean} [silent] Whether it failed for want of an answer.
 * @property {boolean} unsaved
 */

const SILENT = "The app does not answer, so the change is not saved yet.";
const UNLOADED = "What you changed before could not be loaded, so it is not shown.";
const AGAIN =
  "The document was read again since these changes were made, so they are not saved.";

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when the state is another.
 */
export function saver({ send, key, id, changed }) {
  const path = `${documentPath(id)}/corrections`;
  let token = key;
  /** @type {CorrectionsFile | undefined} */
  let file;
  /** @type {State} */
  const state = {
    status: "loading",
    entries: [],
    base: [],
    unsaved: false,
  };
  /** @type {Promise<void> | undefined} */
  let going;
  /** @type {Entry[] | undefined} What a save whose answer did not arrive sent. */
  let sent;

  /** @param {Partial<State>} next */
  function now(next) {
    Object.assign(state, { silent: false }, next);
    changed();
  }

  /** @param {RequestInit} [init] */
  async function call(init) {
    const answer = await send(path, {
      ...init,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init ? { "Content-Type": "application/json" } : {}),
      },
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    const body = await answer.json().catch(() => ({}));
    return { status: answer.status, body };
  }

  /** @param {CorrectionsFile} other */
  const sameReading = (other) =>
    other.document === file?.document && other.result === file?.result;

  async function load() {
    now({ status: "loading", message: undefined });
    try {
      const { status, body } = await call();
      if (status !== 200 || !Array.isArray(body.corrections))
        return now({
          status: "unread",
          message: [UNLOADED, body.error ?? ""].join(" ").trim(),
        });
      file = body;
      const entries = /** @type {CorrectionsFile} */ (body).corrections;
      now({ status: "idle", base: entries, entries, message: undefined });
    } catch {
      now({ status: "unread", message: UNLOADED, silent: true });
    }
  }

  // Sends until what is kept is what stands here, or it cannot be.
  async function sendAll() {
    while (file && state.entries !== state.base) {
      const entries = state.entries;
      now({ status: "saving", message: undefined });
      let answer;
      try {
        answer = await call({
          method: "PUT",
          body: JSON.stringify({ ...file, corrections: entries }),
        });
      } catch {
        sent = entries;
        return now({ status: "failed", message: SILENT, silent: true });
      }
      const { status, body } = answer;
      if (status === 409 && body.current) {
        const current = /** @type {CorrectionsFile} */ (body.current);
        if (!sameReading(current)) return now({ status: "stale", message: body.error });
        // What is kept is what was sent: it was saved, and only the answer lost.
        const own = [sent, entries].some(
          (list) => list && alike(list, current.corrections),
        );
        file = current;
        sent = undefined;
        if (own) {
          state.base = alike(current.corrections, state.entries)
            ? state.entries
            : current.corrections;
          continue;
        }
        return now({
          status: "conflict",
          theirs: current.corrections,
          message: body.error,
        });
      }
      if (status !== 200 || typeof body.revision !== "number") {
        sent = entries;
        return now({ status: "failed", message: body.error ?? SILENT });
      }
      file = { .../** @type {CorrectionsFile} */ (file), revision: body.revision };
      sent = undefined;
      state.base = entries;
    }
    if (file) now({ status: "saved", unsaved: false });
  }

  function flush() {
    going ??= sendAll().finally(() => {
      going = undefined;
    });
    return going;
  }

  return {
    state,
    load,
    /** @param {string | null} key */
    use(key) {
      token = key;
    },
    /** Whether what is kept is still of the reading that was loaded. */
    async check() {
      if (!file) return;
      try {
        const { status, body } = await call();
        if (status === 200 && body.document && !sameReading(body))
          now({ status: "stale", message: AGAIN });
      } catch {
        // Said when something is next saved.
      }
    },
    /** Keep these in place of what is kept. @param {Entry[]} entries */
    keep(entries) {
      now({ entries, unsaved: entries !== state.base });
      if (state.status === "conflict" || state.status === "stale" || !file)
        return Promise.resolve();
      return flush();
    },
    /** Send again what could not be saved. */
    retry() {
      return state.status === "failed" ? flush() : Promise.resolve();
    },
    /** After another window saved first: keep these, over what it saved.
     * @param {Entry[]} entries */
    resolve(entries) {
      if (state.status !== "conflict") return Promise.resolve();
      state.base = state.theirs ?? [];
      now({ status: "idle", theirs: undefined, entries, unsaved: true });
      return flush();
    },
  };
}
