// What a person does with a document of the app's own: stop its reading, read it
// again, delete it. Each says why, where it could not be done.

import { act, ask, documentPath } from "../api.js";
import { answered, notSaved, ordering, unanswered } from "../corrections/held.js";
import { confirm } from "./confirm.js";

/** @typedef {import("../types.js").Listed} Listed */
/** @typedef {import("../types.js").DocumentShape} DocumentShape */

const DELETE_ONE = {
  text: "The document, what was read on it and your corrections of it are removed from this computer. This cannot be undone.",
  action: "Delete",
};

/** @param {{ kind: string, message?: string }} found */
export function whyNot(found) {
  switch (found.kind) {
    case "ok":
    case "missing":
      return undefined;
    case "elsewhere":
      return "Another copy of the app on this computer is reading it.";
    case "stale":
      return "It was read anew meanwhile: what stands now is shown.";
    case "no_key":
      return "The app was started again, and this page's key is from before.";
    case "failed":
      return `It could not be done: ${found.message}`;
    default:
      return "The app does not answer.";
  }
}

/** Ask whether a document is to be deleted. @param {string} name */
export const confirmDelete = (name) =>
  confirm({ head: `Delete ${name}?`, ...DELETE_ONE });

/**
 * @typedef {object} Changes What a new reading of a document would start
 *   without.
 * @property {number} changes Places that were changed and rows that were added.
 * @property {number} left Marks that were left as read.
 * @property {boolean} unsaved Whether some of it is not saved.
 * @property {boolean} unknown Whether what the app keeps cannot be had.
 */

const UNTIL =
  "what is not saved is listed only until this page is closed or loaded again.";

/**
 * The question for a document that was given again, which the app did not read
 * again by itself as something was changed in it.
 *
 * @param {string | null} key
 * @param {typeof fetch} send
 * @param {string} id
 * @param {import("../types.js").HeldBack} held
 * @param {boolean} unsaved Whether a change of it was not saved as it was given.
 * @returns {Promise<string | undefined>} Why it was not read, where it was to be.
 */
export async function askAgain(key, send, id, held, unsaved) {
  // One that has been saved since, of which the app did not count it, is still
  // one that the new reading would start without.
  const uncounted = unsaved && held.changed + held.left === 0;
  const asked = beforeReading({
    changes: held.changed,
    left: held.left,
    unsaved: uncounted || notSaved().some((one) => one.id === id),
    unknown: held.unknown === true,
  });
  if (!asked || !(await confirmReadAgain(asked))) return undefined;
  return whyNot(await act(key, send, "POST", `${documentPath(id)}/read`));
}

const REPLACES = "The new reading takes this one’s place.";
const PART_WAY = "If it stops part way, only what it had read by then is there.";

// After a whole reading the same result has its kept changes again, and no other.
const NOT_BACK =
  "what is not saved is not put back even where it reads the same, and is listed only until this page is closed or loaded again.";

/**
 * What is asked before a document is read again; `undefined` where there is
 * nothing to ask about. A whole reading is not given up without a question.
 *
 * @param {Changes} found
 * @param {"whole" | "in_part"} [finished] How the reading that goes ended:
 *   nothing for one that did not come to its end.
 */
export function beforeReading(found, finished) {
  const without = startsWithout(found, finished !== undefined);
  if (!finished || (finished === "in_part" && !without)) return without;
  return [REPLACES, without, PART_WAY].filter(Boolean).join(" ");
}

/** What a new reading would start without. A second reading that gives the same
 * result to the letter is that result, with its corrections; after a finished one
 * that may be so.
 * @param {Changes} found @param {boolean} finished */
function startsWithout({ changes, left, unsaved, unknown }, finished) {
  if (unknown)
    return "What you changed before could not be loaded, so it is not counted here. A new reading starts without it.";
  const all = changes + left;
  if (!all)
    return unsaved
      ? `A new reading starts without what you did and have not saved: ${UNTIL}`
      : undefined;
  const marks = `${left} ${left === 1 ? "mark" : "marks"} you left as read`;
  const what = [
    changes ? `your ${changes} ${changes === 1 ? "change" : "changes"}` : "",
    left ? (changes ? marks : `the ${marks}`) : "",
  ]
    .filter(Boolean)
    .join(" and ");
  return [
    finished
      ? `Unless it reads exactly as this one does, it starts without ${what}, which ${all === 1 ? "is" : "are"} then listed for you beside it.`
      : `A new reading starts without ${what}. ${all === 1 ? "It is" : "They are"} listed for you afterwards.`,
    unsaved ? `Not all of this is saved: ${finished ? NOT_BACK : UNTIL}` : "",
  ]
    .filter(Boolean)
    .join(" ");
}

/** @param {string} text */
const confirmReadAgain = (text) =>
  confirm({ head: "Read it again?", text, action: "Read it again" });

export const confirmDeleteAll = () =>
  confirm({
    head: "Delete all your documents?",
    text: "Each document, what was read on them and your corrections are removed from this computer. This cannot be undone.",
    action: "Delete all",
  });

/**
 * @param {object} options
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {string} options.id
 * @param {() => string} options.name
 * @param {() => void} options.changed What the app holds is different now.
 * @param {() => void} options.removed
 * @param {() => void} options.draw Draws what is said here again.
 * @param {() => Promise<Changes>} options.settled Keeps what was typed, and says
 *   what a new reading would start without.
 * @param {() => void} options.anew It is to be read again, or was by another
 *   window: what is at hand of the reading shown is let go of.
 * @param {() => string | undefined} options.reading The name of the reading shown.
 * @param {() => void} options.forget It was deleted.
 */
export function documentActs(options) {
  const { key, send, id, name, changed, removed, draw } = options;
  /** @type {{ notice?: string, copied: string, now?: string, doing?: string }} */
  const said = { copied: "" };

  /** @param {"POST" | "DELETE"} method @param {string} path */
  async function change(method, path) {
    const found = await act(key, send, method, path);
    said.notice = whyNot(found);
    draw();
    if (found.kind === "ok") changed();
    return found;
  }

  // Whether a press of "Read it again" is still being dealt with.
  let reading = false;

  /** @param {DocumentShape} [finished] Where its reading came to its end. */
  async function readAgain(finished) {
    // The one that the person sees and asks from.
    const seen = options.reading();
    // What was changed stays with the reading that goes: it is asked about.
    const found = await options.settled();
    // A whole result that a later reading left in place counts as whole.
    const ended =
      finished?.findings.failed && !finished.kept_whole ? "in_part" : "whole";
    const asked = beforeReading(found, finished && ended);
    if (asked && !(await confirmReadAgain(asked))) return;
    const from = seen ? `?reading=${encodeURIComponent(seen)}` : "";
    const answer = await act(key, send, "POST", `${documentPath(id)}/read${from}`);
    said.notice = whyNot(answer);
    draw();
    // Where another reading stands by now, the page shows that one.
    if (answer.kind !== "ok" && answer.kind !== "stale") return;
    options.anew();
    changed();
  }

  return {
    said,
    /** The name of the document that is being read now, for one that waits. */
    async whoIsRead() {
      const found =
        /** @type {Awaited<ReturnType<typeof ask<{ documents: Listed[] }>>>} */ (
          await ask(key, send, "/api/documents")
        );
      if (found.kind !== "ok") return;
      said.now = found.value.documents.find((one) => one.state === "reading")?.name;
      draw();
    },
    /** @type {import("./panel.js").Acts} */
    acts: {
      stop: () => {
        change("POST", `${documentPath(id)}/stop`);
      },
      read: async (finished) => {
        // A second press while the first is on its way does nothing more: what it
        // waits for may come only once the question of the first was answered.
        if (reading) return;
        reading = true;
        try {
          await readAgain(finished);
        } finally {
          reading = false;
        }
      },
      remove: async () => {
        if (!(await confirmDelete(name()))) return;
        ordering([id]);
        // Said at once, as what was asked for may take a moment.
        said.notice = undefined;
        said.doing = "Deleting…";
        draw();
        const found = await act(key, send, "DELETE", documentPath(id));
        said.doing = undefined;
        if (found.kind === "gone") unanswered([id]);
        else answered([id]);
        said.notice = whyNot(found);
        if (said.notice) {
          // Where it got no answer, the app is asked what it has of it.
          if (found.kind === "gone") changed();
          return draw();
        }
        options.forget();
        removed();
      },
      copy: async (command) => {
        try {
          await navigator.clipboard.writeText(command);
        } catch {
          return; // A browser that will not copy: it is there to be selected.
        }
        said.copied = command;
        draw();
      },
    },
  };
}
