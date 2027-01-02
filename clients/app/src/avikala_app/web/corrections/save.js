// Saving a document's corrections at once, without a button (14.8): the whole file
// each time, one request at a time, with the revision last seen. What could not be
// saved is kept and said; what another window saved first is never written over.
//
// Where an answer does not come, it is not known whether the file was written, and
// nothing is called saved until the file has been asked. Each save names itself in
// the file (`sends`), so that the window knows its own writes among what it finds.

import { documentPath } from "../api.js";
import { alike } from "./model.js";

/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("../types.js").CorrectionsFile} CorrectionsFile */

/**
 * `unread` where the file kept cannot be had, so that nothing is saved over it;
 * `none` where nothing is read of the document that could be corrected;
 * `conflict` where another window saved, until the person has said what to keep;
 * `stale` where the document was read again, so that these are of a reading that
 * is no longer shown; `deleted` where the app says that the document was.
 *
 * @typedef {object} Refused An entry that the app will not keep.
 * @property {Entry} entry
 * @property {string} why In words.
 */

/**
 * @typedef {object} State
 * @property {"loading" | "idle" | "saving" | "saved" | "failed" | "conflict" | "unread"
 *   | "none" | "stale" | "deleted"} status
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
const ABSENT = "The document is not there just now, so the change is not saved yet.";
const OTHER =
  "Corrections were saved from another window since this one loaded them, so these were not saved.";

// How many of the last saves the file names, as its schema allows.
const SENDS = 32;

const newToken = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(12)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when the state is another.
 * @param {(refused: Refused[], base: Entry[]) => Entry[]} [options.aside] Take
 *   what the app named as not kept out of what stands here, and give what
 *   stands then.
 */
export function saver({ send, key, id, changed, aside }) {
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
  // Let go of with the reading that these are of: nothing more is sent.
  let dropped = false;
  /** @type {{ id: string, entries: Entry[] }[]} The saves whose outcome is not
   * known, the oldest first. */
  let doubtful = [];
  // The save that is on its way: until it is answered, nothing is known to be
  // kept, whatever stands here.
  /** @type {Entry[] | undefined} */
  let flying;

  /** @param {Partial<State>} next */
  function now(next) {
    Object.assign(state, { silent: false }, next);
    changed();
  }

  /** @param {RequestInit} [init] @param {string} [query] */
  async function call(init, query = "") {
    const answer = await send(`${path}${query}`, {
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

  /** Whether the answer says that there is nothing to correct: the document is
   * being read, or nothing of it was. @param {number} status
   * @param {{ current?: unknown }} body */
  const nothingThere = (status, body) =>
    status === 204 || (status === 409 && !body.current);

  /** Whether the document is not there: deleted, or just not now. */
  const absent = (/** @type {number} */ status) => status === 404 || status === 410;

  /** @param {CorrectionsFile} other */
  const sameReading = (other) =>
    other.document === file?.document && other.result === file?.result;

  async function load() {
    now({ status: "loading", message: undefined });
    try {
      const { status, body } = await call();
      if (nothingThere(status, body) || absent(status))
        return now({ status: "none", message: undefined });
      if (status !== 200 || !Array.isArray(body.corrections))
        return now({
          status: "unread",
          message: [UNLOADED, body.error ?? ""].join(" ").trim(),
        });
      file = body;
      doubtful = [];
      const entries = /** @type {CorrectionsFile} */ (body).corrections;
      now({ status: "idle", base: entries, entries, message: undefined });
    } catch {
      now({ status: "unread", message: UNLOADED, silent: true });
    }
  }

  /**
   * Take up the file as it is found: true where saving can go on from it, false
   * where the person has to say first, or the reading is another.
   *
   * @param {CorrectionsFile} current
   * @param {string} [said] Why, if the app said.
   */
  function adopt(current, said) {
    if (!sameReading(current)) {
      now({ status: "stale", message: said ?? AGAIN });
      return false;
    }
    // Nothing was written since what is known.
    if (current.revision === file?.revision) return true;
    // The last of the saves in doubt that was written, if any was.
    const written = doubtful.findLast((one) => current.sends?.includes(one.id));
    doubtful = [];
    file = current;
    const own = written !== undefined && current.sends?.at(-1) === written.id;
    if (own || alike(current.corrections, state.entries)) {
      state.base = alike(current.corrections, state.entries)
        ? state.entries
        : current.corrections;
      return true;
    }
    // Another saved: on top of what was written from here, or in its place.
    if (written) state.base = written.entries;
    now({ status: "conflict", theirs: current.corrections, message: said ?? OTHER });
    return false;
  }

  /** Ask the file what became of the saves in doubt. */
  async function look() {
    now({ status: "saving", message: undefined });
    try {
      const { status, body } = await call();
      if (status !== 200 || !Array.isArray(body.corrections)) {
        now({ status: "failed", message: body.error ?? SILENT });
        return false;
      }
      return adopt(body);
    } catch {
      now({ status: "failed", message: SILENT, silent: true });
      return false;
    }
  }

  /**
   * Set aside what the app named as not kept, so that the rest can be saved:
   * only what it named. Whether that is out of the way, without which nothing
   * more is sent.
   *
   * @param {Entry[]} sent @param {unknown} named What the answer names.
   */
  function setAside(sent, named) {
    if (!aside || !Array.isArray(named)) return false;
    const refused = named.flatMap((/** @type {{ at: number, why: string }} */ one) =>
      sent[one.at] ? [{ entry: sent[one.at], why: one.why }] : [],
    );
    if (!refused.length) return false;
    let entries = aside(refused, state.base);
    // By what it says: nothing that is sent again may be what was refused.
    const still = (/** @type {Refused} */ { entry }) =>
      entries.some((one) => alike([one], [entry]));
    if (refused.some(still)) return false;
    if (alike(entries, state.base)) entries = state.base;
    now({ entries });
    return true;
  }

  // Sends until what is kept is what stands here, or it cannot be.
  async function sendAll() {
    while (!dropped && file && (doubtful.length || state.entries !== state.base)) {
      if (doubtful.length && !(await look())) return;
      if (dropped) return;
      // With a save still in doubt, one more is sent even where nothing seems to
      // differ: once it is written, the late one can no longer be.
      if (!doubtful.length && state.entries === state.base) break;
      const sent = { id: newToken(), entries: state.entries };
      const sends = [...(file.sends ?? []), sent.id].slice(-SENDS);
      now({ status: "saving", message: undefined });
      let answer;
      flying = sent.entries;
      try {
        answer = await call({
          method: "PUT",
          body: JSON.stringify({ ...file, sends, corrections: sent.entries }),
        });
        flying = undefined;
      } catch {
        flying = undefined;
        doubtful.push(sent);
        return now({ status: "failed", message: SILENT, silent: true });
      }
      const { status, body } = answer;
      if (status === 410) return now({ status: "deleted" });
      // Only not there: it is held, and can be sent again.
      if (status === 404) return now({ status: "failed", message: ABSENT });
      if (nothingThere(status, body))
        return now({ status: "stale", message: body.error ?? AGAIN });
      if (status === 409 && body.current) {
        if (!adopt(body.current, body.error)) return;
        continue;
      }
      // Where entries stand in the way, the rest is sent at once without them.
      if (status === 422 && setAside(sent.entries, body.refused)) continue;
      // A refusal leaves the file as it was. A fault of the app's own, or an
      // answer that cannot be read, says nothing about it.
      if (status === 500 || (status === 200 && typeof body.revision !== "number")) {
        doubtful.push(sent);
        return now({ status: "failed", message: body.error ?? SILENT });
      }
      if (status !== 200)
        return now({ status: "failed", message: body.error ?? SILENT });
      file = {
        .../** @type {CorrectionsFile} */ (file),
        sends,
        revision: body.revision,
      };
      doubtful = [];
      state.base = sent.entries;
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
    /** Which file of which reading is kept, as far as is known: the result's
     * hash and the revision. */
    stamp: () => file && { result: file.result, revision: file.revision },
    /** Send nothing more, as these are let go of. */
    drop() {
      dropped = true;
    },
    /** See that what is kept is still of the reading that was loaded. Where it
     * is of another and nothing is unsaved here, the answer is true: it is to be
     * loaded anew. */
    async check() {
      const looked = file;
      if (!looked) return false;
      try {
        const { status, body } = await call(undefined, "?check");
        // Another look has dealt with it meanwhile.
        if (file !== looked) return false;
        if (status === 410) {
          now(state.unsaved ? { status: "deleted" } : { status: "none" });
          return false;
        }
        const another =
          nothingThere(status, body) ||
          (status === 200 && body.document && !sameReading(body));
        if (!another) return false;
        if (!state.unsaved) {
          // Nothing of the reading that was is shown over this one, however the
          // loading goes.
          file = undefined;
          doubtful = [];
          now({ status: "loading", entries: [], base: [], message: undefined });
          return true;
        }
        now({ status: "stale", message: AGAIN });
      } catch {
        // Said when something is next saved.
      }
      return false;
    },
    /** What the file may hold of these: what it was last known to, and what
     * each save that is not answered for would leave in it. */
    maybe: () => [
      state.base,
      ...doubtful.map((one) => one.entries),
      ...(flying ? [flying] : []),
    ],
    /** Once nothing is on its way: saved, or said why not. */
    settled: () => going ?? Promise.resolve(),
    /**
     * Bring what is kept here up to what the app keeps now, before it goes on
     * paper: `same` where nothing was written since; `renewed` where another
     * window had saved and nothing here was unsaved, what it saved now standing
     * here; else what stands in the way.
     *
     * @returns {Promise<"same" | "renewed" | "conflict" | "another" | "deleted"
     *   | "silent">}
     */
    async renew() {
      if (state.status === "conflict" || state.status === "deleted")
        return state.status;
      if (state.status === "stale") return "another";
      if (!file) return "same";
      try {
        const { status, body } = await call();
        if (status === 410) return "deleted";
        if (nothingThere(status, body)) return "another";
        if (status !== 200 || !Array.isArray(body.corrections)) return "silent";
        if (!sameReading(body)) return "another";
        if (body.revision === file.revision) return "same";
        if (state.unsaved) return adopt(body) ? "same" : "conflict";
        file = body;
        doubtful = [];
        const entries = /** @type {CorrectionsFile} */ (body).corrections;
        now({ status: "idle", base: entries, entries, message: undefined });
        return "renewed";
      } catch {
        return "silent";
      }
    },
    /** The entries that the app keeps of the document as it is read now, none
     * where it has none to correct, `null` where that cannot be had. Nothing is
     * taken up of them. @returns {Promise<Entry[] | null>} */
    async onDisk() {
      try {
        const { status, body } = await call(undefined, "?count");
        if (nothingThere(status, body) || absent(status)) return [];
        return status === 200 && Array.isArray(body.corrections)
          ? body.corrections
          : null;
      } catch {
        return null;
      }
    },
    /** Keep these in place of what is kept. @param {Entry[]} entries */
    keep(entries) {
      now({
        entries,
        unsaved: flying !== undefined || doubtful.length > 0 || entries !== state.base,
      });
      if (["conflict", "stale", "deleted"].includes(state.status) || !file)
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
