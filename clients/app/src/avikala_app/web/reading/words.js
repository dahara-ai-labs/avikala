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
 * @property {string} [also] What is kept, and what was found and not read.
 * @property {string} [command] What to run in a terminal first.
 */

/** Whether a reading may still change what is shown. @param {string} state */
export const live = (state) =>
  state === "opening" || state === "waiting" || state === "reading";

/** What the server says of a check of the list that is still at work. */
export const NOT_YET = "Not checked yet.";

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

/**
 * Where pictures of a document's parts go, by the reading that is under way or the
 * engine of this start of the app, and where they went, by a reading that ended.
 *
 * @param {DocumentShape} document
 * @param {{ host: string, on_this_computer: boolean } | undefined} engine
 */
export function sentWords(document, engine) {
  const { state, source, sent_to: stored } = document;
  // While it is read, or waits to be, it is as the app that reads it kept it,
  // which may be another app on the folder, with another engine.
  if (live(state)) return { goes: stored ?? null, went: null };
  // There is a button that would read it, for every one of the app's own.
  const goes =
    source === "library" && engine && !engine.on_this_computer ? engine.host : null;
  const went = stored && stored !== goes ? stored : null;
  return { goes, went };
}

// What is said while the app's own engine is not yet there, in the masthead's few
// words and in the panel's.
const STARTING = "Starting the engine";
const A_MOMENT = "The first time after a start this takes a moment.";

/** What is told of it where it is said aloud. */
export const startingWords = `${STARTING}. ${A_MOMENT}`;

/**
 * The engine on this computer that read it, where the app did not start it: none
 * where nothing was read.
 *
 * @param {DocumentShape} document
 */
export function readAt(document) {
  if (document.state === "failed" && !found(document)) return null;
  return document.read_by?.engine_at ?? null;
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
      if (document.engine_starting) return STARTING;
      return total > 1 ? `Reading page ${at} of ${total}` : "Reading";
    case "stopped":
      return "Stopped";
    case "failed":
      return "Not all read";
    default:
      return "";
  }
}

/** Pages by number, after "page". @param {number[]} numbers */
const numbered = (numbers) =>
  numbers.length === 1
    ? `page ${numbers[0]}`
    : `pages ${numbers.slice(0, -1).join(", ")} and ${numbers.at(-1)}`;

/** @param {string} text */
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/** Which pages were read whole, which in part and which not, as sentences.
 * Pages finish in any order: they are named by number where they are few.
 * @param {number[]} whole @param {number[]} part @param {number[]} rest */
function pagesRead(whole, part, rest) {
  const total = whole.length + part.length + rest.length;
  if (!whole.length && !part.length) return "Nothing of it had been read.";
  if (total === 1) {
    return part.length
      ? "Part of page 1 was read and is kept. The rest was not."
      : "Its page was read and is kept.";
  }
  if (total <= 4 && (part.length || rest.length)) {
    const said = [];
    if (whole.length) {
      const one = whole.length === 1;
      said.push(
        `${capital(numbered(whole))} ${one ? "was read and is" : "were read and are"} kept.`,
      );
    }
    if (part.length) {
      const one = part.length === 1;
      said.push(
        `${one ? "Part" : "Parts"} of ${numbered(part)} ${one ? "was read and is" : "were read and are"} kept.`,
      );
    }
    if (rest.length) {
      said.push(
        `${capital(numbered(rest))} ${rest.length === 1 ? "was" : "were"} not.`,
      );
    }
    return said.join(" ");
  }
  if (whole.length) {
    const more = part.length ? `, and part of ${part.length} more` : "";
    return `${whole.length} of ${total} pages were read and are kept${more}.`;
  }
  return part.length === 1
    ? `Part of 1 of ${total} pages was read and is kept.`
    : `Parts of ${part.length} of ${total} pages were read and are kept.`;
}

/** What is kept of a reading that did not finish, and how much of what was found
 * was not read. @param {DocumentShape} document */
function kept({ pages, parts_not_read: parts = 0 }) {
  const numbers = (
    /** @type {(page: DocumentShape["pages"][number]) => boolean} */ is,
  ) => pages.filter(is).map((page) => page.number);
  const said = pagesRead(
    numbers((page) => page.state === "done"),
    numbers((page) => page.in_part === true),
    numbers((page) => page.state !== "done" && !page.in_part),
  );
  if (!parts) return said;
  const were = parts === 1 ? "part that was found was" : "parts that were found were";
  return `${said} ${inWords(parts)} ${were} not read.`;
}

/** Whether anything of a document was found before its reading ended.
 * @param {DocumentShape} document */
const found = ({ pages, parts_not_read: parts = 0 }) =>
  parts > 0 || pages.some((page) => page.state === "done" || page.in_part);

/** @type {Record<string, string>} */
const FAILED = {
  no_engine: "No engine is running",
  engine_not_answering: "The engine does not answer",
  engine_stopped: "The engine stopped",
  engine_wrong_model: "The engine serves another model",
  engine_not_started: "The engine did not start",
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
      if (document.engine_starting)
        return { head: STARTING, text: A_MOMENT, action: "stop" };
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
        ...(found(document) ? { also: kept(document) } : {}),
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
  if (after.engine_starting && !before.engine_starting) return startingWords;
  // The engine is there: that it reads is said now, as when a reading begins.
  const began = before.engine_starting && !after.engine_starting;
  if (after.state !== before.state || (began && after.state === "reading")) {
    if (after.state === "reading")
      return `Reading ${after.name}, ${total} ${total === 1 ? "page" : "pages"}.`;
    if (after.state === "finished") {
      const { head } = verdict(after);
      return `Read to the end. ${head.endsWith("…") ? head : `${head}.`}`;
    }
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
