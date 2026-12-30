// One picture by itself (#372): the app cuts it from the document's file, and it
// is saved or put on this computer's clipboard. A figure's buttons only say that
// one was pressed (figure.js); the viewer brings it here.

import { documentPath } from "../api.js";
import { refusal, SILENT } from "../downloads/downloads.js";
import { nameOf } from "../downloads/model.js";

// How long a file that was handed to the browser is held, which it may read
// after the click has returned.
const HELD = 60_000;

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

/**
 * @param {object} options
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {string} options.id The document's.
 * @param {{ how: "save" | "copy", element: string, button: HTMLElement }} options.asked
 */
export function takePicture({ key, send, id, asked: { how, element, button } }) {
  if (button.getAttribute("aria-disabled") === "true") return;
  button.setAttribute("aria-disabled", "true");
  const word = /** @type {HTMLElement} */ (button.querySelector(".word"));
  const said = /** @type {HTMLElement} */ (
    button.parentElement?.querySelector(".said")
  );
  said.textContent = "";

  /** @param {string} words @param {boolean} failed */
  const tell = (words, failed) => {
    said.className = failed ? "said trouble" : "said away";
    said.textContent = words;
    button.removeAttribute("aria-disabled");
  };

  const picture = async () => {
    const answer = await send(
      `${documentPath(id)}/pictures/${encodeURIComponent(element)}`,
      {
        headers: { Authorization: `Bearer ${key}` },
        cache: "no-store",
        referrerPolicy: "no-referrer",
      },
    );
    if (!answer.ok) throw new Refused(await refusal(answer));
    const file = nameOf(answer.headers.get("content-disposition"), "pictures");
    return { file, content: await answer.blob() };
  };
  /** @param {unknown} error */
  const why = (error) => (error instanceof Refused ? error.message : SILENT);

  if (how === "save") {
    picture().then(
      ({ file, content }) => {
        keep(content, file);
        tell(`Downloaded ${file}.`, false);
      },
      (error) => tell(why(error), true),
    );
    return;
  }
  // The clipboard takes what is still being made only at the press itself.
  let failed = "";
  const content = picture().then(
    (made) => made.content,
    (error) => {
      failed = why(error);
      throw error;
    },
  );
  const not = "The browser did not copy it. Save it as PNG instead.";
  navigator.clipboard.write([new ClipboardItem({ "image/png": content })]).then(
    () => {
      word.textContent = "Copied";
      tell("Copied.", false);
    },
    () => tell(failed || not, true),
  );
}
