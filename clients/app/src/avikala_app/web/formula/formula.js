// Formulas as MathML, made by Temml (C311), which is loaded at the first one. A
// formula is a string of a document, so Temml draws it apart from the page, and
// only what is known to be harmless in what it made is put in the page. One that
// cannot be drawn keeps its source, and says why.

import { named, reorders } from "../text/controls.js";
import { marked } from "../text/marked.js";
import { html } from "../vendor/lit-html/lit-html.js";
import { macros, problem, reason } from "./rules.js";

/**
 * @typedef {HTMLElement & { latex?: string, drawnFor?: string }} Holder Where one
 *   formula stands: `latex` is what it holds, and `drawnFor` what was drawn there.
 */

/**
 * A formula in its place: its source until it is drawn. What is in `.drawn` is this
 * module's, and lit-html leaves it alone.
 *
 * @param {string} latex
 * @param {boolean} display Whether it stands apart from the text.
 */
export const formulaView = (latex, display) =>
  display
    ? html`<div class="tex display" .latex=${latex}><div class="drawn"></div><pre
        class="source" dir="ltr">${marked(latex)}</pre></div>`
    : html`<span class="tex" .latex=${latex}><code class="source">${marked(latex)}</code><span class="drawn"></span></span>`;

/** @type {typeof import("../vendor/temml/temml.mjs").default | null | undefined} */
let temml;
/** @type {Promise<void> | undefined} */
let loading;

const load = () => {
  loading ??= import("../vendor/temml/temml.mjs").then(
    (module) => {
      temml = module.default;
    },
    () => {
      temml = null;
    },
  );
  return loading;
};

/** Whether the library that draws formulas could not be loaded. */
export const formulasMissing = () => temml === null;

/**
 * Draw the formulas in `root` that are not drawn yet. Where Temml is not there yet,
 * what will have loaded it is returned, to be drawn again then.
 *
 * @param {Element} root
 * @returns {Promise<void> | null}
 */
export function drawFormulas(root) {
  const waiting = /** @type {Holder[]} */ ([...root.querySelectorAll(".tex")]).filter(
    (holder) => holder.drawnFor !== holder.latex,
  );
  if (waiting.length === 0) return null;
  if (temml === undefined) return load();
  for (const holder of waiting) draw(holder);
  return null;
}

/** @param {Holder} holder */
function draw(holder) {
  const latex = holder.latex ?? "";
  holder.drawnFor = latex;
  const drawn = /** @type {Element} */ (holder.querySelector(".drawn"));
  /** @type {HTMLElement | undefined} */
  let made;
  let why = temml ? problem(latex) : "The library that draws formulas did not load.";
  if (!why && temml) {
    made = document.createElement("span");
    try {
      temml.render(latex, made, {
        displayMode: holder.classList.contains("display"),
        throwOnError: true,
        trust: false,
        maxExpand: 1000,
        maxSize: [20, 200],
        macros: macros(),
      });
      // In a numbered environment, Temml puts an empty hook of HTML for a count
      // of its styles, which the app does not keep.
      for (const hook of made.querySelectorAll("span.tml-eqn"))
        if (!hook.hasChildNodes()) hook.remove();
      why = unfit(made);
    } catch (error) {
      why = `${reason(error)}.`;
    }
  }
  holder.classList.toggle("is-drawn", !why);
  if (why) {
    const note = document.createElement("span");
    note.className = "why";
    note.textContent = `This formula could not be drawn. ${named(why)}`;
    drawn.replaceChildren(note);
  } else {
    drawn.replaceChildren(.../** @type {HTMLElement} */ (made).childNodes);
    repaint(drawn);
  }
}

/**
 * WebKit works out the offset that Temml's styles give an accent, but paints it
 * only once the style changes again: change it, and back.
 *
 * @param {Element} drawn
 */
function repaint(drawn) {
  for (const node of drawn.querySelectorAll('[class*="wbk"]')) {
    const { style } = /** @type {MathMLElement} */ (node);
    const own = style.transform;
    style.transform = "translate(0px, 0px)";
    node.getBoundingClientRect();
    style.transform = own;
  }
}

const MATHML = "http://www.w3.org/1998/Math/MathML";
// What a formula is drawn with. No `a`, `img` or other element that could ask for
// something, and no attribute that names a part of the page or points anywhere.
const TAGS = new Set(
  "math mi mo mn mtext ms mspace mrow mfrac msqrt mroot mstyle msub msup msubsup munder mover munderover mmultiscripts mprescripts none mtable mtr mtd mpadded mphantom menclose semantics".split(
    " ",
  ),
);
const ATTRIBUTES = new Set(
  "accent accentunder align class columnalign columnlines columnspacing columnspan depth display displaystyle fence form frame height largeop linethickness lspace mathbackground mathcolor mathsize mathvariant maxsize minsize movablelimits notation rowalign rowlines rowspacing rowspan rspace scriptlevel separator side stretchy style symmetric voffset width xmlns".split(
    " ",
  ),
);
const MOST_NODES = 4000;
const MOST_DEEP = 60;
// A line of a fraction is thin: one as thick as this paints a bar.
const THICKEST_LINE = 0.3;
// A size, and how many of each unit make about an em.
const SIZE = /(-?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)\s*(em|ex|pt|pc|px|cm|mm|in)/g;
const PER_EM = { em: 1, ex: 2, pt: 10, pc: 0.8, px: 16, cm: 0.35, mm: 3.5, in: 0.14 };

/** The lengths written in `said`, in ems. @param {string} said */
const lengths = (said) =>
  [...said.matchAll(SIZE)].map(
    ([, number, unit]) =>
      Number(number) / PER_EM[/** @type {keyof typeof PER_EM} */ (unit)],
  );

/**
 * Whether a size would throw things far, or pull one over another: Temml's own
 * spacing pulls by less than half an em.
 *
 * @param {string} said
 */
const outsized = (said) => lengths(said).some((em) => em > 50 || em < -0.5);

/**
 * Why what Temml made is not to be put in the page, or null.
 *
 * @param {Element} made
 */
function unfit(made) {
  if (reorders(made.textContent ?? "")) return "It holds characters that reorder text.";
  /** @type {[Element, number][]} */
  const found = [...made.children].map((child) => [child, 1]);
  let count = 0;
  for (let at = found.pop(); at; at = found.pop()) {
    const [node, depth] = at;
    count += 1;
    if (count > MOST_NODES) return "It is too large to draw.";
    if (depth > MOST_DEEP) return "It is nested too deeply to draw.";
    if (node.namespaceURI !== MATHML || !TAGS.has(node.localName))
      return "It asks for something that the app does not draw.";
    for (const { name, value } of node.attributes) {
      if (!ATTRIBUTES.has(name) || value.includes("url("))
        return "It asks for something that the app does not draw.";
      if (name !== "class" && outsized(value))
        return "Its sizes are too large to draw.";
      if (name === "linethickness" && lengths(value).some((em) => em > THICKEST_LINE))
        return "Its sizes are too large to draw.";
    }
    for (const child of node.children) found.push([child, depth + 1]);
  }
  return null;
}
