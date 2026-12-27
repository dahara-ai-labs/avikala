// Direction two, "One at a time": each place that needs a look fills the screen, the
// page's own picture above and what was read right below it, at the same width. A list
// of the places stands beside it and empties as they are dealt with.

import { announce, h, plural } from "./dom.js";
import { drawCrop } from "./paper.js";
import { drawBlock } from "./read.js";
import { applyTheme, themeButton } from "./shell.js";
import { icon, KINDS, sign } from "./signs.js";
import { load, Store } from "./store.js";

const query = new URLSearchParams(location.search);
applyTheme(query.get("theme"));
const store = new Store(await load(query.get("doc") ?? "statement"));
const { document: file } = store;
document.title = `${file.name}, one at a time`;

const TITLES = {
  failed: "This part could not be read",
  does_not_add_up: "This does not add up",
  doubtful: "This may be wrong",
};

const steps = store.steps();
let here = Math.max(0, steps.findIndex((entry) => entry.id === query.get("at")));
let whole = false;
let editing;
let message;

const list = h("ol", { class: "queue" });
const count = h("p", { class: "count" });
const meter = h("div", { class: "meter", "aria-hidden": "true" });
const stage = h("main", { class: "stage", tabindex: -1 });
document.body.append(
  h(
    "div",
    { class: "one" },
    h(
      "nav",
      { class: "rail", "aria-label": "Places to look at" },
      h("a", { class: "button plain back", href: "index.html" }, icon("back"), "Documents"),
      h("h1", null, h("bdi", null, file.name)),
      count,
      meter,
      list,
      h("div", { class: "foot" }, h("button", { class: "button", type: "button", on: { click: finish } }, icon("download"), "Download"), themeButton()),
    ),
    stage,
  ),
);

function drawRail() {
  const open = store.open().length;
  count.textContent = open ? `${plural(open, "place", "places")} left to look at` : "Everything has been looked at";
  meter.replaceChildren(...steps.map((entry) => h("span", { data: { state: store.state(entry) } })));
  let page;
  list.replaceChildren(
    ...steps.flatMap((entry, index) => {
      const state = store.state(entry);
      const parts = [];
      if (entry.page !== page) parts.push(h("li", { class: "group" }, `Page ${entry.page}`));
      page = entry.page;
      parts.push(
        h(
          "li",
          null,
          h("button", { type: "button", "aria-current": index === here ? "step" : undefined, data: { state }, on: { click: () => go(index) } }, state === "open" ? sign(entry.kind) : state === "cleared" ? sign("corrected") : icon("check"), h("span", null, h("strong", null, state === "open" ? KINDS[entry.kind].word : state === "cleared" ? "Corrected" : "Left as read"), h("span", { class: "short" }, entry.rows ? `Row ${entry.rows[0]} of the table` : "A paragraph"))),
        ),
      );
      return parts;
    }),
  );
}

function draw() {
  drawRail();
  const finding = steps[here];
  if (!finding) return stage.replaceChildren(h("div", { class: "end" }, h("h2", null, "No problem found"), h("p", null, "Every part was read, and every sum that could be checked holds. A mistake that these checks cannot see is still possible.")));
  const element = store.element(finding.element);
  const page = file.pages[finding.page - 1];
  const state = store.state(finding);
  const table = element.blocks[0]?.table;
  const evidence = h("div", { class: "evidence", tabindex: 0, role: "region", "aria-label": "The page" }, whole ? h("img", { class: "sheet", src: store.picture(page.number), alt: `Page ${page.number}` }) : drawCrop({ ...page, picture: store.picture(page.number) }, element, "This part of the page"));
  const reading = h("div", { class: "reading read" });
  if (table) reading.append(drawRows(element, table, finding));
  else reading.append(editing ? h("textarea", { "aria-label": "What the page says", placeholder: "Type what the page says here" }) : h("p", { class: "voice" }, store.now({ element: element.id, block: 1 }) || "Nothing was read here."));
  stage.replaceChildren(
    h("header", null, h("div", null, h("h2", null, state === "open" ? sign(finding.kind) : sign("corrected"), state === "open" ? TITLES[finding.kind] : state === "cleared" ? "Corrected" : "Left as it was read"), h("p", { class: "why" }, finding.reason)), h("div", { class: "walk" }, h("button", { class: "button icon", type: "button", "aria-label": "Place before", on: { click: () => go(here - 1) } }, icon("back")), h("button", { class: "button icon", type: "button", "aria-label": "Next place", on: { click: () => go(here + 1) } }, icon("next")))),
    h("section", { class: "half page" }, h("div", { class: "label" }, h("h3", null, "On the page"), h("button", { class: "button plain", type: "button", on: { click: () => { whole = !whole; draw(); } } }, icon(whole ? "larger" : "smaller"), whole ? "This part" : "Whole page", h("kbd", null, "Z"))), evidence),
    h("section", { class: "half text" }, h("div", { class: "label" }, h("h3", null, "As it was read"), message && h("p", { class: "said", role: "status" }, message)), reading),
    h(
      "footer",
      null,
      editing
        ? [h("button", { class: "button main", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: save } }, "Save", h("kbd", null, "Enter")), h("button", { class: "button", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: leave } }, "Leave as it was", h("kbd", null, "Esc"))]
        : state === "open"
          ? [h("button", { class: "button main", type: "button", on: { click: edit } }, finding.kind === "failed" ? "Type what it says" : !finding.columns && finding.kind === "does_not_add_up" ? "Add the missing row" : "Correct", h("kbd", null, "E")), h("button", { class: "button", type: "button", on: { click: accept } }, finding.kind === "failed" ? "Leave it unread" : "Right as read", h("kbd", null, "A")), h("button", { class: "button plain", type: "button", on: { click: () => go(here + 1) } }, "Later")]
          : [h("button", { class: "button main", type: "button", on: { click: () => go(nextOpen()) } }, "Next", h("kbd", null, "J")), h("button", { class: "button", type: "button", on: { click: undo } }, icon("undo"), "Undo")],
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
  const from = Math.max(2, row - 2);
  const to = Math.min(table.rows, from + 4);
  const shown = new Set([1, ...Array.from({ length: to - from + 1 }, (_, index) => from + index)]);
  const missing = finding.kind === "does_not_add_up" && !finding.columns;
  const node = drawBlock(
    { kind: "table", table: { ...table, cells: table.cells.map((cell) => ({ ...cell })) } },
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
          cell.replaceChildren(own.read && h("s", { class: "was" }, own.read), sign("corrected"), own.now);
        } else if (marked && store.state(finding) === "open") {
          cell.dataset.kind = finding.kind;
          cell.prepend(sign(finding.kind));
        }
      },
      row(line, number) {
        line.hidden = !shown.has(number);
        if (number === row && store.state(finding) === "open") line.dataset.kind = finding.kind;
        if (number === row && missing && store.state(finding) === "open") line.classList.add("gap");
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
  announce(`${KINDS[steps[here].kind].word}. ${steps[here].reason}`);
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
  if (editing === "row") store.add({ row_added: { element: finding.element, block: 1, before: finding.rows[0] }, now: fields });
  else {
    const place = { element: finding.element, block: 1, ...(editing === "text" ? {} : { row: finding.rows[0], column: editing }) };
    store.add({ place, read: store.read(place), now: fields[0] });
  }
  const { columns } = store.element(finding.element).blocks[0]?.table ?? {};
  const again = finding.kind === "doubtful" && store.state(finding) === "open" && editing !== columns;
  editing = again ? columns : undefined;
  message = store.state(finding) === "cleared" ? "The figures now hold together." : again ? "Now the empty cell of this row." : "It still does not add up with that figure.";
  draw();
}

function leave() {
  editing = undefined;
  draw();
}

function accept() {
  const finding = steps[here];
  if (!finding || store.state(finding) !== "open") return;
  store.add({ finding: finding.id, looked_at: true });
  message = "Kept as it was read.";
  draw();
}

function undo() {
  store.undo();
  message = "Taken back.";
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
  const run = { j: () => go(store.open().length ? nextOpen() : here + 1), k: () => go(here - 1), e: edit, a: accept, u: undo, z: () => { whole = !whole; draw(); } }[event.key];
  if (!run) return;
  event.preventDefault();
  run();
});

draw();
if (query.get("edit")) edit();
document.documentElement.dataset.ready = "yes";
