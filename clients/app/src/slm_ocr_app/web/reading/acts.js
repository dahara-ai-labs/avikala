// What a person does with a document of the app's own: stop its reading, read it
// again, delete it. Each says why, where it could not be done.

import { act, ask, documentPath } from "../api.js";
import { confirm } from "./confirm.js";

/** @typedef {import("../types.js").Listed} Listed */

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

const confirmReadAgain = () =>
  confirm({
    head: "Read it again?",
    text: "What you typed and is not saved yet goes if the document is read again.",
    action: "Read it again",
  });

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
 * @param {() => Promise<boolean>} options.settled Keeps what was typed; whether
 *   all that was changed here is saved.
 * @param {(saved: boolean) => void} options.anew It is to be read again. `saved`
 *   says that nothing was asked about, so that what is found unsaved is new.
 * @param {() => void} options.forget It was deleted.
 */
export function documentActs(options) {
  const { key, send, id, name, changed, removed, draw } = options;
  /** @type {{ notice?: string, copied: string, now?: string }} */
  const said = { copied: "" };

  /** @param {"POST" | "DELETE"} method @param {string} path */
  async function change(method, path) {
    const found = await act(key, send, method, path);
    said.notice = whyNot(found);
    draw();
    if (found.kind === "ok") changed();
    return found;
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
      read: async () => {
        // What is not saved is of the reading that goes: it is asked about.
        const saved = await options.settled();
        if (!saved && !(await confirmReadAgain())) return;
        const found = await act(key, send, "POST", `${documentPath(id)}/read`);
        said.notice = whyNot(found);
        draw();
        if (found.kind !== "ok") return;
        options.anew(saved);
        changed();
      },
      remove: async () => {
        if (!(await confirmDelete(name()))) return;
        const found = await act(key, send, "DELETE", documentPath(id));
        said.notice = whyNot(found);
        if (said.notice) return draw();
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
