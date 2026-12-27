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
  ["statement", "statement-march.pdf", 3, "4 places need a look", "doubtful"],
  ["invoice", "invoice-2026-0318.pdf", 1, "No problem found"],
  ["delivery", "delivery-note-4471.pdf", 1, "1 part not read", "failed"],
  ["report", "shrinkage-of-stoneware.pdf", 1, "1 place needs a look", "doubtful"],
];

export function drawHome(state) {
  const none = state === "no-engine";
  const refused = REFUSED[state];
  const input = h("input", { type: "file", class: "away", id: "file", "aria-label": "Choose a file", accept: ".pdf,.png,.jpg,.jpeg", tabindex: -1, on: { change: () => (location.href = "side.html?state=reading") } });
  const drop = h(
    "div",
    { class: "drop" },
    refused && h("div", { class: "refused", role: "alert", data: { kind: "failed" } }, sign("failed"), h("div", null, h("h2", null, refused[0]), h("p", null, refused[1]))),
    none
      ? [
          h("h1", null, "Nothing here can read a document yet"),
          h("p", null, "Reading is done by an engine, a program that runs on this computer. Start one in a terminal, and this page will notice."),
          h("p", { class: "command" }, h("code", null, "just mac-engine glm-ocr"), h("button", { class: "button", type: "button", on: { click: (event) => { navigator.clipboard?.writeText("just mac-engine glm-ocr"); event.currentTarget.textContent = "Copied"; } } }, "Copy")),
          h("p", { class: "quiet" }, "The first start downloads about 2.3 GB. The samples need none."),
        ]
      : [
          h("h1", null, "Drop a document here"),
          h("p", null, "PDF, PNG or JPEG, up to 100 MB and 500 pages."),
          h("button", { class: "button main", type: "button", on: { click: () => input.click() } }, "Choose a file"),
          input,
        ],
  );
  const page = h(
    "div",
    { class: "home" },
    h("header", { class: "bar" }, h("div", { class: "name" }, h("strong", null, "Documents")), h("p", { class: "engine" }, icon(none ? "minus" : "check"), none ? "No engine is running" : "Ready. Everything is read on this computer, and nothing leaves it."), themeButton()),
    h(
      "main",
      null,
      drop,
      h(
        "section",
        { class: "kept" },
        h("h2", null, none ? "Samples" : "Your documents"),
        h(
          "ul",
          null,
          KEPT.map(([folder, name, count, words, kind]) =>
            h(
              "li",
              null,
              h(
                "a",
                { href: `side.html?doc=${folder}` },
                h("span", { class: `cover ${folder}` }, h("img", { src: `../samples/${folder}/pages/1.webp`, alt: "" })),
                h("span", { class: "what" }, h("strong", null, name), h("span", { class: "quiet" }, plural(count, "page", "pages")), h("span", { class: "state" }, kind && sign(kind), words)),
              ),
              !none && h("button", { class: "button plain icon", type: "button", "aria-label": `Delete ${name}`, title: "Delete" }, icon("bin")),
            ),
          ),
        ),
        !none && h("p", { class: "quiet small" }, "Kept in a folder that only you can read, until you delete them. ", h("button", { class: "link", type: "button" }, "Delete all")),
      ),
    ),
  );
  document.body.append(page);
  for (const type of ["dragenter", "dragover"]) document.addEventListener(type, (event) => { event.preventDefault(); drop.classList.add("over"); });
  document.addEventListener("dragleave", (event) => event.relatedTarget === null && drop.classList.remove("over"));
  document.addEventListener("drop", (event) => { event.preventDefault(); location.href = "side.html?state=reading"; });
  document.documentElement.dataset.ready = "yes";
}
