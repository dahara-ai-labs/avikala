// The languages there are, and the one chosen where documents are given: it holds
// for the next ones too, which is then said to be remembered and not chosen for
// them.

import { ask } from "../api.js";
import { given } from "./model.js";

/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("./model.js").Chosen} Chosen */
/** @typedef {{ language: string, remembered: boolean }} Said */

const PATH = "/api/languages";

/**
 * @param {object} options
 * @param {() => string | null} options.key
 * @param {typeof fetch} options.send
 */
export function chosenLanguage({ key, send }) {
  /** @type {Entry[]} */
  let languages = [];
  /** @type {Chosen | undefined} */
  let last;
  // Whether it was chosen since the last document was given.
  let picked = false;
  /** @type {Promise<boolean> | undefined} */
  let loading;

  async function fetched() {
    const found = /** @type {Awaited<ReturnType<typeof ask<{ languages: Entry[],
     *   last?: Chosen }>>>} */ (await ask(key(), send, PATH));
    if (found.kind !== "ok") return false;
    languages = found.value.languages;
    // What was picked while the list was on its way stands.
    if (!picked) last = found.value.last;
    return true;
  }

  return {
    get languages() {
      return languages;
    },
    get last() {
      return last;
    },
    /** Fetch the list, once; whether it is here. Another try is made after one
     * that did not get it. */
    load() {
      loading ??= fetched().then((got) => {
        if (!got) loading = undefined;
        return got;
      });
      return loading;
    },
    /** @param {Chosen} chosen */
    async pick(chosen) {
      last = chosen;
      picked = true;
      try {
        await send(PATH, {
          method: "PUT",
          headers: {
            Authorization: `Bearer ${key()}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(chosen),
          cache: "no-store",
          referrerPolicy: "no-referrer",
        });
      } catch {
        // Not remembered beyond this page; what is given now still has it.
      }
    },
    /** What is said of a document that is given now; nothing until the app's own
     * choice is known, which then holds.
     * @returns {Said | undefined} */
    take() {
      if (!picked && !languages.length) return undefined;
      const said = { language: given(last), remembered: !picked };
      picked = false;
      return said;
    },
  };
}
