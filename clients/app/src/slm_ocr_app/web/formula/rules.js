// What the app does not draw of a formula, and why, before Temml sees it (C311).
// A formula is a string of a document: it may not define commands, make links or
// give anything of the page a name. Nothing here touches the page.

import { reorders } from "../text/controls.js";

/** The most characters of one formula that is drawn. */
export const MOST_LATEX = 5000;
// The most groups inside one another.
const MOST_DEPTH = 40;

// A command that defines another could make a short formula a very long one.
const DEFINES = new Set(
  "def gdef edef xdef let futurelet newcommand renewcommand providecommand newenvironment renewenvironment global long DeclareMathOperator".split(
    " ",
  ),
);
// Commands that are not drawn: `\label` gives a part of the page an ID and `\ref`
// makes a link, both named by the document; `\cancelto` draws with a picture the
// policy does not allow; `\sideset` writes a style the policy refuses (C311).
const NOT_DRAWN = new Set(["label", "ref", "eqref", "cancelto", "sideset"]);

// A command, or an escaped character, which opens and closes nothing; a brace; or
// the mark of a comment.
const TOKEN = /\\(?<command>[a-zA-Z@]+|[\s\S])|(?<brace>[{}])|(?<comment>%)/g;

/**
 * Why `latex` is not to be drawn, in words, or null.
 *
 * @param {string} latex
 * @returns {string | null}
 */
export function problem(latex) {
  if (latex.length > MOST_LATEX) return "It is too long to draw.";
  if (reorders(latex)) return "It holds characters that reorder text.";
  let depth = 0;
  for (const { groups } of latex.matchAll(TOKEN)) {
    const { command, brace, comment } = groups ?? {};
    if (comment) return "It holds a % after which LaTeX reads nothing.";
    if (brace === "{") depth += 1;
    if (brace === "}") depth -= 1;
    if (depth > MOST_DEPTH) return "It is nested too deeply to draw.";
    if (command && DEFINES.has(command))
      return "It defines commands of its own, which the app does not run.";
    if (command && NOT_DRAWN.has(command))
      return `It uses \\${command}, which the app does not draw.`;
  }
  return null;
}

/**
 * Temml's table of macros, a new one for each formula as it writes into it: `\pmb`
 * draws the same symbols in bold, and `\sideset` is refused (C311).
 *
 * @returns {Record<string, string>}
 */
export const macros = () => ({
  "\\pmb": "\\boldsymbol{#1}",
  "\\sideset": "\\slmNoSideset",
});

/**
 * What Temml says of a formula it could not draw, without the excerpt of the
 * formula that follows it.
 *
 * @param {unknown} error
 */
export function reason(error) {
  if (error instanceof RangeError) return "It is nested too deeply to draw";
  const said = error instanceof Error ? error.message : String(error);
  return said
    .replace(/^\s*ParseError:\s*/, "")
    .split(/ at position | at end of input/)[0]
    .trim()
    .slice(0, 120);
}
