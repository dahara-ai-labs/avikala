// What the app does not draw of a formula, and why, before Temml sees it (C311).
// A formula is a string of a document: it may not define commands, make links or
// give anything of the page a name. Nothing here touches the page.

import { reorders } from "../text/controls.js";

/** The most characters of one formula that is drawn. */
export const MOST_LATEX = 5000;
// The most groups inside one another.
const MOST_DEPTH = 40;

/** @param {string} names @param {(name: string) => string} why */
const refused = (names, why) =>
  names.split(" ").map((name) => /** @type {[string, string]} */ ([name, why(name)]));

const uses = (/** @type {string} */ what) => (/** @type {string} */ name) =>
  `It uses \\${name}, which ${what}.`;

/**
 * The commands that are not drawn, and why. Every command of Temml is here, or
 * drawn without its pull (`macros`), or known to be harmless: a test sorts them.
 */
export const REFUSED = new Map([
  // What could put a part of a formula on top of other words, its own or not.
  ...refused(
    "raise lower raisebox rule kern mkern mskip hskip hspace @hspace @hspacer tmspace smash llap rlap clap mathllap mathrlap mathclap above reflectbox",
    uses("moves or overlaps what is written"),
  ),
  // What leaves a part of what was read unseen.
  ...refused(
    "phantom hphantom vphantom mathchoice TextOrMath @firstoftwo @secondoftwo @ifnextchar @ifstar",
    uses("leaves part of what is written unseen"),
  ),
  ...refused(
    "colorbox fcolorbox cancel bcancel xcancel sout cancelto",
    uses("paints over or behind what is written"),
  ),
  // A command that defines another could make a short formula a very long one.
  ...refused(
    "def gdef edef xdef let futurelet newcommand renewcommand providecommand newenvironment renewenvironment global long DeclareMathOperator definecolor",
    () => "It defines commands of its own, which the app does not run.",
  ),
  // `\label` gives a part of the page an ID and `\ref` makes a link, both named
  // by the document; `\sideset` writes a style the policy refuses (C311); the
  // rest make links, pictures, names, or any character at all.
  ...refused(
    "label ref eqref sideset href url includegraphics class id style data char @char",
    uses("the app does not draw"),
  ),
]);

// A row's space that pulls the next row up into it.
const PULLED_UP = /\\\\\*?\s*\[\s*-/;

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
    const why = command && REFUSED.get(command);
    if (why) return why;
  }
  if (PULLED_UP.test(latex)) return "It moves its rows over one another.";
  return null;
}

/**
 * Temml's table of macros, a new one for each formula as it writes into it: `\pmb`
 * draws the same symbols in bold, `\sideset` is refused (C311), and a negative
 * space is left out, so that nothing is pulled over what stands before it.
 *
 * @returns {Record<string, string>}
 */
export const macros = () => ({
  "\\pmb": "\\boldsymbol{#1}",
  "\\sideset": "\\avikalaNoSideset",
  "\\!": "",
  "\\negthinspace": "",
  "\\negmedspace": "",
  "\\negthickspace": "",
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
