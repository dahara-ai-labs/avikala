// The start page of the design: the two directions, every state, what to compare and
// what to answer.

import { h } from "./dom.js";
import { applyTheme, themeButton } from "./shell.js";
import { KINDS, sign } from "./signs.js";
import { STATES } from "./states.js";

applyTheme();

const DIRECTIONS = [
  ["Side by side", "side.html?doc=statement&at=first", "side.html?doc=statement", "The page on the left, what was read on the right, and a band that ties each part to its other half. Good for reading a whole document and for finding your way.", "Recommended"],
  ["One at a time", "one.html?at=p2-f1", "one.html", "Only the places that need a look. The page’s own picture above, what was read right below it, at the same size. Good for getting through many marks quickly.", undefined],
];

const preview = (address, theme, title) => h("div", { class: "preview" }, h("iframe", { src: `${address}&theme=${theme}`, title, tabindex: -1, loading: "lazy", scrolling: "no" }));

const QUESTIONS = [
  ["Which direction?", "Side by side, One at a time, or the first with the second as its close-up view."],
  ["Colours and signs", "Can you tell the meanings apart at a glance? Is anything too loud or too quiet?"],
  ["The words", "“Does not add up”, “Doubtful”, “Not read”, “Could not be judged”, “Right as read”. Would you say it so?"],
  ["Correcting", "Press E, type, Enter: it saves at once and goes on to the next mark. Too fast, or right?"],
  ["A missing row", "Adding a row that was lost is in this design and not yet in the plan. Should it be?"],
  ["Typeface", "The computer’s own, or Atkinson Hyperlegible Next, made so that 0 and O, 1 and l look different?"],
  ["Formulas", "Temml or KaTeX, by eye, in the pictures above."],
  ["What is missing?", "Anything you looked for and did not find."],
];

document.body.append(
  h(
    "main",
    { class: "start" },
    h("header", null, h("h1", null, "The app, as a design to click through"), themeButton(), h("p", null, "Everything works by mouse and by keyboard, on documents we made up. Nothing is really read, saved or downloaded.")),
    h(
      "section",
      { class: "directions", "aria-label": "Two directions" },
      DIRECTIONS.map(([name, shown, opened, what, tag]) =>
        h("article", null, h("h2", null, name, tag && h("span", { class: "tag" }, tag)), h("p", null, what), h("p", { class: "open" }, h("a", { class: "button main", href: opened }, `Open ${name}`)), preview(shown, "light", `${name}, light`), preview(shown, "dark", `${name}, dark`)),
      ),
    ),
    h("section", null, h("h2", null, "The meanings"), h("p", null, "Colour is used for these and for nothing else. Each has a sign, an outline and a word of its own as well."), h("ul", { class: "meanings" }, [...Object.entries(KINDS).map(([kind, { word }]) => [kind, word]), ["corrected", "Corrected"], ["chosen", "Chosen"]].map(([kind, word]) => h("li", { data: { kind } }, kind === "chosen" ? undefined : sign(kind), word)))),
    h("section", null, h("h2", null, "Every state"), h("p", null, "Shown in the first direction, as only the main screen was drawn twice."), h("div", { class: "states" }, STATES.map(([group, states]) => h("div", null, h("h3", null, group), h("ul", null, states.map(([, name, address]) => h("li", null, h("a", { href: address }, name)))))))),
    h("section", null, h("h2", null, "Formulas"), h("p", null, "The same seven formulas drawn by each library, as pictures."), h("img", { class: "sheet", src: "img/formulas.webp", alt: "Seven formulas drawn by Temml on the left and by KaTeX on the right" })),
    h("section", null, h("h2", null, "Typeface for what was read"), h("p", null, "The one on the right is free to use under the SIL Open Font License 1.1, which the project’s licence rules do not name yet."), h("img", { class: "sheet", src: "img/typefaces.webp", alt: "The same figures in the system’s typeface and in Atkinson Hyperlegible Next" })),
    h("section", null, h("h2", null, "What we would like to know"), h("dl", { class: "questions" }, QUESTIONS.map(([name, text]) => h("div", null, h("dt", null, name), h("dd", null, text))))),
  ),
);
document.documentElement.dataset.ready = "yes";
