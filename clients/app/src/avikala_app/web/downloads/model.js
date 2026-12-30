// What a document is taken away as (14.9): which files there are of it, the
// address each is asked for at, and the name it is saved under. Nothing here
// touches the page, so that it can be tested by itself.

import { documentPath } from "../api.js";
import { live } from "../reading/words.js";

/** @typedef {import("../types.js").Offer} Offer */
/** @typedef {"xlsx" | "csv" | "markdown" | "markdown_pictures" | "pictures" |
 *   "json" | "corrections"} Kind */

/**
 * @typedef {object} Format One row of the files.
 * @property {Kind} kind
 * @property {string} name
 * @property {string} words What it holds, in a sentence.
 * @property {{ kind: "corrections", words: string }} [second] A file that goes
 *   with it.
 */

/** @type {Record<Kind, string>} */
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
 * The files of a document, the tables first as they are what a person with
 * figures came for.
 *
 * @param {Offer} offer @param {boolean} asRead Whether they are asked for as the
 *   document was read.
 * @returns {Format[]}
 */
export function formats(offer, asRead) {
  const { changes, left, tables, no_excel, no_csv, pictures, pictures_note } = offer;
  const whose = asRead || !changes ? "" : " and what you changed";
  /** @type {Format[]} */
  const made = [];
  if (tables && !no_excel)
    made.push({
      kind: "xlsx",
      name: "Excel",
      words: `Each table on a sheet of its own, with what was found${whose}.`,
    });
  if (tables && !no_csv)
    made.push({
      kind: "csv",
      name: "CSV",
      words: "The same tables as CSV files, in one zip.",
    });
  made.push({
    kind: "markdown",
    name: "Markdown",
    words: "The text of every page, in reading order.",
  });
  if (pictures)
    made.push(
      {
        kind: "markdown_pictures",
        name: "Markdown with pictures",
        words: "The Markdown and a folder of the pictures that it links, in one zip.",
      },
      {
        kind: "pictures",
        name: "Pictures",
        words: holding(pictures, Boolean(pictures_note)),
      },
    );
  made.push({
    kind: "json",
    name: "JSON",
    words: "The result as read, for programs. What you did is a file of its own.",
    ...(changes || left
      ? {
          second: {
            kind: /** @type {const} */ ("corrections"),
            words: changes ? "Your changes" : "Your answers",
          },
        }
      : {}),
  });
  return made;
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
 * @param {string} id @param {Kind | undefined} kind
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
 * @param {string | null} header @param {Kind} kind */
export function nameOf(header, kind) {
  const given = /filename\*=UTF-8''([^;]+)$/.exec(header ?? "")?.[1];
  try {
    if (given) return decodeURIComponent(given);
  } catch {
    // Not written as a name is: it is not guessed at.
  }
  return `document.${ENDINGS[kind]}`;
}
