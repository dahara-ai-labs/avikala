// The second view, "One at a time": each place that needs a look fills the screen, the
// page's own picture above and what was read right below it, at the same width. The
// places stand beside it as a list of contents.

import { announce, h, plural } from "./dom.js";
import { drawCrop } from "./paper.js";
import { drawBlock } from "./read.js";
import { applyTheme, themeButton, viewLinks } from "./shell.js";
import { icon, KINDS, sign } from "./signs.js";
import { load, Store } from "./store.js";

const query = new URLSearchParams(location.search);
applyTheme(query.get("theme"));
const store = new Store(await load(query.get("doc") ?? "statement")).recall();
const { document: file } = store;
document.title = `${file.name}, one at a time`;

const steps = store.steps();
let here = Math.max(0, steps.findIndex((entry) => entry.id === query.get("at")));
let whole = false;
let editing;
let message;

const address = (view) => `${view}.html?doc=${store.folder}${steps[here] ? `&at=${steps[here].id}` : ""}`;
const count = h("p", { class: "status button plain", role: "status" });
const list = h("ol");
const stage = h("main", { class: "stage", tabindex: -1 });
document.body.append(
  h(
    "div",
    { class: "one" },
    h(
      "header",
      { class: "masthead" },
      h("a", { class: "button plain icon back", href: "side.html?state=empty", "aria-label": "Documents", title: "Documents" }, icon("back")),
      h("div", { class: "name" }, h("h1", null, h("bdi", null, file.name)), h("span", { class: "quiet" }, plural(file.pages.length, "page", "pages"))),
      viewLinks("one", address),
      h("div", { class: "rest" }, count, h("button", { class: "button download", type: "button", "aria-label": "Download", on: { click: finish } }, icon("download"), h("span", null, "Download")), themeButton()),
    ),
    viewLinks("one", address, ["Text", "Page"].map((side) => h("a", { href: address("side"), on: { click: (event) => { event.currentTarget.href = `${address("side")}&side=${side.toLowerCase()}`; } } }, side))),
    h("div", { class: steps.length ? "sheet" : "sheet alone" }, steps.length > 0 && h("nav", { class: "contents", "aria-label": "Places to look at" }, list), stage),
  ),
);

const stateWord = (entry) => ({ open: KINDS[entry.kind].word, cleared: "Corrected", looked_at: entry.kind === "failed" ? "Left unread" : "Left as read" })[store.state(entry)];

function drawContents() {
  const open = store.open();
  count.replaceChildren(...(open.length ? [sign(open[0].kind)] : [icon("check")]), h("span", { class: "long" }, open.length ? `${open.length} of ${steps.length} left` : steps.length ? "Every mark dealt with" : "No problem found"), h("span", { class: "short", "aria-hidden": "true" }, open.length || ""));
  list.replaceChildren(
    ...steps.map((entry, index) => {
      const state = store.state(entry);
      const now = index === here;
      return h(
        "li",
        null,
        h(
          "button",
          { type: "button", class: now ? "field" : undefined, "aria-current": now ? "step" : undefined, data: { state, kind: now ? tone(entry) : undefined }, on: { click: () => go(index) } },
          h("span", { class: "folio" }, h("span", { class: "away" }, "Page "), entry.page),
          h("span", { class: "what" }, h("strong", null, stateWord(entry)), h("span", { class: "short" }, entry.rows ? `Row ${entry.rows[0]} of the table` : "A paragraph")),
          state === "open" ? sign(entry.kind) : state === "cleared" ? sign("corrected") : icon("check"),
        ),
      );
    }),
  );
}

const tone = (finding) => ({ open: finding.kind, cleared: "corrected", looked_at: "could_not_be_judged" })[store.state(finding)];

function draw() {
  drawContents();
  const finding = steps[here];
  if (!finding) return stage.replaceChildren(h("div", { class: "end" }, h("h2", null, "No problem found"), h("p", null, "Every part was read, and every sum that could be checked holds. A mistake that these checks cannot see is still possible."), h("a", { class: "button", href: address("side") }, "See it side by side")));
  const element = store.element(finding.element);
  const page = file.pages[finding.page - 1];
  const state = store.state(finding);
  const table = element.blocks[0]?.table;
  const evidence = h("div", { class: `evidence${table ? " tabled" : ""}${element.box[2] - element.box[0] > 0.6 ? " broad" : ""}`, tabindex: 0, role: "region", "aria-label": "The page" }, whole ? h("img", { class: "sheet-picture", src: store.picture(page.number), alt: `Page ${page.number}` }) : drawCrop({ ...page, picture: store.picture(page.number) }, element, "This part of the page"));
  const reading = h("div", { class: "reading read" });
  if (table) reading.append(drawRows(element, table, finding));
  else reading.append(editing ? h("textarea", { "aria-label": "What the page says", placeholder: "Type what the page says here" }, store.now({ element: element.id, block: 1 })) : h("p", { class: "voice" }, store.now({ element: element.id, block: 1 }) || "Nothing was read here."));
  const last = store.open().length === 0;
  stage.replaceChildren(
    h(
      "header",
      { class: "field", data: { kind: editing ? "corrected" : tone(finding) } },
      h("h2", null, editing ? "Type what the page says" : stateWord(finding)),
      h("p", { class: "why" }, state === "cleared" && !editing ? "The figures here now hold together." : finding.reason),
      h("div", { class: "walk" }, h("button", { class: "button icon", type: "button", "aria-label": "Place before", disabled: here === 0, on: { click: () => go(here - 1) } }, icon("back")), h("button", { class: "button icon", type: "button", "aria-label": "Next place", disabled: here === steps.length - 1, on: { click: () => go(here + 1) } }, icon("next"))),
    ),
    h("section", { class: "half page" }, h("div", { class: "label" }, h("h3", null, "On the page"), h("button", { class: "button plain", type: "button", on: { click: () => { whole = !whole; draw(); } } }, icon(whole ? "larger" : "smaller"), whole ? "This part" : "Whole page", h("kbd", null, "Z"))), evidence),
    h("section", { class: "half text" }, h("div", { class: "label" }, h("h3", null, "As it was read"), message && h("p", { class: "said", role: "status" }, message)), reading),
    h(
      "footer",
      null,
      editing
        ? [h("button", { class: "button main", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: save } }, "Save", h("kbd", null, "Enter")), h("button", { class: "button", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: leave } }, "Leave as it was", h("kbd", null, "Esc"))]
        : state === "open"
          ? [h("button", { class: "button main", type: "button", on: { click: edit } }, finding.kind === "failed" ? "Type what it says" : !finding.columns && finding.kind === "does_not_add_up" ? "Add the missing row" : "Correct", h("kbd", null, "E")), h("button", { class: "button", type: "button", on: { click: accept } }, finding.kind === "failed" ? "Leave it unread" : "Right as read", h("kbd", null, "A")), h("button", { class: "button plain", type: "button", on: { click: () => go(nextOpen()) } }, "Later", h("kbd", null, "J"))]
          : [last ? h("button", { class: "button main", type: "button", on: { click: finish } }, icon("download"), "Download") : h("button", { class: "button main", type: "button", on: { click: () => go(nextOpen()) } }, "Next", h("kbd", null, "J")), h("button", { class: "button", type: "button", on: { click: undo } }, icon("undo"), "Undo", h("kbd", null, "U"))],
    ),
  );
  if (table && !whole) {
    // Where a row stands on the page is not known, so this only scrolls near it.
    const near = (finding.rows[0] - 0.5) / table.rows;
    evidence.scrollLeft = (((finding.columns?.[0] ?? 1) - 0.5) / table.columns) * evidence.scrollWidth - evidence.clientWidth / 2;
    evidence.scrollTop = near * evidence.scrollHeight - evidence.clientHeight / 2;
  }
  const field = stage.querySelector("input, textarea");
  if (editing && field) {
    field.focus();
    field.select();
  }
}

/** The marked row with the rows around it, in the columns of the page. */
function drawRows(element, table, finding) {
  const row = finding.rows[0];
  const from = Math.max(2, Math.min(row - 2, table.rows - 3));
  const shown = new Set([1, ...Array.from({ length: 4 }, (_, index) => from + index)]);
  const open = store.state(finding) === "open";
  const missing = finding.kind === "does_not_add_up" && !finding.columns;
  const node = drawBlock(
    { kind: "table", table },
    {
      cell(cell, value) {
        const place = { element: element.id, block: 1, row: value.row, column: value.column };
        const own = store.at(place);
        const marked = finding.rows.includes(value.row) && (finding.columns ? finding.columns.includes(value.column) : value.absent);
        if (editing && editing !== "row" && value.row === row && value.column === editing) {
          cell.className = "editing figures";
          cell.replaceChildren(h("input", { type: "text", "aria-label": "What the page says", value: store.now(place) }));
        } else if (own) {
          cell.dataset.kind = "corrected";
          cell.classList.remove("absent");
          cell.title = `Read as ${own.read || "nothing"}`;
          cell.replaceChildren(sign("corrected"), own.now);
        } else if (marked && open) {
          cell.dataset.kind = finding.kind;
          cell.prepend(sign(finding.kind));
        }
      },
      row(line, number) {
        line.hidden = !shown.has(number);
        if (number === row && open) line.dataset.kind = finding.kind;
        if (number === row && missing && open) line.classList.add("gap");
      },
    },
  );
  const at = node.querySelector(`tr[data-row="${row}"]`);
  for (const entry of store.added(element.id, row)) at.before(h("tr", { class: "added", data: { kind: "corrected" } }, entry.now.map((text, index) => h("td", { class: index > 1 ? "figures" : undefined }, index === 0 && sign("corrected"), h("span", { class: "now" }, text)))));
  if (editing === "row") {
    const heads = table.cells.filter((cell) => cell.row === 1);
    at.before(h("tr", { class: "added editing" }, heads.map((head, index) => h("td", { class: `editing${index > 1 ? " figures" : ""}` }, h("input", { type: "text", "aria-label": head.text, placeholder: head.text })))));
  }
  return node;
}

function go(index) {
  if (index < 0 || index >= steps.length) return;
  here = index;
  editing = undefined;
  message = undefined;
  whole = false;
  draw();
  stage.scrollTop = 0;
  announce(`${stateWord(steps[here])}, page ${steps[here].page}. ${steps[here].reason}`);
}

function nextOpen() {
  const open = new Set(store.open().map((entry) => entry.id));
  for (let by = 1; by <= steps.length; by += 1) if (open.has(steps[(here + by) % steps.length].id)) return (here + by) % steps.length;
  return here;
}

function edit() {
  const finding = steps[here];
  if (!finding || store.state(finding) !== "open") return;
  const table = store.element(finding.element).blocks[0]?.table;
  editing = !table ? "text" : finding.columns ? finding.columns[0] : finding.kind === "does_not_add_up" ? "row" : table.columns;
  draw();
}

function save() {
  const finding = steps[here];
  const fields = [...stage.querySelectorAll("input, textarea")].map((field) => field.value.trim());
  if (editing === "row") {
    if (!fields.some(Boolean)) return leave();
    store.add({ row_added: { element: finding.element, block: 1, before: finding.rows[0] }, now: fields });
  } else {
    const place = { element: finding.element, block: 1, ...(editing === "text" ? {} : { row: finding.rows[0], column: editing }) };
    if (fields[0] === store.now(place)) return leave();
    store.add({ place, read: store.read(place), now: fields[0] });
  }
  const { columns } = store.element(finding.element).blocks[0]?.table ?? {};
  const again = finding.kind === "doubtful" && store.state(finding) === "open" && editing !== columns;
  editing = again ? columns : undefined;
  message = again ? "Now the empty cell of this row." : store.state(finding) === "open" ? "It still does not add up with that figure." : undefined;
  draw();
  if (!editing) stage.focus();
}

function leave() {
  editing = undefined;
  draw();
  stage.focus();
}

function accept() {
  const finding = steps[here];
  if (!finding || store.state(finding) !== "open") return;
  store.add({ finding: finding.id, looked_at: true });
  draw();
}

function undo() {
  message = store.undo() ? "Taken back." : "There is nothing to take back.";
  draw();
}

function finish() {
  message = "In this design nothing is downloaded.";
  draw();
}

document.addEventListener("keydown", (event) => {
  if (event.target.matches("input, textarea")) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") leave();
    return;
  }
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const run = { j: () => go(store.open().length ? nextOpen() : here + 1), k: () => go(here - 1), e: edit, a: accept, u: undo, z: () => { whole = !whole; draw(); }, v: () => { location.href = address("side"); } }[event.key];
  if (!run) return;
  event.preventDefault();
  run();
});

draw();
if (query.get("edit")) edit();
document.documentElement.dataset.ready = "yes";
