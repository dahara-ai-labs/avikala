// The second view, "One at a time": each place that needs a look fills the screen, the
// page's own picture above and what was read right below it, at the same width. The
// places stand beside it as a list of contents.

import { announce, h, headline, plural } from "./dom.js";
import { drawCrop, drawStrips } from "./paper.js";
import { drawBlock } from "./read.js";
import { applyTheme, letterKeys, letterToggle, themeButton, viewLinks } from "./shell.js";
import { icon, KINDS, sign, signOf } from "./signs.js";
import { load, Store } from "./store.js";

const query = new URLSearchParams(location.search);
applyTheme(query.get("theme"));
const store = new Store(await load(query.get("doc") ?? "statement")).recall();
const { document: file } = store;
document.title = `${file.name}, one at a time`;

const steps = store.steps();
// The mark that was asked for, else the first from the page one comes from.
let here = steps.findIndex((entry) => entry.id === query.get("at"));
if (here < 0) here = Math.max(0, steps.findIndex((entry) => entry.page >= Number(query.get("page") ?? 1)));
let whole = false;
let editing;
let drawn; // what was being typed when the screen was last drawn
let message;

const address = (view) => `${view}.html?doc=${store.folder}${steps[here] ? `&at=${steps[here].id}` : ""}`;
const count = h("p", { class: "status button plain", role: "status" });
const list = h("ol");
const keyLine = (what, name) => h("li", null, h("span", null, what), h("span", null, name.split(" ").map((key) => h("kbd", null, key))));
const keys = h("dialog", { class: "keys", "aria-label": "Keys" }, h("div", { class: "overhead" }, h("h2", null, "Keys"), h("button", { class: "button plain icon", type: "button", "aria-label": "Close", on: { click: () => keys.close() } }, icon("close"))), h("ul", null, keyLine("Next place, place before", "J K"), keyLine("Change it", "E"), keyLine("Right as read", "A"), keyLine("Whole page", "Z"), keyLine("Undo", "U"), keyLine("Side by side, one at a time", "V")), letterToggle());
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
      h("div", { class: "rest" }, count, h("button", { class: "button download", type: "button", "aria-label": "Download", on: { click: finish } }, icon("download"), h("span", null, "Download")), h("button", { class: "button plain icon wide-only", type: "button", "aria-label": "Keys", title: "Keys (?)", on: { click: () => keys.showModal() } }, icon("keys")), themeButton()),
    ),
    viewLinks("one", address, ["Text", "Page"].map((side) => h("a", { href: address("side"), on: { click: (event) => { event.currentTarget.href = `${address("side")}&side=${side.toLowerCase()}`; } } }, side))),
    h("div", { class: steps.length ? "sheet" : "sheet alone" }, steps.length > 0 && h("nav", { class: "contents", "aria-label": "Places to look at" }, list), stage),
  ),
);

const stateWord = (entry) => ({ open: KINDS[entry.kind].word, cleared: "Corrected", looked_at: entry.kind === "failed" ? "Left unread" : "Left as read" })[store.state(entry)];

function drawContents() {
  const open = store.open();
  count.replaceChildren(...(open.length ? [signOf(open)] : [icon("check")]), h("span", { class: "long" }, open.length ? plural(open.length, "place needs a look", "places need a look") : steps.length ? "Every mark dealt with" : store.verdict().head), h("span", { class: "short", "aria-hidden": "true" }, open.length || ""));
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
          h("span", { class: "folio" }, h("span", { class: "away" }, "Page "), steps[index - 1]?.page === entry.page ? h("span", { class: "away" }, entry.page) : entry.page),
          h("span", { class: "what" }, h("strong", null, stateWord(entry)), h("span", { class: "short" }, store.rowName(entry) ?? "A paragraph")),
          state === "open" ? sign(entry.kind) : state === "cleared" ? sign("corrected") : icon("check"),
        ),
      );
    }),
  );
}

const tone = (finding) => ({ open: finding.kind, cleared: "corrected", looked_at: "settled" })[store.state(finding)];

function draw() {
  drawContents();
  const finding = steps[here];
  // What is being typed outlives a look at the whole page.
  const typed = editing && editing === drawn ? [...stage.querySelectorAll("input, textarea")].map((field) => field.value) : undefined;
  drawn = editing;
  if (!finding) return stage.replaceChildren(h("div", { class: "end" }, headline(store.verdict().head), h("p", null, store.verdict().text), h("a", { class: "button", href: address("side") }, "See it side by side")));
  const element = store.element(finding.element);
  const page = file.pages[finding.page - 1];
  const state = store.state(finding);
  const table = element.blocks[0]?.table;
  const evidence = h("div", { class: `evidence${table ? " tabled" : ""}${element.box[2] - element.box[0] > 0.6 ? " broad" : ""}`, tabindex: 0, role: "region", "aria-label": "The page" }, whole ? h("img", { class: "sheet-picture", src: store.picture(page.number), alt: `Page ${page.number}` }) : pictureOf(page, element, finding));
  const reading = h("div", { class: "reading read" });
  if (table) reading.append(drawRows(element, table, finding));
  else reading.append(editing ? h("textarea", { "aria-label": "What the page says", placeholder: "Type what the page says here" }, store.now({ element: element.id, block: 1 })) : h("p", { class: "voice" }, store.now({ element: element.id, block: 1 }) || "Nothing was read here."));
  const last = store.open().length === 0;
  stage.replaceChildren(
    h(
      "header",
      { class: "field", data: { kind: tone(finding) } },
      headline(editing ? "Type what the page says" : stateWord(finding)),
      h("p", { class: "why" }, state === "cleared" && !editing ? store.settled(finding) : finding.reason),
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
          ? [h("button", { class: "button main", type: "button", on: { click: edit } }, finding.kind === "failed" ? "Type what it says" : !finding.columns && finding.kind === "does_not_add_up" ? "Add the missing row" : "Change it", h("kbd", null, "E")), h("button", { class: "button", type: "button", on: { click: accept } }, finding.kind === "failed" ? "Leave it unread" : "Right as read", h("kbd", null, "A")), h("button", { class: "button plain", type: "button", on: { click: () => go(nextOpen()) } }, "Later", h("kbd", null, "J"))]
          : [last ? h("button", { class: "button main", type: "button", on: { click: finish } }, icon("download"), "Download") : h("button", { class: "button main", type: "button", on: { click: () => go(nextOpen()) } }, "Next", h("kbd", null, "J")), h("button", { class: "button", type: "button", on: { click: undo } }, icon("undo"), "Undo", h("kbd", null, "U"))],
    ),
  );
  if (table && !whole) {
    // Where a row stands on the page is not known, so this only scrolls near it.
    // The page's headings stay above, and four rows are shown whole.
    const row = evidence.querySelector(".half-strip").offsetHeight / table.rows;
    evidence.style.height = `${row * 5}px`;
    evidence.scrollTop = Math.max(0, finding.rows[0] - 4) * row;
  }
  const field = stage.querySelector("input, textarea");
  if (editing && field) {
    for (const [index, entry] of [...stage.querySelectorAll("input, textarea")].entries()) if (typed) entry.value = typed[index];
    field.focus();
    if (!typed) field.select();
  }
}

function pictureOf(page, element, finding) {
  const source = { ...page, picture: store.picture(page.number) };
  const table = element.blocks[0]?.table;
  const [x0, y0, x1, y1] = element.box;
  const strips = drawStrips(source, element, "This part of the page", { row: finding.rows?.[0], strip: matchMedia("(max-width: 899px)").matches });
  if (!table) return strips;
  const share = (y1 - y0) / table.rows;
  const heads = h("div", { class: "heads", "aria-hidden": "true" }, drawCrop(source, { box: [x0, y0, x1, y0 + share] }, ""));
  // It lies over the table's own first row until that is scrolled away.
  heads.style.marginBottom = `${(-100 * share * page.height) / ((x1 - x0) * page.width)}%`;
  return [heads, strips];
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
          cell.replaceChildren(...[sign("corrected"), own.read && own.read.length < 16 && h("s", null, own.read), own.now].filter(Boolean));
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
    at.before(h("tr", { class: "added label" }, h("td", { colspan: heads.length }, "Missing row")));
    at.before(h("tr", { class: "added editing" }, heads.map((head, index) => h("td", { class: `editing${index > 1 ? " figures" : ""}` }, h("input", { type: "text", "aria-label": `Missing row, ${head.text}` })))));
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
  stage.querySelector("h2").focus({ preventScroll: true });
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
  // Then Enter goes on.
  if (!editing) (store.state(finding) === "open" ? stage : stage.querySelector("footer .main")).focus();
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
  stage.querySelector("footer .main").focus();
}

function undo() {
  message = store.undo() ? "Taken back." : "There is nothing to take back.";
  draw();
  stage.querySelector("h2").focus({ preventScroll: true });
}

function finish() {
  message = "In this design nothing is downloaded.";
  draw();
}

document.addEventListener("keydown", (event) => {
  if (keys.open) return;
  if (event.target.matches("input, textarea")) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") leave();
    return;
  }
  if (event.metaKey || event.ctrlKey || event.altKey || !letterKeys()) return;
  const run = { j: () => go(store.open().length ? nextOpen() : here + 1), k: () => go(here - 1), e: edit, a: accept, u: undo, z: () => { whole = !whole; draw(); }, v: () => { location.href = address("side"); }, "?": () => keys.showModal() }[event.key];
  if (!run) return;
  event.preventDefault();
  run();
});

document.body.append(keys);
draw();
if (query.get("edit")) edit();
document.documentElement.dataset.ready = "yes";
