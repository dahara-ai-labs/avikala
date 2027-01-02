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
 * @property {string} [notice] Why a document that was to be read again was not.
 * @property {boolean} [seen] Whether the list has shown that.
 */

/**
 * @param {object} options
 * @param {() => string | null} options.key
 * @param {typeof fetch} options.send
 * @param {() => Promise<number | undefined>} options.limit The most bytes of one.
 * @param {(state: Taking) => void} options.changed
 * @param {(id: string) => void} options.open
 * @param {() => string[]} options.unsaved The IDs of the documents of which a
 *   change is held that is not saved.
 * @param {(id: string, held: import("../types.js").HeldBack, unsaved: boolean) =>
 *   Promise<string | undefined>} options.again Ask whether a document that was
 *   given again is to be read again, where the app waits for that as something was
 *   changed in it; why it was not read, where it was to be.
 * @param {() => void} options.noKey
 * @param {() => import("../language/chosen.js").Said | undefined} [options.language]
 *   What is said of the language of what is given now.
 */
export function intake(options) {
  const { key, send, limit, changed, open, unsaved, again, noKey } = options;
  /** @type {Taking} */
  const state = { name: null, refused: [] };
  /** @type {{ file: File, said: import("../language/chosen.js").Said | undefined }[]} */
  const waiting = [];
  let sending = false;

  async function pass() {
    sending = true;
    /** @type {string | undefined} */
    let first;
    /** @type {{ id: string, name: string, held: import("../types.js").HeldBack,
     *   unsaved: boolean }[]} */
    const asked = [];
    const most = await limit();
    for (let next = waiting.shift(); next; next = waiting.shift()) {
      const { file, said } = next;
      state.name = file.name;
      changed(state);
      /** @param {DocumentError} error */
      const refuse = (error) => state.refused.push({ name: state.name ?? "", error });
      if (most !== undefined && file.size > most) {
        refuse({ code: "document_too_large", message: tooLarge(file.size, most) });
        continue;
      }
      const held = unsaved();
      const found = await upload(key(), send, file, held, said);
      if (found.kind === "ok") {
        first ??= found.id;
        if (found.held) {
          const { id } = found;
          asked.push({
            id,
            name: file.name,
            held: found.held,
            unsaved: held.includes(id),
          });
        }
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
    for (const one of asked) {
      const why = await again(one.id, one.held, one.unsaved);
      if (why) {
        state.notice = `${one.name} was not read again. ${why}`;
        state.seen = false;
      }
    }
    sending = false;
    if (state.notice) changed(state);
    if (waiting.length) return pass();
    // Where something is said, the page stays where it is said.
    if (first && state.refused.length === 0 && !state.notice) open(first);
  }

  return {
    state,
    /** @param {File[]} files */
    give(files) {
      if (!sending) {
        state.refused = [];
        state.notice = undefined;
      }
      // One choice holds for all that are given at once.
      const said = options.language?.();
      waiting.push(...files.map((file) => ({ file, said })));
      if (!sending) pass();
    },
    /** Forget what was refused, and what has been seen, as the page is left. */
    clear() {
      const seen = state.notice !== undefined && state.seen;
      if (state.refused.length === 0 && !seen) return;
      state.refused = [];
      if (seen) state.notice = undefined;
      changed(state);
    },
  };
}
