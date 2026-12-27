// Direction one, "Side by side": the page on the left, what was read on the right,
// and a band across the gap that ties each part to its other half.

import { announce, h, headline, inWords, plural, stillness, svg } from "./dom.js";
import { drawBoxes, drawPins, drawStrips } from "./paper.js";
import { drawElement, plainText } from "./read.js";
import { applyTheme, letterKeys, letterToggle, themeButton, viewLinks } from "./shell.js";
import { icon, KINDS, sign, signOf } from "./signs.js";
import { prepare, runReading } from "./states.js";
import { money } from "./store.js";
import { drawHome } from "./home.js";

const query = new URLSearchParams(location.search);
applyTheme(query.get("theme"));

const scene = await prepare(query);
document.title = scene.store ? `${scene.store.document.name}, page beside text` : "Open a document";
if (scene.home) drawHome(scene.home);
else start(scene);

function start({ store, about }) {
  const root = document.documentElement;
  const TYPES = {
    title: "Title", section_heading: "Heading", paragraph: "Paragraph", list_item: "List item", table: "Table", formula: "Formula",
    figure: "Picture", caption: "Caption", page_header: "Page header", page_footer: "Page footer", page_number: "Page number",
    footnote: "Footnote", code: "Code", other: "Page",
  };
  const pages = store.document.pages;
  const many = pages.length > 12;

  let chosen; // { element, row, column, finding }
  let hovered;
  let message; // what the last action did
  let zoom = 1;
  let editing = false;
  let shownPage; // the page on the screen
  let leader; // the pane the person is scrolling

  // --- The parts of the screen ---

  const strip = h("nav", { class: "strip", "aria-label": "Pages" });
  const pageScroll = h("div", { class: "scroll pages", tabindex: 0, role: "region", "aria-label": "The page as it was sent" });
  const textScroll = h("div", { class: "scroll texts", tabindex: 0, role: "region", "aria-label": "What was read" });
  const dock = h("section", { class: "dock", "aria-label": "The place you are at" });
  const gutter = h("div", { class: "gutter", role: "separator", tabindex: 0, "aria-orientation": "vertical", "aria-label": "Width of the page", "aria-valuemin": 25, "aria-valuemax": 75, "aria-valuenow": 50 }, h("span", { class: "grip" }));
  const bands = svg("svg", { class: "bands", "aria-hidden": "true" });
  const statusButton = h("button", { class: "button status", type: "button", "aria-expanded": "false", on: { click: () => toggleOverview() } });
  const overview = h("aside", { class: "overview", "aria-label": "What was found", hidden: true });
  const zoomLabel = h("span", { class: "number" });
  const zoomBar = h(
    "div",
    { class: "zoom", role: "group", "aria-label": "Size of the page" },
    h("button", { class: "button plain icon", type: "button", "aria-label": "Smaller", on: { click: () => setZoom(zoom / 1.25) } }, icon("minus")),
    h("button", { class: "button plain", type: "button", title: "Fit the page", on: { click: () => setZoom(1) } }, zoomLabel),
    h("button", { class: "button plain icon", type: "button", "aria-label": "Larger", on: { click: () => setZoom(zoom * 1.25) } }, icon("plus")),
  );
  const finder = h("input", { type: "search", placeholder: "Find", "aria-label": "Find in the document", on: { input: () => find(0), keydown: (event) => event.key === "Enter" && find(event.shiftKey ? -1 : 1) } });
  const findCount = h("span", { class: "found quiet number", role: "status" });
  const sides = ["text", "page"].map((side) => h("button", { type: "button", "aria-pressed": String(side === "text"), data: { side }, on: { click: () => setView(side) } }, side === "page" ? "Page" : "Text"));
  const viewAddress = (view) => {
    // From a mark to that mark; else to the first one from this page on.
    const at = chosen?.finding && chosen.finding.kind !== "could_not_be_judged" ? `&at=${chosen.finding.id}` : `&page=${shownPage?.page.number ?? 1}`;
    return `${view}.html?doc=${store.folder}${at}`;
  };
  const viewSwitch = viewLinks("side", viewAddress, sides);
  if (!about.views) viewSwitch.lastChild.remove();
  const downloads = drawDownloads();
  const keys = drawKeys();
  const desk = h("main", { class: "desk" }, strip, h("div", { class: "pane pagepane" }, pageScroll, zoomBar), gutter, h("div", { class: "pane textpane" }, textScroll), dock, bands, overview);
  document.body.append(
    h(
      "div",
      { class: "app", data: { view: "text" } },
      h(
        "header",
        { class: "masthead" },
        h("a", { class: "button plain icon back", title: "Documents", href: "side.html?state=empty", "aria-label": "Documents" }, icon("back")),
        h("div", { class: "name" }, h("h1", null, h("bdi", null, store.document.name)), h("span", { class: "quiet" }, about.line ?? plural(pages.length, "page", "pages"))),
        about.remote && h("p", { class: "remote" }, icon("out"), h("span", null, "Pictures of its parts go to ", h("strong", null, about.remote))),
        about.views && viewLinks("side", viewAddress),
        h("div", { class: "rest" },
        statusButton,
        h("div", { class: "find" }, icon("find"), finder, findCount),
        downloads.button,
        h("button", { class: "button plain icon wide-only", type: "button", "aria-label": "Keys", title: "Keys (?)", on: { click: () => keys.showModal() } }, icon("keys")),
        themeButton()),
      ),
      viewSwitch,
      desk,
    ),
    downloads.menu,
    keys,
  );
  const app = document.querySelector(".app");

  // --- Pages and their text ---

  const frames = new Map();
  for (const page of pages) {
    const paper = h("div", { class: "paper", data: { page: page.number } });
    paper.style.aspectRatio = `${page.width} / ${page.height}`;
    const text = h("section", { class: "page read", "aria-label": `Page ${page.number}`, data: { page: page.number } });
    const thumb = h("button", { class: "thumb", type: "button", data: { state: page.state }, on: { click: () => goToPage(page.number) } }, h("span", { class: "sheet", style: { "aspect-ratio": `${page.width} / ${page.height}` } }), h("span", { class: "signs" }), h("span", { class: "number" }, page.number));
    thumb.setAttribute("aria-label", `Page ${page.number}`);
    pageScroll.append(paper);
    textScroll.append(text);
    strip.append(thumb);
    frames.set(page.number, { page, paper, text, thumb, filled: false });
  }
  if (many) for (const { text } of frames.values()) text.style.minHeight = "900px";

  const near = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        const frame = frames.get(Number(entry.target.dataset.page));
        frame.near ??= new Set();
        if (entry.isIntersecting) frame.near.add(entry.target);
        else frame.near.delete(entry.target);
        if (frame.near.size && !frame.filled) fill(frame);
        else if (!frame.near.size && frame.filled && many) empty(frame);
      }
      draw();
    },
    { rootMargin: "80% 0px" },
  );
  const thumbs = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const frame = frames.get(Number(entry.target.textContent));
      const sheet = entry.target.querySelector(".sheet");
      if (!sheet.firstChild && frame.page.state !== "waiting" && !about.gone) sheet.append(h("img", { src: store.picture(frame.page.number), alt: "", loading: "lazy" }));
    }
  }, { root: strip, rootMargin: "200px" });
  for (const frame of frames.values()) {
    if (many) {
      near.observe(frame.paper);
      near.observe(frame.text);
    } else fill(frame);
    thumbs.observe(frame.thumb);
  }

  function marksOf(element) {
    const open = store.findings.filter((finding) => finding.element === element.id && store.state(finding) === "open");
    const shown = open.filter((finding) => finding.kind !== "could_not_be_judged").map((finding) => ({ kind: finding.kind, finding }));
    if (shown.length) return shown;
    if (touched(element)) return [{ kind: "corrected" }];
    return open.map((finding) => ({ kind: finding.kind, finding }));
  }

  function touched(element) {
    return store.corrections.some((entry) => entry.place?.element === element.id || entry.row_added?.element === element.id);
  }

  function kindOf(element) {
    const kinds = marksOf(element).map((entry) => entry.kind);
    return ["failed", "does_not_add_up", "doubtful", "corrected", "could_not_be_judged"].find((kind) => kinds.includes(kind)) ?? (element.status === "failed" ? "failed" : undefined);
  }

  function fill(frame) {
    frame.filled = true;
    const { page, paper, text } = frame;
    const read = store.pages.get(page.number);
    const elements = read?.elements ?? [];
    if (page.state === "waiting" || about.gone) {
      paper.replaceChildren(h("p", { class: "blank quiet" }, about.gone ? "The file is no longer where it was, so its pages cannot be shown. What was read is kept, on the right." : ""));
    } else {
      paper.replaceChildren(
        h("img", { src: store.picture(page.number), alt: `Page ${page.number} of the document`, draggable: "false" }),
        drawBoxes(page, elements, { kindOf, choose: (element) => choose({ element: element.id }, "page"), hover: (element, on) => hover(on ? { element: element.id } : undefined) }),
        ...drawPins(elements, marksOf, (element, finding) => choose(finding ? at(finding) : { element: element.id }, "page")),
      );
    }
    const open = store.open().filter((finding) => finding.page === page.number).length;
    const told = { waiting: "waiting", reading: "being read", failed: "not read" }[page.state] ?? (open ? `${open} to look at` : "");
    text.replaceChildren(h("p", { class: "folio" }, h("strong", null, h("span", { class: "away" }, "Page "), page.number), h("span", { class: "quiet" }, pages.length > 1 ? `of ${pages.length}` : "", told && `${pages.length > 1 ? ", " : ""}${told}`)));
    if (page.state === "failed") text.append(h("div", { class: "part-failed", data: { kind: "failed" } }, sign("failed"), h("span", null, about.pageError)));
    else if (page.state === "done" && elements.length === 0) text.append(h("p", { class: "nothing" }, icon("minus"), "This page is blank. No text, table or picture was found on it."));
    if (elements.some((element) => element.whole_page)) text.append(h("p", { class: "whole quiet" }, "This page was read in one go, so nothing says where on the page each part stands. Choosing a part shows the whole page."));
    for (const element of elements) text.append(drawPart(element));
    frame.thumb.dataset.state = page.state;
    frame.thumb.querySelector(".signs").replaceChildren(...[...new Set([page.state === "failed" ? "failed" : undefined, ...elements.map(kindOf)].filter((kind) => kind && kind !== "could_not_be_judged"))].slice(0, 3).map(sign));
    const count = elements.flatMap(marksOf).filter((entry) => entry.finding).length;
    frame.thumb.setAttribute("aria-label", `Page ${page.number}${told ? `, ${told}` : ""}${count && !told ? `, ${count} marks` : ""}`);
    mark();
  }

  function empty(frame) {
    frame.filled = false;
    frame.text.style.minHeight = `${frame.text.offsetHeight}px`;
    frame.text.replaceChildren();
    frame.paper.replaceChildren();
  }

  /** One element on the reading side, with its marks and what was put right. */
  function drawPart(element) {
    const corrected = store.at({ element: element.id, block: 1 });
    const kind = kindOf(element);
    const node = h("div", {
      class: `part ${element.type}`,
      tabindex: -1,
      role: "group",
      "aria-label": `${TYPES[element.type]}${kind ? `, ${kind === "corrected" ? "corrected" : KINDS[kind].word.toLowerCase()}` : ""}`,
      data: { element: element.id, kind: element.type === "table" && kind !== "failed" ? undefined : kind, status: element.status },
      on: {
        click: (event) => pick(event, element),
        dblclick: () => correct(),
        pointerenter: () => hover({ element: element.id }),
        pointerleave: () => hover(undefined),
      },
    });
    if (corrected && !element.whole_page) {
      node.append(h("p", { dir: "auto" }, h("span", { class: "now" }, corrected.now)), h("p", { class: "was" }, corrected.read ? `Read as: ${corrected.read}` : "Typed by you. It could not be read."));
      node.prepend(sign("corrected"));
      return node;
    }
    const drawn = drawElement(element, (block) => ({
      cell: (cell, value) => markCell(cell, value, element, block),
      row: (row, number) => markRow(row, number, element, block),
      block: (holder, value) => {
        const own = element.whole_page && value.kind !== "table" && store.at({ element: element.id, block });
        if (own) holder.replaceChildren(sign("corrected"), h("p", { class: "now" }, own.now), h("p", { class: "was" }, `Read as: ${own.read}`));
      },
    }));
    if (element.status === "failed" && !store.findings.some((finding) => finding.element === element.id && store.state(finding) === "open")) drawn.lastChild.textContent = "Not read. You looked at it and left it so.";
    node.append(drawn);
    return node;
  }

  function markCell(cell, value, element, block) {
    const place = { element: element.id, block, row: value.row, column: value.column };
    const corrected = store.at(place);
    const finding = store.findings.find((entry) => entry.element === element.id && entry.rows?.includes(value.row) && entry.columns?.includes(value.column) && store.state(entry) === "open");
    if (corrected) {
      cell.dataset.kind = "corrected";
      cell.classList.remove("absent");
      cell.replaceChildren(sign("corrected"), corrected.read && corrected.read.length < 16 && h("s", { "aria-hidden": "true" }, corrected.read), h("bdi", null, corrected.now), h("span", { class: "away" }, `, corrected, read as ${corrected.read || "nothing"}`));
      cell.title = `Read as ${corrected.read || "nothing"}`;
    } else if (finding) {
      cell.dataset.kind = finding.kind;
      cell.prepend(sign(finding.kind), h("span", { class: "away" }, `${KINDS[finding.kind].word}: `));
    }
  }

  function markRow(row, number, element, block) {
    const finding = store.findings.find((entry) => entry.element === element.id && (entry.block ?? 1) === block && entry.rows?.includes(number) && store.state(entry) === "open");
    if (!finding) return;
    row.dataset.kind = finding.kind;
    if (!finding.columns) {
      if (finding.check === "statement" && finding.kind === "does_not_add_up") row.classList.add("gap");
      row.firstChild.prepend(sign(finding.kind), h("span", { class: "away" }, `${KINDS[finding.kind].word}: `));
    }
  }

  /** Rows a person added, put in once a table is drawn. */
  function addRows() {
    for (const entry of store.corrections) {
      if (!entry.row_added) continue;
      const before = partNode(entry.row_added.element)?.querySelector(`tr[data-row="${entry.row_added.before}"]`);
      if (!before || before.previousElementSibling?.classList.contains("added")) continue;
      const row = h("tr", { class: "added", data: { kind: "corrected" } }, entry.now.map((text, index) => h("td", { class: before.children[index]?.classList.contains("figures") ? "figures" : undefined }, index === 0 && sign("corrected"), h("span", { class: "now" }, text))));
      before.before(row);
    }
  }

  function partNode(id) {
    return textScroll.querySelector(`.part[data-element="${CSS.escape(id)}"]`);
  }

  function paperOf(id) {
    return frames.get(store.pageOf(id))?.paper;
  }

  // --- Choosing: the other side answers at once ---

  function at(finding) {
    const row = finding.rows?.[0];
    return { element: finding.element, block: finding.block, row, column: finding.columns?.[0] ?? emptyColumn(finding, row), finding };
  }

  /** In a row that is short of a cell, the place where one is missing. */
  function emptyColumn(finding, row) {
    const table = finding.kind === "doubtful" && row ? store.element(finding.element).blocks[0]?.table : undefined;
    if (!table) return undefined;
    const taken = new Set(table.cells.filter((cell) => cell.row === row).flatMap((cell) => Array.from({ length: cell.column_span ?? 1 }, (_, step) => cell.column + step)));
    return Array.from({ length: table.columns }, (_, index) => index + 1).find((column) => !taken.has(column));
  }

  function pick(event, element) {
    if (editing || event.target.closest("input, textarea")) return;
    const cell = event.target.closest("td, th");
    const block = Number(event.target.closest("[data-block]")?.dataset.block ?? 1);
    const next = { element: element.id, block: element.whole_page ? block : undefined };
    if (cell?.dataset.row) Object.assign(next, { block, row: Number(cell.dataset.row), column: Number(cell.dataset.column) });
    next.finding = findingAt(next);
    choose(next, "text");
  }

  function findingAt(place) {
    // Open ones first. One that was dealt with is still told of: a part that was left
    // unread, or a sum kept as read, is not a place with no problem.
    const all = store.findings.filter((finding) => finding.element === place.element).sort((a, b) => (store.state(b) === "open") - (store.state(a) === "open"));
    if (place.row) return all.find((finding) => finding.rows?.includes(place.row));
    return all.find((finding) => !finding.rows);
  }

  function choose(next, from) {
    let said;
    if (editing) {
      // To look at the page while typing is part of typing.
      if (from === "page" && next?.element === chosen?.element) return;
      // Going elsewhere keeps what was typed, as a table's cell does everywhere.
      save();
      if (editing) cancel();
      said = message;
    }
    if (from) message = said;
    chosen = next;
    if (next?.element) {
      const frame = frames.get(store.pageOf(next.element));
      if (!frame.filled) fill(frame);
      // From the page a table is chosen as a whole; its first mark is what matters.
      if (from === "page" && !next.finding) next.finding = store.open().find((finding) => finding.element === next.element);
      if (from === "page" && next.finding && !next.row) Object.assign(next, at(next.finding));
      mark();
      reveal(from);
    } else mark();
    drawDock();
    draw();
  }

  function hover(next) {
    hovered = next;
    for (const node of document.querySelectorAll(".hover")) node.classList.remove("hover");
    if (next) {
      paperOf(next.element)?.querySelector(`g[data-element="${CSS.escape(next.element)}"]`)?.classList.add("hover");
      partNode(next.element)?.classList.add("hover");
    }
    draw();
  }

  /** Shows what is chosen, on both sides. */
  function mark() {
    addRows();
    for (const node of document.querySelectorAll(".chosen, .current")) node.classList.remove("chosen", "current");
    // A table can have marks of several kinds. While one is looked at, its box is of that kind.
    for (const group of document.querySelectorAll("g[data-element]")) {
      const now = group.dataset.element === chosen?.element && chosen.finding && store.state(chosen.finding) === "open";
      const kind = now ? chosen.finding.kind : kindOf(store.element(group.dataset.element));
      if (kind) group.dataset.kind = kind;
    }
    if (!chosen?.element) return;
    paperOf(chosen.element)?.querySelector(`g[data-element="${CSS.escape(chosen.element)}"]`)?.classList.add("chosen");
    const part = partNode(chosen.element);
    if (!part) return;
    if (chosen.row) {
      const cell = cellNode(chosen);
      cell?.classList.add("current");
    } else (chosen.block ? part.querySelector(`[data-block="${chosen.block}"]`) ?? part : part).classList.add("chosen");
  }

  function cellNode({ element, block = 1, row, column }) {
    const part = partNode(element);
    const holder = part?.querySelector(`[data-block="${block}"]`) ?? part;
    return holder?.querySelector(column ? `[data-row="${row}"][data-column="${column}"]` : `tr[data-row="${row}"] > *`);
  }

  function targetNode(place) {
    if (place.row) return cellNode(place);
    const part = partNode(place.element);
    return (place.block && part?.querySelector(`[data-block="${place.block}"]`)) || part;
  }

  function reveal(from) {
    leader = undefined;
    const node = targetNode(chosen);
    if (from !== "text") bring(textScroll, node, 0.36);
    else bring(textScroll, node, undefined);
    const paper = paperOf(chosen.element);
    const element = store.element(chosen.element);
    if (paper && from !== "page") bringBox(paper, element);
    if (from !== "page" && from !== "quiet") node?.focus({ preventScroll: true });
  }

  /** Scrolls `node` to `share` of the pane's height, or just into view. */
  function bring(pane, node, share) {
    if (!node) return;
    const wide = node.closest("td, th") && node.closest(".frame");
    if (wide) {
      const [cell, frame] = [node.getBoundingClientRect(), wide.getBoundingClientRect()];
      if (cell.right > frame.right || cell.left < frame.left) wide.scrollLeft += cell.left - frame.left - (frame.width - cell.width) / 2;
    }
    const place = node.getBoundingClientRect();
    const view = pane.getBoundingClientRect();
    const inside = place.top >= view.top + 24 && place.bottom <= view.bottom - 24;
    if (inside) return;
    const height = Math.min(place.height, view.height * 0.6);
    scrollBy(pane, place.top - view.top - (view.height - height) * (share ?? 0.4));
  }

  function bringBox(paper, element) {
    const view = pageScroll.getBoundingClientRect();
    const sheet = paper.getBoundingClientRect();
    const [x0, y0, x1, y1] = element.whole_page ? [0, 0, 1, 0.5] : element.box;
    const table = element.blocks[0]?.table;
    // Nothing says where a table's row stands on the page. When the page is larger
    // than the pane, the row's share of the table is a fair place to scroll to; it
    // is never drawn as if it were known.
    const near = zoom > 1.05 && table && chosen.row ? y0 + ((chosen.row - 0.5) / table.rows) * (y1 - y0) : undefined;
    const top = sheet.top + (near ?? y0) * sheet.height;
    const bottom = sheet.top + (near ?? y1) * sheet.height;
    const inside = top >= view.top + 20 && bottom <= view.bottom - 20;
    if (!inside) scrollBy(pageScroll, near ? top - view.top - view.height * 0.45 : top - view.top - Math.max(28, (view.height - (bottom - top)) * 0.4));
    if (zoom > 1.05) {
      const across = table && chosen.column ? x0 + ((chosen.column - 0.5) / table.columns) * (x1 - x0) : (x0 + x1) / 2;
      pageScroll.scrollLeft += sheet.left + across * sheet.width - (view.left + view.width / 2);
    }
  }

  function scrollBy(pane, distance) {
    const near = Math.abs(distance) < pane.clientHeight * 1.5;
    pane.scrollBy({ top: distance, behavior: near && !stillness.matches ? "smooth" : "instant" });
  }

  function goToPage(number) {
    const frame = frames.get(number);
    // The pages around it first, so that nothing above it grows once it is in place.
    for (const near of [number - 1, number, number + 1]) if (frames.has(near) && !frames.get(near).filled) fill(frames.get(near));
    leader = undefined;
    pageScroll.scrollTop = frame.paper.offsetTop - 20;
    textScroll.scrollTop = frame.text.offsetTop - 8;
    draw();
  }

  // --- The two sides move together ---

  for (const pane of [pageScroll, textScroll]) {
    for (const type of ["wheel", "touchstart", "pointerdown", "keydown"]) pane.addEventListener(type, () => { leader = pane; }, { passive: true });
    pane.addEventListener("scroll", () => {
      if (leader === pane && zoom < 1.05) follow(pane);
      draw();
    }, { passive: true });
  }

  function follow(pane) {
    const [mine, its, other] = pane === pageScroll ? ["paper", "text", textScroll] : ["text", "paper", pageScroll];
    const line = pane.scrollTop + pane.clientHeight * 0.3;
    for (const frame of frames.values()) {
      const node = frame[mine];
      if (line > node.offsetTop + node.offsetHeight + 24) continue;
      const share = Math.min(1, Math.max(0, (line - node.offsetTop) / node.offsetHeight));
      other.scrollTop = frame[its].offsetTop + share * frame[its].offsetHeight - other.clientHeight * 0.3;
      return;
    }
  }

  function setZoom(next) {
    const middle = (pageScroll.scrollTop + pageScroll.clientHeight / 2) / pageScroll.scrollHeight;
    zoom = Math.min(4, Math.max(0.5, Math.abs(next - 1) < 0.06 ? 1 : next));
    pageScroll.style.setProperty("--zoom", zoom);
    zoomLabel.textContent = zoom === 1 ? "Fit" : `${Math.round(zoom * 100)} %`;
    pageScroll.scrollTop = middle * pageScroll.scrollHeight - pageScroll.clientHeight / 2;
    pageScroll.scrollLeft = (pageScroll.scrollWidth - pageScroll.clientWidth) / 2;
    draw();
  }

  function larger() {
    if (zoom > 1.05) setZoom(1);
    else if (chosen?.element) {
      const [x0, , x1] = store.element(chosen.element).box;
      setZoom(Math.min(3, Math.max(1.8, 0.92 / (x1 - x0))));
    } else setZoom(1.8);
    if (chosen?.element) bringBox(paperOf(chosen.element), store.element(chosen.element));
    if (matchMedia("(max-width: 899px)").matches) setView("page");
    drawDock();
  }

  // --- The bands across the gap ---

  /** Marks, among the small pages, the one that is on the screen. */
  function drawStrip() {
    const line = pageScroll.scrollTop + pageScroll.clientHeight * 0.35;
    const frame = [...frames.values()].findLast((entry) => entry.paper.offsetTop <= line) ?? frames.get(1);
    if (!frame || frame === shownPage) return;
    shownPage?.thumb.removeAttribute("aria-current");
    shownPage = frame;
    frame.thumb.setAttribute("aria-current", "page");
    const { offsetTop, offsetHeight } = frame.thumb;
    if (offsetTop < strip.scrollTop || offsetTop + offsetHeight > strip.scrollTop + strip.clientHeight) strip.scrollTop = offsetTop - strip.clientHeight / 2;
  }

  let asked = false;
  function draw() {
    if (asked) return;
    asked = true;
    requestAnimationFrame(() => {
      asked = false;
      drawBands();
      drawStrip();
    });
  }

  function drawBands() {
    const frame = desk.getBoundingClientRect();
    const left = pageScroll.getBoundingClientRect();
    const right = textScroll.getBoundingClientRect();
    const made = [];
    if (gutter.offsetParent === null || about.gone) return bands.replaceChildren();
    const ties = [];
    for (const finding of store.findings) {
      if (finding.kind === "could_not_be_judged" || store.state(finding) !== "open" || !finding.element) continue;
      if (!chosen?.finding) ties.push({ place: at(finding), kind: finding.kind });
    }
    if (hovered && hovered.element !== chosen?.element) ties.push({ place: hovered, hover: true });
    if (chosen?.element) ties.push({ place: chosen, kind: chosen.finding && store.state(chosen.finding) === "open" ? chosen.finding.kind : chosen.row && store.at(chosen) ? "corrected" : undefined, now: true });
    for (const tie of ties) {
      const page = frames.get(store.pageOf(tie.place.element));
      if (!page?.filled || page.page.state === "waiting") continue;
      const element = store.element(tie.place.element);
      const sheet = page.paper.getBoundingClientRect();
      const node = targetNode(tie.place);
      const target = (tie.place.row ? node?.closest("tr") : node)?.getBoundingClientRect();
      if (!target) continue;
      const [, y0, x1, y1] = element.box;
      const from = [sheet.top + y0 * sheet.height, sheet.top + y1 * sheet.height];
      const to = [target.top, target.bottom];
      const seenLeft = from[1] > left.top && from[0] < left.bottom;
      const seenRight = to[1] > right.top && to[0] < right.bottom;
      if (tie.now ? !seenLeft && !seenRight : !seenLeft || !seenRight) continue;
      const clamp = (value, view) => Math.min(view.bottom, Math.max(view.top, value)) - frame.top;
      const [a0, a1] = from.map((value) => clamp(value, left));
      const [b0, b1] = to.map((value) => clamp(value, right));
      const startX = Math.min(left.right, sheet.left + x1 * sheet.width) - frame.left;
      const [gx0, gx1] = [left.right - frame.left, right.left - frame.left];
      // The row of a wide table starts where its frame does, however it is scrolled.
      const endX = Math.max(right.left, (node.closest(".frame") ?? node).getBoundingClientRect().left) - frame.left;
      const bend = (gx1 - gx0) * 0.55;
      const across = (y, z) => `C${gx0 + bend} ${y} ${gx1 - bend} ${z} ${gx1} ${z}`;
      const back = (z, y) => `C${gx1 - bend} ${z} ${gx0 + bend} ${y} ${gx0} ${y}`;
      // Over the page's picture, which is never dark, the page's own colours.
      const over = Math.max(startX, Math.min(gx0, sheet.right - frame.left));
      const open = tie.now || tie.hover ? over : gx0;
      const group = svg("g", { class: tie.now ? "tie now" : tie.hover ? "tie hovering" : "tie", data: { kind: tie.kind } });
      group.append(
        svg("path", { class: "body", d: `M${open} ${a0}H${gx0}${across(a0, b0)}H${endX}V${b1}H${gx1}${back(b1, a1)}H${open}Z` }),
        svg("path", { class: "rim", d: `M${open} ${a0}H${gx0}${across(a0, b0)}H${endX}M${endX} ${b1}H${gx1}${back(b1, a1)}H${open}` }),
      );
      if (over > startX && open < gx0) {
        group.append(svg("path", { class: "over", d: `M${startX} ${a0}H${over}V${a1}H${startX}Z` }), svg("path", { class: "over-rim", d: `M${startX} ${a0}H${over}M${startX} ${a1}H${over}` }));
      }
      made.push(group);
    }
    bands.replaceChildren(...made);
  }

  // --- Where you are, and what you can do there ---

  function drawDock() {
    const steps = store.steps();
    const open = store.open();
    const finding = chosen?.finding && store.findings.find((entry) => entry.id === chosen.finding.id);
    const parts = [];
    if (message) parts.push(h("p", { class: "done" }, message.sign && sign(message.sign), h("span", null, message.text), store.history.length > 0 && message.undo && h("button", { class: "button plain", type: "button", on: { click: undo } }, icon("undo"), "Undo")));
    const step = steps.findIndex((entry) => entry.id === finding?.id);
    const walk = steps.length > 0 && h(
      "div",
      { class: "walk", role: "group", "aria-label": "Marks" },
      h("button", { class: "button icon", type: "button", "aria-label": "Mark before", title: "Mark before (K)", on: { click: () => move(-1) } }, icon("back")),
      h("span", { class: "number quiet" }, step >= 0 ? `${step + 1} of ${steps.length}` : `${steps.length}`),
      h("button", { class: "button icon", type: "button", "aria-label": "Next mark", title: "Next mark (J)", on: { click: () => move(1) } }, icon("next")),
    );
    const zoomButton = store.document.pages.length && !about.gone && h("button", { class: "button plain", type: "button", on: { click: larger } }, icon(zoom > 1.05 ? "smaller" : "larger"), zoom > 1.05 ? "Whole page" : "Show larger", h("kbd", null, "Z"));
    if (editing) {
      const row = editing === "row";
      parts.push(
        h("div", { class: "head" }, sign("corrected"), h("h2", null, row ? "Add the row from the page" : "Type what the page says")),
        h("p", null, finding?.reason ?? "What was read is kept beside what you type."),
        h("div", { class: "acts" }, h("button", { class: "button main", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: () => save?.() } }, "Save", h("kbd", null, "Enter")), h("button", { class: "button", type: "button", on: { pointerdown: (event) => event.preventDefault(), click: () => cancel() } }, "Leave as it was", h("kbd", null, "Esc")), zoomButton),
      );
    } else if (finding && store.state(finding) === "open") {
      const judged = finding.kind !== "could_not_be_judged";
      const row = finding.check === "statement" && finding.kind === "does_not_add_up" && !finding.columns;
      parts.push(
        h("div", { class: "head" }, sign(finding.kind), h("h2", null, KINDS[finding.kind].word), h("span", { class: "quiet" }, placeWords(finding)), judged && walk),
        h("p", { class: "reason" }, still(finding) ?? finding.reason),
        h(
          "div",
          { class: "acts" },
          judged && h("button", { class: "button main", type: "button", on: { click: () => correct() } }, row ? "Add the missing row" : finding.kind === "failed" ? "Type what it says" : "Change it", h("kbd", null, "E")),
          judged && h("button", { class: "button", type: "button", on: { click: accept } }, finding.kind === "failed" ? "Leave it unread" : "Right as read", h("kbd", null, "A")),
          zoomButton,
        ),
      );
    } else if (finding) {
      const looked = store.state(finding) === "looked_at";
      parts.push(
        h("div", { class: "head" }, looked ? icon("check") : sign("corrected"), h("h2", null, looked ? "You looked at this" : "Corrected"), h("span", { class: "quiet" }, placeWords(finding)), walk),
        h("p", { class: "reason" }, `${looked ? finding.reason : store.settled(finding)}${open.length ? "" : " That was the last mark."}`),
        h("div", { class: "acts" }, open.length ? h("button", { class: "button main", type: "button", on: { click: () => move(1) } }, "Next mark", h("kbd", null, "J")) : downloadNow(), !open.length && h("button", { class: "button", type: "button", on: { click: () => toggleOverview(true) } }, "See them all"), zoomButton),
      );
    } else if (chosen?.element) {
      const element = store.element(chosen.element);
      const place = chosen.row && element.type === "table" ? `row ${chosen.row}, column ${chosen.column}` : undefined;
      parts.push(
        h("div", { class: "head" }, h("h2", null, TYPES[element.type]), h("span", { class: "quiet" }, [`page ${store.pageOf(element.id)}`, place].filter(Boolean).join(", ")), walk),
        h("p", { class: "quiet" }, element.status === "waiting" ? "Not read yet." : store.at({ element: element.id, block: chosen.block ?? 1, row: chosen.row, column: chosen.column }) ? "You corrected this." : element.whole_page ? "This page was read in one go, so its place on the page is not known." : "No problem found here."),
        h("div", { class: "acts" }, editable() && h("button", { class: "button", type: "button", on: { click: () => correct() } }, "Change it", h("kbd", null, "E")), zoomButton),
      );
    } else if (about.reading) {
      dock.classList.remove("field");
      return dock.replaceChildren(...parts, about.reading);
    } else if (about.dock) {
      parts.push(about.dock());
    } else if (open.length) {
      parts.push(
        h("div", { class: "head" }, headline(`${inWords(open.length)} ${open.length === 1 ? "place needs" : "places need"} a look`), walk),
        h("p", null, tally(open)),
        h("div", { class: "acts" }, h("button", { class: "button main", type: "button", on: { click: () => move(1) } }, steps.length === open.length ? "Start with the first" : "Go on", h("kbd", null, "J")), h("button", { class: "button plain", type: "button", on: { click: () => toggleOverview(true) } }, "See them all")),
      );
    } else if (steps.length) {
      const looked = steps.filter((entry) => store.state(entry) === "looked_at").length;
      parts.push(
        h("div", { class: "head" }, icon("check"), h("h2", null, "Every mark has been dealt with"), walk),
        h("p", null, [steps.length - looked && `${steps.length - looked} corrected`, looked && `${looked} left as read`].filter(Boolean).join(", "), ". What was read first is kept beside your corrections."),
        h("div", { class: "acts" }, downloadNow()),
      );
    } else {
      const { head, text } = store.verdict();
      parts.push(
        h("div", { class: "head" }, headline(head)),
        h("p", null, text),
        h("div", { class: "acts" }, downloadNow()),
      );
    }
    // What the page shows there, large, right by the reason.
    if (finding && store.state(finding) === "open" && !store.element(chosen.element).whole_page && !about.gone) {
      const acts = parts.findLastIndex((part) => part.classList.contains("acts"));
      parts.splice(acts, 0, cropFor(chosen));
    }
    dock.replaceChildren(...parts);
    const tone = finding ? (store.state(finding) === "open" ? finding.kind : store.state(finding) === "cleared" ? "corrected" : "settled") : undefined;
    dock.classList.toggle("field", Boolean(tone));
    if (tone) dock.dataset.kind = tone;
    else delete dock.dataset.kind;
    drawStatus();
    if (!overview.hidden) drawOverview();
  }

  /** The part of the page's picture that a mark is about. */
  function cropFor(place) {
    const page = pages[store.pageOf(place.element) - 1];
    const element = store.element(place.element);
    return h("div", { class: `peek${element.box[2] - element.box[0] > 0.6 ? " broad" : ""}`, role: "group", "aria-label": "On the page" }, drawStrips({ ...page, picture: store.picture(page.number) }, element, "This part of the page", { ...place, strip: true }));
  }

  const downloadNow = () => h("button", { class: "button main", type: "button", on: { click: (event) => downloads.open(event.currentTarget) } }, icon("download"), "Download");

  function lower(text) {
    return text.charAt(0).toLowerCase() + text.slice(1);
  }

  function tally(findings) {
    const count = (kind) => findings.filter((finding) => finding.kind === kind).length;
    const words = [
      count("failed") && `${count("failed")} not read`,
      count("does_not_add_up") && plural(count("does_not_add_up"), "that does not add up", "that do not add up"),
      count("doubtful") && `${count("doubtful")} doubtful`,
    ].filter(Boolean);
    return h("span", null, `${words.join(", ")}.`, h("span", { class: "wide-only" }, " Press J to go from one to the next."));
  }

  function placeWords(finding) {
    return [`page ${finding.page}`, store.rowName(finding)].filter(Boolean).join(", ");
  }

  /** What is still amiss after a correction that did not settle a mark. */
  function still(finding) {
    const touched = store.corrections.some((entry) => (entry.place ?? entry.row_added)?.element === finding.element && (entry.place?.row === finding.rows?.[0] || entry.row_added?.before === finding.rows?.[0]));
    if (!touched) return undefined;
    if (finding.kind === "does_not_add_up") return "It still does not add up with the figure you typed. The document may itself be wrong.";
    return "One cell of this row is still empty.";
  }

  function move(by) {
    const steps = store.steps();
    if (steps.length === 0) return;
    const here = steps.findIndex((entry) => entry.id === chosen?.finding?.id);
    const open = new Set(store.open().map((entry) => entry.id));
    let next = here;
    for (let count = 0; count < steps.length; count += 1) {
      next = here < 0 && count === 0 ? (by > 0 ? 0 : steps.length - 1) : (next + by + steps.length) % steps.length;
      if (open.size === 0 || open.has(steps[next].id)) break;
    }
    message = undefined;
    choose(at(steps[next]), "key");
    announce(`${KINDS[steps[next].kind].word}, ${placeWords(steps[next])}. ${steps[next].reason}`);
  }

  // --- Correcting ---

  let save;
  let cancel;

  function editable() {
    const element = chosen && store.element(chosen.element);
    if (!element || element.status === "waiting" || element.type === "figure") return false;
    const table = element.blocks[(chosen.block ?? 1) - 1]?.table;
    return !table || Boolean(chosen.row);
  }

  function correct() {
    if (editing || !chosen?.element) return;
    const { finding } = chosen;
    if (finding?.check === "statement" && finding.kind === "does_not_add_up" && !finding.columns && store.state(finding) === "open") return addRow(finding);
    if (!editable()) return;
    const element = store.element(chosen.element);
    if (chosen.row) {
      // A row that is short of a cell: the empty one is what to fill.
      const empty = finding && !finding.columns && cellNode(chosen)?.closest("tr").querySelector("td.absent");
      if (empty) chosen.column = Number(empty.dataset.column);
      return editCell(chosen);
    }
    const place = { element: element.id, block: chosen.block ?? 1 };
    const node = targetNode(chosen);
    const field = h("textarea", { "aria-label": "What the page says", placeholder: element.status === "failed" ? "Type what the page says here" : undefined });
    field.value = store.now(place);
    node.replaceChildren(field);
    if (element.status === "failed") node.removeAttribute("data-kind");
    begin(field, "text", () => commit(place, field.value.trim()));
  }

  function editCell({ element, block = 1, row, column }) {
    const place = { element, block, row, column: column ?? 1 };
    const cell = cellNode(place);
    if (!cell) return;
    const field = h("input", { type: "text", "aria-label": `Row ${row}, column ${place.column}` });
    field.value = store.now(place);
    field.style.width = `${Math.max(cell.offsetWidth, 84)}px`;
    cell.classList.add("editing");
    cell.replaceChildren(field);
    chosen = { ...chosen, ...place };
    begin(field, "cell", () => commit(place, field.value.trim()));
  }

  function begin(field, kind, run) {
    editing = kind;
    save = run;
    cancel = () => {
      stopEditing();
      refresh();
      targetNode(chosen)?.focus({ preventScroll: true });
    };
    field.addEventListener("keydown", (event) => {
      event.stopPropagation();
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        run();
      } else if (event.key === "Escape") cancel();
    });
    field.focus();
    field.select?.();
    message = undefined;
    drawDock();
    draw();
  }

  function stopEditing() {
    editing = false;
    save = undefined;
  }

  function commit(place, now) {
    stopEditing();
    const { finding } = chosen;
    const read = store.read(place);
    if (now === store.now(place)) {
      message = { text: "Nothing was changed." };
      refresh();
      return targetNode(chosen)?.focus({ preventScroll: true });
    }
    const before = store.open();
    store.add({ place, read, now });
    // A figure changed elsewhere in the table can settle a mark: say which.
    const settled = finding ?? before.find((entry) => entry.element === place.element && store.state(entry) !== "open");
    const short = (text) => (text.length > 30 ? `${text.slice(0, 28)}…` : text);
    message = { sign: "corrected", text: read ? `${short(read)} is now ${short(now) || "empty"}.` : `Added: ${short(now)}`, undo: true };
    after(settled);
  }

  /** After a change: on to what is still open here, else it waits. */
  function after(finding) {
    refresh();
    announce(message.text);
    if (finding && store.state(finding) === "open") {
      const row = cellNode({ ...chosen, column: undefined })?.closest("tr");
      const cells = row ? [...row.querySelectorAll("[data-column]")] : [];
      const empty = finding.kind === "doubtful" && cells.findLast((cell) => !cell.textContent.trim() || cell.classList.contains("absent"));
      if (empty) return editNext(finding, empty);
      return targetNode(chosen)?.focus({ preventScroll: true });
    }
    // It stays, so that one sees that the figures hold; Enter then goes on.
    if (finding) chosen = { ...at(finding), column: chosen.column ?? finding.columns?.[0] };
    mark();
    drawDock();
    const next = finding && store.open().length ? dock.querySelector(".button.main") : undefined;
    (next ?? targetNode(chosen))?.focus({ preventScroll: true });
  }

  function editNext(finding, cell) {
    const said = message;
    chosen = { ...at(finding), column: Number(cell.dataset.column) };
    mark();
    editCell(chosen);
    message = said;
    drawDock();
  }

  function addRow(finding) {
    const row = cellNode(at(finding)).closest("tr");
    const heads = [...row.closest("table").querySelectorAll("th")];
    const fields = heads.map((head) => h("input", { type: "text", "aria-label": `Missing row, ${head.textContent}` }));
    row.before(h("tr", { class: "added label" }, h("td", { colspan: heads.length }, "Missing row")));
    row.before(h("tr", { class: "added editing" }, fields.map((field, index) => h("td", { class: `editing${heads[index].classList.contains("figures") ? " figures" : ""}` }, field))));
    const run = () => {
      const now = fields.map((field) => field.value.trim());
      if (!now.some(Boolean)) return cancel();
      stopEditing();
      store.add({ row_added: { element: finding.element, block: finding.block, before: finding.rows[0] }, now });
      message = { sign: "corrected", text: "The row was added.", undo: true };
      return after(finding);
    };
    for (const field of fields.slice(1)) field.addEventListener("keydown", (event) => {
      event.stopPropagation();
      if (event.key === "Enter") {
        event.preventDefault();
        run();
      }
      else if (event.key === "Escape") cancel();
    });
    begin(fields[0], "row", run);
  }

  function accept() {
    const { finding } = chosen ?? {};
    if (!finding || store.state(finding) !== "open") return;
    store.add({ finding: finding.id, looked_at: true });
    message = { text: finding.kind === "failed" ? "Left as not read." : "Kept as it was read.", undo: true };
    after(finding);
  }

  function undo() {
    const entries = store.undo();
    message = { text: entries ? "Taken back." : "There is nothing to take back." };
    refresh();
    const place = entries?.[0].place ?? entries?.[0].row_added;
    const finding = entries && store.findings.find((entry) => entry.id === entries[0].finding || (entry.element === place?.element && (!entry.rows || entry.rows.includes(place.row ?? place.before))));
    const said = message;
    if (finding) choose(at(finding), "key");
    message = said;
    drawDock();
  }

  function redo() {
    message = { text: store.redo() ? "Done again." : "There is nothing to do again." };
    refresh();
  }

  function refresh() {
    for (const frame of frames.values()) if (frame.filled) fill(frame);
    drawDock();
    draw();
  }

  // --- What was found, all of it ---

  function drawStatus() {
    const open = store.open();
    const [first, words] = about.status ?? (open.length ? [signOf(open), `${plural(open.length, "place needs", "places need")} a look`] : store.steps().length ? [icon("check"), "Every mark dealt with"] : [icon("list"), store.verdict().head]);
    statusButton.setAttribute("aria-label", words);
    statusButton.replaceChildren(...[first, h("span", { class: "long" }, words), h("span", { class: "short number", "aria-hidden": "true" }, about.status ? "" : open.length || ""), icon("down")].filter(Boolean));
  }

  function toggleOverview(show = overview.hidden) {
    overview.hidden = !show;
    statusButton.setAttribute("aria-expanded", String(show));
    if (show) {
      drawOverview();
      overview.querySelector("button")?.focus();
    } else statusButton.focus();
  }

  let only;
  function drawOverview() {
    const steps = store.steps();
    const unjudged = store.findings.filter((finding) => finding.kind === "could_not_be_judged");
    const kinds = ["failed", "does_not_add_up", "doubtful"].filter((kind) => steps.some((entry) => entry.kind === kind));
    const shown = steps.filter((entry) => !only || entry.kind === only);
    const looked = [...new Set(shown.map((entry) => entry.page))];
    const item = (finding) => {
      const state = store.state(finding);
      const text = finding.reason;
      return h("li", null, h("button", { class: "found-item", type: "button", "aria-current": chosen?.finding?.id === finding.id ? "true" : undefined, data: { state }, on: { click: () => choose(at(finding), "key") } }, state === "open" ? sign(finding.kind) : state === "cleared" ? sign("corrected") : icon("check"), h("span", null, h("strong", null, state === "open" ? KINDS[finding.kind].word : state === "cleared" ? "Corrected" : finding.kind === "failed" ? "Left unread" : "Left as read"), finding.rows && h("span", { class: "quiet" }, ` ${store.rowName(finding)}`), h("br"), h("span", { class: "why" }, text))));
    };
      // They run over all the pages, so a part of them says nothing.
    const partly = pages.filter((page) => page.state !== "done").map((page) => page.number);
    const sums = partly.length === 0 && !about.nothing && store.balances();
    overview.replaceChildren(
      h("div", { class: "overhead" }, headline(store.open().length ? `${inWords(new Set(store.open().map((entry) => entry.page)).size)} of ${pages.length} pages to look at` : "Nothing left to look at"), h("button", { class: "button plain icon", type: "button", "aria-label": "Close", on: { click: () => toggleOverview(false) } }, icon("close"))),
      ...(kinds.length > 1 ? [h("div", { class: "kinds", role: "group", "aria-label": "Show only" }, kinds.map((kind) => h("button", { class: "button", type: "button", "aria-pressed": String(only === kind), on: { click: () => { only = only === kind ? undefined : kind; drawOverview(); } } }, sign(kind), `${KINDS[kind].word} `, h("span", { class: "number quiet" }, steps.filter((entry) => entry.kind === kind).length))))] : []),
      ...looked.map((number) => h("section", null, h("h3", null, `Page ${number}`), h("ul", null, shown.filter((entry) => entry.page === number).map(item)))),
      ...(unjudged.length ? [h("section", null, h("h3", null, "Could not be judged"), h("p", { class: "quiet" }, "Nothing is claimed about these. They are not among the marks you step through."), h("ul", null, unjudged.map(item)))] : []),
      ...(sums ? [drawSums(sums)] : []),
      ...(partly.length && store.document.checks.some((check) => check.id === "statement") ? [h("section", null, h("h3", null, "The sums of this statement"), h("p", null, `They run over all the pages, and ${partly.length === 1 ? "page" : "pages"} ${partly.join(" and ")} ${partly.length === 1 ? "was" : "were"} not read, so they were not worked out.`))] : []),
      h("section", { class: "checks" }, h("h3", null, "What was checked"), h("ul", null, store.document.checks.map((check) => h("li", null, check.state === "done" ? icon("check") : icon("minus"), h("span", null, check.name, check.why && h("span", { class: "quiet" }, h("br"), `Not checked. ${check.why}`)))))),
      h("p", { class: "quiet small" }, "These checks look at sums and at the shape of tables. A mistake they cannot see is still possible, and a sum that fails can be the document’s own."),
    );
  }

  function drawSums(sums) {
    const row = (name, value, extra) => h("tr", { class: extra }, h("th", { scope: "row" }, name), h("td", { class: "number" }, value));
    const holds = sums.difference === 0 && sums.uncounted === 0;
    return h(
      "section",
      { class: "sums" },
      h("h3", null, "The sums of this statement"),
      h(
        "table",
        null,
        h(
          "tbody",
          null,
          row("Opening balance", money(sums.opening)),
          row("Paid in", `+ ${money(sums.paid)}`),
          row("Paid out", `− ${money(sums.out)}`),
          row("That makes", money(sums.worked), "line"),
          row("The statement says", money(sums.closing)),
          !holds && row("Difference", money(sums.difference).replace("-", "− "), "off"),
        ),
      ),
      h("p", { class: holds ? "" : "quiet" }, holds ? "The figures as they now stand lead to the closing balance." : sums.uncounted ? `${plural(sums.uncounted, "amount", "amounts")} could not be counted, as the cell does not hold one number.` : "It goes when the marks above are dealt with."),
    );
  }

  // --- Downloads, keys, finding, the divider ---

  function drawDownloads() {
    const menu = h("div", { class: "menu", popover: "auto", id: "downloads", "aria-label": "Download" });
    const button = h("button", { class: "button download", type: "button", "aria-label": "Download", "aria-haspopup": "dialog", disabled: Boolean(about.reading || about.nothing), on: { click: (event) => open(event.currentTarget) } }, icon("download"), h("span", null, "Download"));
    let which = "corrected";
    function drawMenu() {
      const count = store.corrections.filter((entry) => entry.place || entry.row_added).length;
      const left = store.open().length;
      const kind = (name, what) => h("li", null, h("button", { class: "file", type: "button", on: { click: () => { menu.hidePopover(); message = { text: `${name}: in this design nothing is downloaded.` }; drawDock(); } } }, icon("download"), h("span", null, h("strong", null, name), h("br"), h("span", { class: "quiet" }, what))));
      const option = (value, text) => h("label", null, h("input", { type: "radio", name: "which", value, checked: which === value, on: { change: () => { which = value; drawMenu(); } } }), text);
      menu.replaceChildren(
        ...(left ? [h("p", { class: "caution" }, sign("doubtful"), `${plural(left, "place still needs", "places still need")} a look. The Excel file lists them.`)] : []),
        ...(count ? [h("fieldset", null, h("legend", { class: "away" }, "Which figures"), option("corrected", `With your ${plural(count, "correction", "corrections")}`), option("read", "As it was read"))] : []),
        h("ul", null, kind("Excel", count && which === "corrected" ? "Its tables with your corrections, and a sheet that lists every one" : "Its tables, and a sheet that lists every mark"), kind("Markdown", count && which === "corrected" ? "The whole text, with your corrections" : "The whole text, as it was read"), kind("JSON", "As it was read, with corrections in a file of their own")),
      );
    }
    function open(anchor) {
      drawMenu();
      menu.showPopover();
      const place = anchor.getBoundingClientRect();
      const { offsetWidth, offsetHeight } = menu;
      menu.style.left = `${Math.max(8, Math.min(innerWidth - offsetWidth - 8, place.right - offsetWidth))}px`;
      menu.style.top = `${place.bottom + offsetHeight + 12 < innerHeight ? place.bottom + 6 : place.top - offsetHeight - 6}px`;
      menu.querySelector("button, input")?.focus();
    }
    return { button, menu, open };
  }

  function drawKeys() {
    const line = (what, ...names) => h("li", null, h("span", null, what), h("span", null, names.map((name) => h("kbd", null, name))));
    const dialog = h(
      "dialog",
      { class: "keys", "aria-label": "Keys" },
      h("div", { class: "overhead" }, h("h2", null, "Keys"), h("button", { class: "button plain icon", type: "button", "aria-label": "Close", on: { click: () => dialog.close() } }, icon("close"))),
      h("ul", null, line("Next mark, mark before", "J", "K"), line("Next part, part before", "↓", "↑"), line("Cell to cell in a table", "←", "→"), line("Next page, page before", "]", "["), line("Change what is chosen", "E", "Enter"), line("Right as read", "A"), line("Show it larger on the page", "Z"), line("Undo, redo", "U", "⇧U"), line("Everything that was found", "O"), line("Find", "/"), line("Side by side, one at a time", "V"), line("This list", "?")),
      letterToggle(),
    );
    dialog.addEventListener("click", (event) => event.target === dialog && dialog.close());
    return dialog;
  }

  let hits = [];
  let hit = -1;
  function find(by) {
    const words = finder.value.trim().toLowerCase();
    if (by === 0 || !hits.length) {
      hits = [];
      hit = -1;
      if (words) for (const page of store.pages.values()) for (const element of page.elements) for (const [index, block] of element.blocks.entries()) {
        if (block.table) for (const cell of block.table.cells) { if (cell.text.toLowerCase().includes(words)) hits.push({ element: element.id, block: index + 1, row: cell.row, column: cell.column }); }
        else if (plainText(block).toLowerCase().includes(words)) hits.push({ element: element.id, block: index + 1 });
      }
    }
    findCount.textContent = words ? (hits.length ? `${Math.max(hit, 0) + 1} of ${hits.length}` : "Not found") : "";
    if (by && hits.length) {
      hit = (hit + by + hits.length) % hits.length;
      findCount.textContent = `${hit + 1} of ${hits.length}`;
      choose({ ...hits[hit], finding: findingAt(hits[hit]) }, "quiet");
    }
    if (globalThis.Highlight) {
      CSS.highlights.clear();
      if (words) {
        const ranges = [];
        const walker = document.createTreeWalker(textScroll, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const text = walker.currentNode.data.toLowerCase();
          for (let start = text.indexOf(words); start >= 0; start = text.indexOf(words, start + words.length)) {
            const range = new Range();
            range.setStart(walker.currentNode, start);
            range.setEnd(walker.currentNode, start + words.length);
            ranges.push(range);
          }
        }
        CSS.highlights.set("found", new Highlight(...ranges));
      }
    }
  }

  let share = 50;
  function setShare(next) {
    share = Math.min(75, Math.max(25, next));
    desk.style.setProperty("--share", share);
    gutter.setAttribute("aria-valuenow", String(Math.round(share)));
    draw();
  }
  gutter.addEventListener("pointerdown", (event) => {
    gutter.setPointerCapture(event.pointerId);
    const area = desk.getBoundingClientRect();
    const inset = strip.offsetWidth;
    const drag = (moved) => setShare(((moved.clientX - area.left - inset) / (area.width - inset)) * 100);
    gutter.addEventListener("pointermove", drag);
    gutter.addEventListener("pointerup", () => gutter.removeEventListener("pointermove", drag), { once: true });
  });
  gutter.addEventListener("dblclick", () => setShare(50));
  gutter.addEventListener("keydown", (event) => {
    const by = { ArrowLeft: -4, ArrowRight: 4 }[event.key];
    if (by) {
      event.preventDefault();
      event.stopPropagation();
      setShare(share + by);
    }
  });

  function setView(side) {
    app.dataset.view = side;
    for (const button of sides) button.setAttribute("aria-pressed", String(button.dataset.side === side));
    if (chosen?.element) reveal("quiet");
    draw();
  }

  // --- Keys ---

  function partBy(by) {
    const all = [...store.pages.values()].flatMap((page) => page.elements.flatMap((element) => (element.whole_page ? element.blocks.map((_, index) => ({ element: element.id, block: index + 1 })) : [{ element: element.id }])));
    const here = all.findIndex((entry) => entry.element === chosen?.element && (!entry.block || entry.block === chosen.block));
    const next = all[Math.min(all.length - 1, Math.max(0, here + by))];
    if (next) choose({ ...next, finding: findingAt(next) }, "key");
  }

  function cellBy(rows, columns) {
    const cell = cellNode({ ...chosen, column: chosen.column ?? 1 });
    const row = cell?.closest("tr");
    if (!row) return false;
    let next;
    if (columns) next = columns > 0 ? cell.nextElementSibling : cell.previousElementSibling;
    else {
      const all = [...row.closest("table").querySelectorAll("tr[data-row]")];
      const to = all[all.indexOf(row) + rows];
      next = to && ([...to.children].findLast((entry) => Number(entry.dataset.column) <= (chosen.column ?? 1)) ?? to.firstChild);
    }
    if (!next?.dataset.row) return false;
    const place = { element: chosen.element, block: chosen.block ?? 1, row: Number(next.dataset.row), column: Number(next.dataset.column) };
    choose({ ...place, finding: findingAt(place) }, "key");
    return true;
  }

  document.addEventListener("keydown", (event) => {
    if (keys.open || event.target.closest?.("textarea, .editing")) return;
    if (event.key.toLowerCase() === "z" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      return event.shiftKey ? redo() : undo();
    }
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "Escape") {
      if (event.target === finder) finder.blur();
      else if (!overview.hidden) toggleOverview(false);
      else choose(undefined);
      return;
    }
    if (event.target === finder) return;
    const button = event.target.closest?.("button, a, [popover]");
    const inTable = chosen?.row;
    const run = {
      ArrowDown: () => (inTable && cellBy(1, 0)) || partBy(1),
      ArrowUp: () => (inTable && cellBy(-1, 0)) || partBy(-1),
      ArrowRight: () => (inTable ? cellBy(0, 1) : chosen?.element && store.element(chosen.element).blocks[(chosen.block ?? 1) - 1]?.table && choose({ ...chosen, block: chosen.block ?? 1, row: 1, column: 1 }, "key")),
      ArrowLeft: () => inTable && cellBy(0, -1),
      Enter: correct,
    }[event.key];
    const letter = letterKeys() && {
      j: () => move(1), k: () => move(-1), e: correct, a: accept, z: larger, u: undo, U: redo, o: () => toggleOverview(),
      "]": () => pageBy(1), "[": () => pageBy(-1), "/": () => finder.focus(), v: () => { if (about.views) location.href = viewAddress("one"); }, "?": () => keys.showModal(),
    }[event.key];
    const action = run ?? letter;
    // On a button or a link, Enter and the arrows are its own.
    if (!action || (run && button)) return;
    event.preventDefault();
    action();
  });

  function pageBy(by) {
    let here = 1;
    for (const frame of frames.values()) if (frame.paper.offsetTop <= pageScroll.scrollTop + pageScroll.clientHeight * 0.3) here = frame.page.number;
    goToPage(Math.min(pages.length, Math.max(1, here + by)));
  }

  // --- Begin ---

  new ResizeObserver(draw).observe(desk);
  setZoom(1);
  drawDock();
  if (about.reading) runReading({ store, about, frames, fill, draw, drawDock, drawStatus, setReading: (node) => dock.replaceChildren(node), goToPage });
  if (query.get("side") === "page") setView("page");
  const open = query.get("at");
  if (open === "first") move(1);
  else if (open) {
    const finding = store.findings.find((entry) => entry.id === open);
    if (finding) choose(at(finding), "key");
    else if (Number(open)) goToPage(Number(open));
  }
  if (query.get("panel") === "found") toggleOverview(true);
  if (query.get("panel") === "download") downloads.open(downloads.button);
  if (query.get("panel") === "keys") keys.showModal();
  root.dataset.ready = "yes";
}
