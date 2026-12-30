// The check of tables on the corrected figures (14.9): asked for once what was
// changed is saved, and held only for as long as that is what stands. What it
// found of another file is never shown.

import { documentPath } from "../api.js";

/** @typedef {import("../types.js").Checked} Checked */
/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {{ result: string, revision: number }} Stamp Of a saved file. */

/** Whether a check could find anything new: a cell or a row was changed.
 * @param {Entry[]} entries */
export const checkable = (entries) =>
  entries.some(
    (entry) =>
      "row_added" in entry || ("place" in entry && entry.place.row !== undefined),
  );

/** @param {Stamp} stamp */
const name = ({ result, revision }) => `${result} ${revision}`;

/** What was changed of what was read: the entries without what was answered.
 * @param {Entry[]} entries */
const figures = (entries) =>
  JSON.stringify(entries.filter((entry) => !("finding" in entry)));

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {() => string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when an answer is here, or is not to
 *   be had.
 */
export function rechecks({ send, key, id, changed }) {
  const path = `${documentPath(id)}/corrections/checked`;
  /** @type {{ of: string, made: string, value: Checked } | undefined} */
  let answered;
  /** @type {Set<string>} */
  const asking = new Set();
  /** @type {string | undefined} The last that could not be had. */
  let failed;
  /** @type {Checked} */
  const nothing = { revision: 0, tables: [], findings: [] };

  /** @param {Stamp} stamp @param {string} made The figures it is of. */
  async function ask(stamp, made) {
    const of = name(stamp);
    asking.add(of);
    try {
      const answer = await send(path, {
        headers: { Authorization: `Bearer ${key()}` },
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
      const said = answer.status === 200 ? await answer.json() : undefined;
      const body = Array.isArray(said?.tables) ? said : undefined;
      // Of another revision, another save has been made meanwhile: not asked
      // again until this window knows of it, or it would be asked without end.
      if (body?.revision === stamp.revision) answered = { of, made, value: body };
      else failed = of;
    } catch {
      failed = of;
    }
    asking.delete(of);
    changed();
  }

  return {
    /** The answered marks that are no more, as the app says now; none where it
     * cannot be asked. @returns {Promise<string[]>} */
    async gone() {
      try {
        const answer = await send(path, {
          headers: { Authorization: `Bearer ${key()}` },
          cache: "no-store",
          referrerPolicy: "no-referrer",
        });
        const said = answer.status === 200 ? await answer.json() : undefined;
        return Array.isArray(said?.gone) ? said.gone : [];
      } catch {
        return [];
      }
    },
    /** Ask, if what is saved as `stamp` is to be checked and has not been.
     * @param {Stamp} stamp @param {Entry[]} entries */
    follow(stamp, entries) {
      const of = name(stamp);
      if (!checkable(entries) || answered?.of === of || failed === of) return;
      if (!asking.has(of)) void ask(stamp, figures(entries));
    },
    /** What was found of the file `stamp`, once it is here.
     * @param {Stamp} stamp @param {Entry[]} entries @returns {Checked | undefined} */
    of(stamp, entries) {
      if (!checkable(entries)) return nothing;
      return answered?.of === name(stamp) ? answered.value : undefined;
    },
    /** What was found last, if no figure has been changed since: it stands while
     * what was answered is on its way. @param {Entry[]} entries */
    still(entries) {
      return answered?.made === figures(entries) ? answered.value : undefined;
    },
    /** Whether it is on its way. @param {Stamp} stamp */
    awaited: (stamp) => asking.has(name(stamp)),
    /** The reading that these are of is gone. */
    forget() {
      answered = undefined;
      failed = undefined;
    },
  };
}
