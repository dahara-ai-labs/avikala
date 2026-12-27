// Nothing opened yet: a place to drop a document, what is kept, and the samples.

import { h, plural } from "./dom.js";
import { themeButton } from "./shell.js";
import { icon, sign } from "./signs.js";

const REFUSED = {
  "refused-large": ["annual-accounts.pdf is too large", "It has 184 MB, and the app takes documents of up to 100 MB. A copy saved with smaller pictures, or in parts, may fit."],
  "refused-pages": ["all-minutes.pdf has too many pages", "It has 1,204 pages, and the app takes up to 500. Split it and drop in one part at a time."],
  "refused-password": ["payslip.pdf needs a password", "The app cannot open it as it is. Save a copy without the password and drop that in."],
  "refused-type": ["figures.xlsx is not a PDF or a picture", "The app reads PDF, PNG and JPEG. Save it as a PDF, for example by printing to one."],
};

const KEPT = [
  ["statement", "statement-march.pdf", 3, "4 places need a look", "several"],
  ["invoice", "invoice-2026-0318.pdf", 1, "No problem found"],
  ["delivery", "delivery-note-4471.pdf", 1, "2 places need a look", "several"],
  ["report", "shrinkage-of-stoneware.pdf", 1, "1 place needs a look", "doubtful"],
];

// The headline comes into focus from left to right, as reading does.
const CUTS = ["cut-70", "cut-50", "cut-35", "cut-0"];
// A phone breaks the first line in two.
const focus = (...parts) => h("h1", { "aria-label": parts.map((line) => line.filter((text) => text !== "|").join("")).join(" ") }, parts.map((line, index) => [index > 0 && h("br"), line.map((text, step) => (text === "|" ? h("br", { class: "narrow" }) : h("span", { class: CUTS[Math.min(3, step + index)], "aria-hidden": "true" }, text)))]));

export function drawHome(state) {
  const none = state === "no-engine";
  const refused = REFUSED[state];
  const input = h("input", { type: "file", class: "away", id: "file", "aria-label": "Choose a file", accept: ".pdf,.png,.jpg,.jpeg", tabindex: -1, on: { change: () => (location.href = "side.html?state=reading") } });
  const choose = (words) => h("button", { class: "button main", type: "button", on: { click: () => input.click() } }, words);
  const cover = h(
    "main",
    { class: `cover${refused ? " refused field" : ""}`, data: { kind: refused ? "failed" : undefined } },
    refused
      ? [h("h1", { role: "alert" }, refused[0]), h("p", { class: "lead" }, refused[1]), h("div", { class: "how" }, choose("Choose another file"))]
      : none
        ? [
            focus(["No ", "engine"], ["y", "et."]),
            h("p", { class: "lead" }, "Reading is done by an engine, a program that runs on this computer. Start one in a terminal, and this page will notice."),
            h("div", { class: "how" }, h("div", { class: "command" }, h("code", null, "just mac-engine glm-ocr"), h("button", { class: "button", type: "button", on: { click: (event) => { navigator.clipboard?.writeText("just mac-engine glm-ocr"); event.currentTarget.textContent = "Copied"; } } }, "Copy")), h("p", null, "The first start downloads about 2.3 GB. The samples need none.")),
          ]
        : [focus(["Dr", "op a"], ["docu", "ment ", "|", "here."]), h("div", { class: "how" }, choose("Choose a file"), h("p", null, "PDF, PNG or JPEG, up to 100 MB and 500 pages."))],
    input,
  );
  document.body.append(
    h(
      "div",
      { class: "home" },
      h("header", { class: "masthead" }, h("p", { class: "engine" }, icon(none ? "minus" : "check"), none ? "No engine is running." : "Everything is read on this computer, and nothing leaves it."), h("div", { class: "rest" }, themeButton())),
      cover,
      h(
        "section",
        { class: "issues" },
        h("div", null, h("h2", null, none ? "Samples" : "Your documents"), !none && h("p", { class: "quiet" }, "Kept where only you can read them, until you delete them. ", h("button", { class: "link", type: "button" }, "Delete all"))),
        h(
          "ul",
          null,
          KEPT.map(([folder, name, count, words, kind]) =>
            h(
              "li",
              { class: folder },
              h("a", { href: `side.html?doc=${folder}` }, h("span", { class: "front" }, h("img", { src: `../samples/${folder}/pages/1.webp`, alt: "" })), h("span", { class: "what" }, h("strong", null, name), h("span", { class: "quiet" }, plural(count, "page", "pages")), h("span", { class: "state" }, kind && (kind === "several" ? icon("list") : sign(kind)), words))),
              !none && h("button", { class: "link bin", type: "button", "aria-label": `Delete ${name}` }, "Delete"),
            ),
          ),
        ),
      ),
    ),
  );
  for (const type of ["dragenter", "dragover"]) document.addEventListener(type, (event) => { event.preventDefault(); cover.classList.add("over"); });
  document.addEventListener("dragleave", (event) => event.relatedTarget === null && cover.classList.remove("over"));
  document.addEventListener("drop", (event) => { event.preventDefault(); location.href = "side.html?state=reading"; });
  document.documentElement.dataset.ready = "yes";
}
