// Giving files to the app: one after another, each judged by its size before any
// of it is sent. The first one that is taken in is opened; where one is refused,
// the page says why.

import { upload } from "../api.js";
import { tooLarge } from "./words.js";

/** @typedef {import("../types.js").DocumentError} DocumentError */

/**
 * @typedef {object} Taking
 * @property {string | null} name The file being sent, while one is.
 * @property {{ name: string, error: DocumentError }[]} refused
 */

/**
 * @param {object} options
 * @param {() => string | null} options.key
 * @param {typeof fetch} options.send
 * @param {() => Promise<number | undefined>} options.limit The most bytes of one.
 * @param {(state: Taking) => void} options.changed
 * @param {(id: string) => void} options.open
 * @param {(id: string, held: import("../types.js").HeldBack) => Promise<void>} options.again
 *   Ask whether a document that was given again is to be read again, where the app
 *   waits for that as something was changed in it.
 * @param {() => void} options.noKey
 */
export function intake({ key, send, limit, changed, open, again, noKey }) {
  /** @type {Taking} */
  const state = { name: null, refused: [] };
  /** @type {File[]} */
  const waiting = [];
  let sending = false;

  async function pass() {
    sending = true;
    /** @type {string | undefined} */
    let first;
    /** @type {{ id: string, held: import("../types.js").HeldBack }[]} */
    const asked = [];
    const most = await limit();
    for (let file = waiting.shift(); file; file = waiting.shift()) {
      state.name = file.name;
      changed(state);
      /** @param {DocumentError} error */
      const refuse = (error) => state.refused.push({ name: state.name ?? "", error });
      if (most !== undefined && file.size > most) {
        refuse({ code: "document_too_large", message: tooLarge(file.size, most) });
        continue;
      }
      const found = await upload(key(), send, file);
      if (found.kind === "ok") {
        first ??= found.id;
        if (found.held) asked.push({ id: found.id, held: found.held });
      } else if (found.kind === "refused") refuse(found.error);
      else if (found.kind === "no_key") {
        waiting.length = 0;
        state.name = null;
        sending = false;
        return noKey();
      } else {
        refuse({
          code: "processing_failed",
          message: "The app did not take it: it does not answer.",
        });
      }
    }
    state.name = null;
    changed(state);
    // One question at a time, and what is dropped meanwhile waits for the answer.
    for (const { id, held } of asked) await again(id, held);
    sending = false;
    if (waiting.length) return pass();
    if (first && state.refused.length === 0) open(first);
  }

  return {
    state,
    /** @param {File[]} files */
    give(files) {
      if (!sending) state.refused = [];
      waiting.push(...files);
      if (!sending) pass();
    },
    /** Forget what was refused, as the page is left. */
    clear() {
      if (state.refused.length === 0) return;
      state.refused = [];
      changed(state);
    },
  };
}
