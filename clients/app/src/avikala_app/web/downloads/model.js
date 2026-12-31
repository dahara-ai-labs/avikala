// What a document is taken away as (14.9): which files there are of it, the
// address each is asked for at, and the name it is saved under. Nothing here
// touches the page, so that it can be tested by itself.

import { documentPath } from "../api.js";
import { live } from "../reading/words.js";

/** @typedef {import("../types.js").Offer} Offer */
/** @typedef {"xlsx" | "csv" | "markdown" | "markdown_pictures" | "pictures" |
 *   "json" | "corrections"} File What the app makes and hands over. */
/** @typedef {File | "pdf"} Kind A file, or the PDF, which the browser makes. */

/**
 * @typedef {object} Format One row of the files.
 * @property {Kind} kind
 * @property {string} name
 * @property {string} words What it holds, in a sentence.
 * @property {string | null} [press] What its main button says where it does not
 *   say "Download"; `null`: there is no button.
 * @property {{ kind: File, words: string, of: string }} [second] The same
 *   another way, or a file that goes with it: what its button says, and what a
 *   screen reader is told after that.
 */

/** @typedef {{ name: string, rows: Format[] }} Group Rows under one heading. */

/** @type {Record<File, string>} */
const ENDINGS = {
  xlsx: "xlsx",
  csv: "zip",
  markdown: "md",
  markdown_pictures: "zip",
  pictures: "zip",
  json: "json",
  corrections: "json",
};

/**
 * Whether anything can be taken of a document yet: once its reading has ended,
 * where it was opened at all.
 *
 * @param {{ state: import("../types.js").DocumentState, pages: unknown[] }} document
 */
export const offerable = ({ state, pages }) => !live(state) && pages.length > 0;

/**
 * The files of a document, in groups by what a person takes them for: to read and
 * send, for the figures, and for programs and notes.
 *
 * @param {Offer} offer @param {boolean} asRead Whether they are asked for as the
 *   document was read.
 * @returns {Group[]}
 */
export function formats(offer, asRead) {
  return [
    { name: "To read and send", rows: [pdf(offer, asRead)] },
    { name: "The figures", rows: figures(offer, asRead) },
    { name: "For programs and notes", rows: programs(offer) },
  ].filter((group) => group.rows.length);
}

/** The browser's own print window, of what the screen shows.
 * @param {Offer} offer @param {boolean} asRead @returns {Format} */
function pdf({ changes }, asRead) {
  const row = { kind: /** @type {const} */ ("pdf"), name: "PDF" };
  if (asRead && changes)
    return {
      ...row,
      words:
        "Printing gives what the screen shows, with your changes, so there is none of the document as read.",
      press: null,
    };
  const whose = changes ? ", with your changes" : "";
  return {
    ...row,
    words: `Your browser's print window opens: choose “Save as PDF” there. It prints what the screen shows${whose}.`,
    press: "Print…",
  };
}

/** The tables: Excel, with CSV beside it, or the one of them that can hold them.
 * @param {Offer} offer @param {boolean} asRead @returns {Format[]} */
function figures({ changes, tables, no_excel, no_csv }, asRead) {
  if (!tables) return [];
  const whose = asRead || !changes ? "" : " and what you changed";
  const sheets = `Each table on a sheet of its own, with what was found${whose}.`;
  if (no_excel)
    return no_csv
      ? []
      : [{ kind: "csv", name: "CSV", words: "The tables as CSV files, in one zip." }];
  if (no_csv) return [{ kind: "xlsx", name: "Excel", words: sheets }];
  return [
    {
      kind: "xlsx",
      name: "Excel",
      words: `${sheets} CSV is the same tables as CSV files, in one zip.`,
      second: { kind: "csv", words: "CSV", of: "of the same tables" },
    },
  ];
}

/** The text, its pictures, and the result itself.
 * @param {Offer} offer @returns {Format[]} */
function programs({ changes, left, pictures, pictures_note }) {
  /** @type {Format} */
  const markdown = {
    kind: "markdown",
    name: "Markdown",
    words: "The text of every page, in reading order.",
  };
  /** @type {Format} */
  const json = {
    kind: "json",
    name: "JSON",
    words: "The result as read, for programs. What you did is a file of its own.",
  };
  if (changes || left)
    json.second = {
      kind: "corrections",
      words: changes ? "Your changes" : "Your answers",
      of: "as JSON",
    };
  if (!pictures) return [markdown, json];
  markdown.words +=
    " With pictures: also a folder of the pictures that it links, in one zip.";
  markdown.second = {
    kind: "markdown_pictures",
    words: "With pictures",
    of: "of the Markdown, in a zip",
  };
  const words = holding(pictures, Boolean(pictures_note));
  return [markdown, { kind: "pictures", name: "Pictures", words }, json];
}

/** @param {number} count */
const counted = (count) => count.toLocaleString("en-US");

/**
 * What the zip of the pictures holds.
 *
 * @param {number} count
 * @param {boolean} noted Whether it may not take them all.
 */
const holding = (count, noted) =>
  count === 1
    ? "1 picture, cut from its page, in one zip."
    : `${noted ? "Up to " : ""}${counted(count)} pictures, cut from the pages, in one zip.`;

/**
 * What a zip of pictures leaves out, as the answer's header tells it: how many it
 * holds of how many, and how many are not in it by each reason that its
 * `figures.json` gives. Nothing where it holds them all.
 *
 * @param {string | null} header
 */
export function leftOut(header) {
  let told;
  try {
    told = JSON.parse(decodeURIComponent(header ?? ""));
  } catch {
    return "";
  }
  const left = Object.entries(told?.not ?? {});
  if (!left.length) return "";
  const why = left.map(([reason, count]) => `${counted(Number(count))} (${reason})`);
  const held = `${counted(told.saved)} of ${counted(told.of)} pictures.`;
  return `${held} Not in it: ${why.join(", ")}.`;
}

/**
 * The address of a file, or with no kind of what there is to take.
 *
 * @param {string} id @param {File | undefined} kind
 * @param {{ asRead: boolean, unsaved: boolean }} how
 */
export function addressOf(id, kind, { asRead, unsaved }) {
  const said = new URLSearchParams();
  if (asRead && kind !== "json" && kind !== "corrections") said.set("as_read", "1");
  if (unsaved) said.set("unsaved", "1");
  const file = kind ? `/${kind}` : "";
  return `${documentPath(id)}/downloads${file}${said.size ? `?${said}` : ""}`;
}

/** The name that the answer's `Content-Disposition` gives the file.
 * @param {string | null} header @param {File} kind */
export function nameOf(header, kind) {
  const given = /filename\*=UTF-8''([^;]+)$/.exec(header ?? "")?.[1];
  try {
    if (given) return decodeURIComponent(given);
  } catch {
    // Not written as a name is: it is not guessed at.
  }
  return `document.${ENDINGS[kind]}`;
}
