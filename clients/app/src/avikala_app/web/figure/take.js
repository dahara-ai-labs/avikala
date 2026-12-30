// One picture by itself (#372): the app cuts it from the document's file, and it
// is saved or put on this computer's clipboard. A figure's buttons only say that
// one was pressed (figure.js); the viewer brings it here, and draws what is being
// made and what is said of it.
//
// What was had, that it was copied or saved, is said one at a time, at the
// picture that it is of, and is gone with the next press of such a button. Why a
// picture could not be had stays at it until it is tried again. Of another
// reading neither is said.

import { documentPath } from "../api.js";
import { SILENT, whyRefused } from "../downloads/downloads.js";
import { nameOf } from "../downloads/model.js";

// How long a file that was handed to the browser is held, which it may read
// after the click has returned.
const HELD = 60_000;
const NOT_COPIED = "The browser did not copy it. Save it as PNG instead.";

class Refused extends Error {}

/** @param {Blob} content @param {string} name */
function keep(content, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(content);
  link.download = name;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), HELD);
}

/** @typedef {"save" | "copy"} How */

/**
 * @typedef {object} Said What is said of one press.
 * @property {How} how
 * @property {string} words
 * @property {boolean} failed
 */

/**
 * @typedef {object} Told What the buttons at one picture show.
 * @property {(how: How) => boolean} making Whether it is being made for this way.
 * @property {boolean} copied Whether it is the picture that was copied last.
 * @property {Said} [said] What is said at this picture.
 */

/**
 * The pictures taken one at a time from one view of a document.
 *
 * @param {object} options
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {string} options.id The document's.
 * @param {() => void} options.redraw Draws the pictures' buttons anew.
 */
export function pictureTaking({ key, send, id, redraw }) {
  /** What is being made, by picture and way. @type {Set<string>} */
  const making = new Set();
  /** The last that was had. @type {(Said & { element: string }) | undefined} */
  let had;
  /** Why pictures could not be had, by picture. @type {Map<string, Said>} */
  const trouble = new Map();
  // Of the reading that is shown: nothing of one before it is said.
  let turn = 0;

  const asking = () => ({
    headers: { Authorization: `Bearer ${key}` },
    cache: /** @type {const} */ ("no-store"),
    referrerPolicy: /** @type {const} */ ("no-referrer"),
  });

  /** @param {string} element */
  const picture = async (element) => {
    const answer = await send(
      `${documentPath(id)}/pictures/${encodeURIComponent(element)}`,
      asking(),
    );
    if (!answer.ok) throw new Refused(await whyRefused(answer, id, send, asking()));
    const file = nameOf(answer.headers.get("content-disposition"), "pictures");
    return { file, content: await answer.blob() };
  };
  /** @param {unknown} error */
  const why = (error) => (error instanceof Refused ? error.message : SILENT);

  return {
    /** @param {string} element @returns {Told} */
    of: (element) => {
      const last = had?.element === element ? had : undefined;
      return {
        making: (how) => making.has(`${element} ${how}`),
        copied: last?.how === "copy",
        said: trouble.get(element) ?? last,
      };
    },

    /** Another reading is shown, of which nothing was taken. */
    forget() {
      turn += 1;
      making.clear();
      had = undefined;
      trouble.clear();
    },

    /** A button at a picture was pressed. Called from within the press, as the
     * clipboard takes what is still being made only there.
     * @param {{ how: How, element: string }} asked */
    take({ how, element }) {
      const mine = `${element} ${how}`;
      if (making.has(mine)) return;
      const of = turn;
      /** @param {string} words @param {boolean} failed */
      const tell = (words, failed) => {
        if (of !== turn) return;
        making.delete(mine);
        if (failed) trouble.set(element, { how, words, failed });
        else had = { element, how, words, failed };
        redraw();
      };
      making.add(mine);
      had = undefined;
      trouble.delete(element);
      if (how === "save") {
        picture(element).then(
          ({ file, content }) => {
            keep(content, file);
            tell(`Downloaded ${file}.`, false);
          },
          (error) => tell(why(error), true),
        );
      } else {
        let failed = "";
        const content = picture(element).then(
          (made) => made.content,
          (error) => {
            failed = why(error);
            throw error;
          },
        );
        navigator.clipboard.write([new ClipboardItem({ "image/png": content })]).then(
          () => tell("Copied.", false),
          () => tell(failed || NOT_COPIED, true),
        );
      }
      redraw();
    },
  };
}
