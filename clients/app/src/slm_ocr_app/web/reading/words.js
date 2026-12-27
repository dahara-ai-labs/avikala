// What the app says of a document that is being read, or was not read to its end.
// Nothing here touches the page, so that it can be tested by itself.

import { inWords, limitWords, verdict } from "../state.js";

/** @typedef {import("../types.js").DocumentShape} DocumentShape */

/**
 * @typedef {object} Panel What the panel says of a document not yet read, or not
 *   read to its end.
 * @property {string} head
 * @property {string} text
 * @property {"stop" | "cancel" | "read"} action What can be done: stop the
 *   reading, take it out of the queue, or read it again.
 * @property {string} [command] What to run in a terminal first.
 */

/** Whether a reading may still change what is shown. @param {string} state */
export const live = (state) =>
  state === "opening" || state === "waiting" || state === "reading";

/** How many pages are done, how many there are, and which is being read.
 * @param {DocumentShape} document */
export function progress({ pages }) {
  const done = pages.filter((page) => page.state === "done").length;
  const reading = pages.find((page) => page.state === "reading");
  return {
    done,
    total: pages.length,
    at: reading?.number ?? Math.min(done + 1, pages.length),
  };
}

/** The few words of the masthead; none once it is read. @param {DocumentShape} document */
export function progressWords(document) {
  const { total, at } = progress(document);
  switch (document.state) {
    case "opening":
      return "Opening";
    case "waiting":
      return "Waiting";
    case "reading":
      return total > 1 ? `Reading page ${at} of ${total}` : "Reading";
    case "stopped":
      return "Stopped";
    case "failed":
      return "Not all read";
    default:
      return "";
  }
}

/** Which pages were read, as a sentence. @param {DocumentShape} document */
function kept(document) {
  const read = document.pages.filter((page) => page.state === "done");
  const total = document.pages.length;
  if (read.length === 0) return "Nothing of it had been read.";
  if (total === 1) return "Its page was read and is kept.";
  // Pages finish in any order: they are named by number where they are few.
  const few = (/** @type {number[]} */ numbers) =>
    numbers.length === 1
      ? `Page ${numbers[0]}`
      : `Pages ${numbers.slice(0, -1).join(", ")} and ${numbers.at(-1)}`;
  const rest = document.pages
    .filter((page) => page.state !== "done")
    .map((page) => page.number);
  if (total <= 4 && rest.length) {
    const names = few(read.map((page) => page.number));
    const were = (/** @type {number} */ count) => (count === 1 ? "was" : "were");
    return `${names} ${were(read.length)} read and ${read.length === 1 ? "is" : "are"} kept. ${few(rest)} ${were(rest.length)} not.`;
  }
  return `${read.length} of ${total} pages were read and are kept.`;
}

/** @type {Record<string, string>} */
const FAILED = {
  no_engine: "No engine is running",
  engine_not_answering: "The engine does not answer",
  engine_stopped: "The engine stopped",
  engine_wrong_model: "The engine serves another model",
  layout_model_missing: "The layout model is not here",
  unreadable_document: "It could not all be read",
};

/**
 * The panel of a document that is not read to its end, or `null` for one that is.
 *
 * @param {DocumentShape} document
 * @param {string} [now] The name of the document that is being read now.
 * @returns {Panel | null}
 */
export function panel(document, now) {
  const { done, total, at } = progress(document);
  switch (document.state) {
    case "opening":
      return {
        head: "Opening",
        text: "Its pages appear here as soon as they are counted.",
        action: "cancel",
      };
    case "waiting":
      return {
        head: "Waiting for its turn",
        text: `One document is read at a time. ${now ?? "Another"} is being read now.`,
        action: "cancel",
      };
    case "reading": {
      const head = total > 1 ? `Reading page ${at} of ${total}` : "Reading it";
      let text = "You can look at each page as soon as it appears.";
      if (total === 1)
        text =
          "Its parts appear on the page as they are found, and fill as they are read.";
      else if (done)
        text = `${inWords(done)} ${done === 1 ? "page is" : "pages are"} done and can be looked at.`;
      return { head, text, action: "stop" };
    }
    case "stopped": {
      if (document.stopped_by === "app")
        return {
          head: "The app was closed while it was read",
          text: `The reading stopped with it. ${kept(document)}`,
          action: "read",
        };
      return { head: "You stopped the reading", text: kept(document), action: "read" };
    }
    case "failed": {
      const error = document.error;
      return {
        head: FAILED[error?.code ?? ""] ?? "The reading stopped",
        text: error?.message ?? "",
        ...(error?.command ? { command: error.command } : {}),
        action: "read",
      };
    }
    default:
      return null;
  }
}

/**
 * What a screen reader is told as a document changes: little, so that it is not
 * spoken over. Each page of a short document, each quarter of a long one, and how
 * it ends.
 *
 * @param {DocumentShape} before
 * @param {DocumentShape} after
 * @returns {string | null}
 */
export function announcement(before, after) {
  const { done, total } = progress(after);
  if (after.state !== before.state) {
    if (after.state === "reading")
      return `Reading ${after.name}, ${total} ${total === 1 ? "page" : "pages"}.`;
    if (after.state === "finished") return `Read to the end. ${verdict(after).head}.`;
    const said = panel(after);
    return said ? `${said.head}.` : null;
  }
  if (after.state !== "reading") return null;
  const was = progress(before).done;
  if (done === was) return null;
  if (total <= 10) return `Page ${done} of ${total} read.`;
  const quarter = (/** @type {number} */ count) => Math.floor((4 * count) / total);
  return quarter(done) > quarter(was) ? `${done} of ${total} pages read.` : null;
}

/**
 * Why a document of `size` bytes is not taken, in the words the app uses, so that
 * none of it has to be sent. Its size is in millions of bytes, rounded up, so that
 * what is refused never reads as under the limit.
 *
 * @param {number} size
 * @param {number} limit
 */
export function tooLarge(size, limit) {
  const has = (Math.ceil(size / 100_000) / 10).toLocaleString("en-US", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return (
    `It has ${has} MB, and the app takes documents of up to ${limitWords(limit)}. ` +
    "A copy saved with smaller pictures, or in parts, may fit."
  );
}
