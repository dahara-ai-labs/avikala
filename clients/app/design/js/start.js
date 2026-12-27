// The start page of the design: the two directions, every state, what to compare and
// what to answer.

import { h } from "./dom.js";
import { applyTheme, themeButton } from "./shell.js";
import { KINDS, sign } from "./signs.js";
import { STATES } from "./states.js";

// Corrections made on an earlier visit do not belong to this one.
addEventListener("pageshow", () => sessionStorage.clear());
sessionStorage.clear();
applyTheme();

const VIEWS = [
  ["Side by side", "side.html?doc=statement&at=p1-f1", "The whole document, page beside text. A ribbon ties each part to its other half."],
  ["One at a time", "one.html?doc=statement&at=p2-f1", "Only the places that need a look, each with the page right above what was read."],
];

const preview = (address, theme, title) => h("div", { class: "preview" }, h("iframe", { src: `${address}&theme=${theme}`, title, tabindex: -1, loading: "lazy", scrolling: "no" }));

const QUESTIONS = [
  ["The look", "An editor’s desk: red pencil, highlighter, blue pencil, black-out. Is this the magazine you had in mind?"],
  ["Two views", "A switch at the top, or V. Your place and your corrections go along. Which should open first?"],
  ["The words", "“Does not add up”, “Doubtful”, “Not read”, “Could not be judged”, “Right as read”, “Change it”. Would you say it so?"],
  ["Correcting", "Press E, type, Enter. In the first view it goes straight on to the next mark; in the second it waits for you."],
  ["A lost row", "It can be added in this design. The plan does not have that yet."],
  ["The typefaces", "Redaction and Atkinson Hyperlegible Next, both under the SIL Open Font License 1.1, which our licence rules do not name yet."],
  ["Formulas", "Temml or KaTeX, by eye, in the pictures above."],
  ["What is missing?", "Anything you looked for and did not find."],
];

document.body.append(
  h(
    "main",
    { class: "start" },
    h("header", null, h("h1", null, "One document, two ways to check it"), themeButton()),
    h("p", { class: "lead" }, "A design to click through, by mouse or by keyboard, on documents we made up. Nothing is really read, saved or downloaded."),
    h("section", { class: "directions", "aria-label": "The two views" }, VIEWS.map(([name, address, what]) => h("article", null, preview(address, "light", `${name}, light`), h("h2", null, name), h("p", null, what), h("p", { class: "open" }, h("a", { class: "button main", href: address }, `Open ${name}`))))),
    h("section", { class: "directions dark", "aria-label": "In the dark, and the cover" }, preview("side.html?doc=statement&at=p2-f2", "dark", "Side by side, dark"), preview("side.html?state=empty", "dark", "Nothing opened yet, dark")),
    h("section", null, h("h2", null, "What the colours mean"), h("p", null, "Colour is used for these and for nothing else. Each has a sign and a word of its own as well."), h("ul", { class: "meanings" }, [...Object.entries(KINDS).map(([kind, { word }]) => [kind, word]), ["corrected", "Corrected"]].map(([kind, word]) => h("li", { class: "field", data: { kind } }, sign(kind), h("span", null, word))))),
    h("section", null, h("h2", null, "Every state"), h("div", { class: "states" }, STATES.map(([group, states]) => h("div", null, h("h3", null, group), h("ul", null, states.map(([, name, address]) => h("li", null, h("a", { href: address }, name)))))))),
    h("section", null, h("h2", null, "Formulas"), h("p", null, "The same seven formulas drawn by each library, as pictures."), h("img", { class: "specimen", src: "img/formulas.webp", alt: "Seven formulas drawn by Temml on the left and by KaTeX on the right" })),
    h("section", null, h("h2", null, "What we would like to know"), h("dl", { class: "questions" }, QUESTIONS.map(([name, text]) => h("div", null, h("dt", null, name), h("dd", null, text))))),
  ),
);
document.documentElement.dataset.ready = "yes";
