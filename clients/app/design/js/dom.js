// Building elements. Text is only ever set as text, never as markup.

const SVG = "http://www.w3.org/2000/svg";
const MATHML = "http://www.w3.org/1998/Math/MathML";

function fill(node, props, children) {
  for (const [name, value] of Object.entries(props ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "class") node.setAttribute("class", value);
    else if (name === "on") for (const [type, run] of Object.entries(value)) node.addEventListener(type, run);
    else if (name === "data") for (const [key, item] of Object.entries(value)) item !== undefined && item !== null && (node.dataset[key] = item);
    else if (name === "style") for (const [key, item] of Object.entries(value)) node.style.setProperty(key, item);
    else node.setAttribute(name, value === true ? "" : String(value));
  }
  for (const child of children.flat(3)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export const h = (tag, props, ...children) => fill(document.createElement(tag), props, children);
export const svg = (tag, props, ...children) => fill(document.createElementNS(SVG, tag), props, children);
export const math = (tag, props, ...children) => fill(document.createElementNS(MATHML, tag), props, children);

export const stillness = matchMedia("(prefers-reduced-motion: reduce)");

export function plural(count, one, many) {
  return `${count} ${count === 1 ? one : many}`;
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
/** A small number as a headline says it. */
export const inWords = (count) => WORDS[count] ?? String(count);

/** A headline. One that holds a figure is not set in the display face, whose 1 looks
 * like an I. */
export function headline(text) {
  return h("h2", { class: /\d/.test(text) ? "counted" : undefined, tabindex: -1 }, text);
}

const ANNOUNCER = h("div", { class: "away", role: "status" });
/** Says something to a screen reader. */
export function announce(text) {
  if (!ANNOUNCER.isConnected) document.body.append(ANNOUNCER);
  ANNOUNCER.textContent = text;
}
