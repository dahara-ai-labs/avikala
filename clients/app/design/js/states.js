// Every state of the app, and how this design brings it about. Nothing here is real:
// the documents are recordings and the reading is a timer.

import { h, plural } from "./dom.js";
import { icon } from "./signs.js";
import { load, Store } from "./store.js";

export const STATES = [
  ["Opening a document", [
    ["empty", "Nothing opened yet", "side.html?state=empty"],
    ["no-engine", "No engine to read with", "side.html?state=no-engine"],
    ["refused-large", "Refused: too large", "side.html?state=refused-large"],
    ["refused-pages", "Refused: too many pages", "side.html?state=refused-pages"],
    ["refused-password", "Refused: needs a password", "side.html?state=refused-password"],
    ["refused-type", "Refused: not a PDF or a picture", "side.html?state=refused-type"],
  ]],
  ["While it is read", [
    ["waiting", "Waiting for its turn", "side.html?state=waiting"],
    ["opening", "Opening", "side.html?state=opening"],
    ["reading", "Being read, page by page", "side.html?state=reading"],
    ["remote", "Read by an engine on another computer", "side.html?state=remote"],
    ["stopped", "Stopped by the person", "side.html?state=stopped"],
    ["page-failed", "A page that failed", "side.html?state=page-failed"],
  ]],
  ["When it is read", [
    ["marks", "Read, with marks", "side.html?doc=statement"],
    ["mark", "At a sum that does not add up", "side.html?doc=statement&at=first"],
    ["found", "Everything that was found, with the sums", "side.html?doc=statement&panel=found"],
    ["corrected", "A corrected cell, before and after", "side.html?doc=statement&state=corrected&at=p1-f1"],
    ["unjudged", "A figure that could not be judged", "side.html?doc=statement&at=p3-f1"],
    ["done", "Every mark dealt with", "side.html?doc=statement&state=done"],
    ["sound", "Read, with nothing found", "side.html?doc=invoice"],
    ["download", "Downloads", "side.html?doc=statement&state=corrected&panel=download"],
    ["keys", "The keys", "side.html?doc=statement&panel=keys"],
  ]],
  ["Pages that are not plain", [
    ["wide", "Two columns, formulas and a wide table", "side.html?doc=report&at=first"],
    ["whole", "A page read whole, with no places", "side.html?doc=report-whole"],
    ["turned", "A turned and stained scan", "side.html?doc=delivery&at=first"],
    ["blank", "A blank page", "side.html?state=blank&at=2"],
    ["right-to-left", "Text from right to left", "side.html?state=right-to-left"],
    ["long", "500 pages", "side.html?state=long&at=212"],
    ["gone", "The file is no longer there", "side.html?state=gone"],
  ]],
];

const HOME = new Set(["empty", "no-engine", "refused-large", "refused-pages", "refused-password", "refused-type"]);

export async function prepare(query) {
  const state = query.get("state") ?? "marks";
  if (HOME.has(state)) return { home: state };
  const folder = query.get("doc") ?? { blank: "invoice", "right-to-left": "invoice" }[state] ?? "statement";
  const recording = await load(folder);
  const about = {};
  const { document, pages } = recording;
  const inked = document.pages.map((page) => ({ ...page }));

  if (state === "long") makeLong(recording, await load("report"), await load("invoice"));
  if (state === "blank") {
    document.pages = [inked[0], { ...inked[0], number: 2 }];
    pages.set(2, { number: 2, elements: [], findings: [] });
    const first = recording.picture;
    recording.picture = (number) => (number === 2 ? new URL("../img/blank.svg", import.meta.url).href : first(1));
  }
  if (state === "right-to-left") makeRightToLeft(recording);
  if (state === "page-failed") {
    document.pages[1].state = "failed";
    pages.set(2, { number: 2, elements: [], findings: [] });
    about.pageError = "This page could not be read: the engine stopped answering. The other pages are not affected. Read the document again to try it once more.";
    about.dock = () => note("Page 2 could not be read", "The other pages were read, and their marks are shown as usual.", h("button", { class: "button main", type: "button" }, "Read it again"), h("button", { class: "button", type: "button", on: { click: () => globalThis.document.dispatchEvent(new KeyboardEvent("keydown", { key: "j", bubbles: true })) } }, "Go to the first mark"));
  }
  if (state === "stopped") {
    for (const page of document.pages.slice(1)) page.state = "waiting";
    pages.set(2, { number: 2, elements: [], findings: [] }).set(3, { number: 3, elements: [], findings: [] });
    about.line = "3 pages, 1 read";
    about.status = [icon("stop"), "Stopped"];
    about.dock = () => note("You stopped the reading", "Page 1 was read and is kept. Pages 2 and 3 were not, so sums that run across the pages were not checked.", h("a", { class: "button main", href: "side.html?state=reading" }, "Read it again"));
  }
  if (state === "remote") about.remote = "gpu.saltby.example";
  if (state === "gone") about.gone = true;
  if (state === "waiting" || state === "opening") {
    about.nothing = true;
    for (const page of document.pages) page.state = "waiting";
    if (state === "opening") document.pages.length = 1;
    for (const number of pages.keys()) pages.set(number, { number, elements: [], findings: [] });
    about.line = state === "opening" ? "Opening" : plural(3, "page", "pages");
    about.status = state === "opening" ? [undefined, "Opening"] : [undefined, "Waiting"];
    about.dock = () => state === "opening"
      ? note("Opening the document", "Its pages appear here as soon as they are counted.")
      : note("Waiting for its turn", "One document is read at a time. invoice-2026-0318.pdf is being read now, and this one is next.", h("button", { class: "button", type: "button" }, "Do not read it"));
  }
  if (state === "reading") about.reading = note("Reading", "");

  const store = new Store(recording);
  if (!query.get("state")) store.recall();
  // Only a document that was read can be looked at one mark at a time.
  about.views = !query.get("state") || state === "corrected" || state === "done";
  if (state === "corrected" || state === "done") {
    const saved = await recording.saved();
    store.history = saved.corrections.map((entry) => [entry]);
  }
  if (state === "done") {
    const [lost, joined] = store.pages.get(2).findings;
    const row = joined.rows[0];
    store.history.push(
      [{ row_added: { element: lost.element, block: 1, before: lost.rows[0] }, now: ["18 Mar", "Paper bags, Wick Packaging", "96.35", "", "5,528.88"] }],
      [{ place: { element: joined.element, block: 1, row, column: 3 }, read: joined.found, now: "61.20" }],
      [{ place: { element: joined.element, block: 1, row, column: 5 }, read: "", now: "6,953.72" }],
    );
  }
  if (state === "corrected" || state === "done") store.keep();
  return { store, about };
}

export function note(title, text, ...actions) {
  return h("div", { class: "note" }, h("div", { class: "head" }, h("h2", null, title)), h("p", null, text), actions.length > 0 && h("div", { class: "acts" }, actions));
}

/** 500 pages made of three, each with names of its own, and a few of them marked. */
function makeLong(recording, report, invoice) {
  const parts = [
    { page: report.document.pages[0], read: report.pages.get(1), picture: report.picture(1) },
    { page: recording.document.pages[0], read: recording.pages.get(1), picture: recording.picture(1) },
    { page: invoice.document.pages[0], read: invoice.pages.get(1), picture: invoice.picture(1) },
  ];
  const marked = new Set([2, 4, 47, 212, 311, 428]);
  recording.document.name = "accounts-and-papers-2026.pdf";
  recording.document.pages = Array.from({ length: 500 }, (_, index) => ({ ...parts[index % 3].page, number: index + 1 }));
  recording.pages.clear();
  for (const { number } of recording.document.pages) {
    const { read } = parts[(number - 1) % 3];
    const own = (id) => id.replace(/^p\d+/, `p${number}`);
    recording.pages.set(number, {
      number,
      elements: read.elements.map((element) => ({ ...element, id: own(element.id) })),
      findings: marked.has(number) || marked.has(number + 1) ? read.findings.map((finding) => ({ ...finding, id: own(finding.id), element: own(finding.element), page: number })) : [],
    });
  }
  recording.picture = (number) => parts[(number - 1) % 3].picture;
}

/** One page in Arabic. Its picture is drawn by the browser, as the samples' fonts have
 * no Arabic letters. */
function makeRightToLeft(recording) {
  recording.document.name = "رسالة-المخبز.pdf";
  recording.document.pages = [{ number: 1, width: 595, height: 842, unit: "point", state: "done" }];
  recording.picture = () => new URL("../img/right-to-left.svg", import.meta.url).href;
  const text = (...parts) => [{ kind: "text", runs: parts.map((part) => ({ text: part })) }];
  recording.pages.clear();
  recording.pages.set(1, {
    number: 1,
    elements: [
      { id: "p1-1", type: "title", label: "doc_title", box: [0.42, 0.085, 0.92, 0.135], status: "succeeded", blocks: text("مخبز الزقاق الهادئ") },
      { id: "p1-2", type: "paragraph", label: "text", box: [0.2, 0.17, 0.92, 0.275], status: "succeeded", blocks: text("إلى مطحنة بيلو، نطلب أربعة عشر كيسًا من الدقيق الأبيض القوي وستة أكياس من القمح الكامل، على أن تصل يوم الخميس 26 مارس قبل الساعة 7:30 صباحًا.") },
      { id: "p1-3", type: "paragraph", label: "text", box: [0.38, 0.3, 0.92, 0.345], status: "succeeded", blocks: text("رقم الطلب 311، المبلغ 598.02") },
      { id: "p1-4", type: "paragraph", label: "text", box: [0.62, 0.385, 0.92, 0.425], status: "succeeded", blocks: text("مع خالص الشكر") },
    ],
    findings: [],
  });
}

/** Reading, played by a timer: a page's regions appear, then fill as they are read. */
export function runReading({ store, about, frames, fill, draw, drawDock, drawStatus, goToPage }) {
  const whole = new Map([...store.pages].map(([number, page]) => [number, structuredClone(page)]));
  const { pages } = store.document;
  let stopped = false;
  let kept = 0;
  const wait = (time) => new Promise((done) => setTimeout(done, time));
  const show = (page) => {
    const frame = frames.get(page.number);
    fill(frame);
    draw();
  };
  const say = (now) => {
    const states = pages.map((page) => page.state);
    const count = states.filter((state) => state === "done").length;
    about.status = [undefined, `Reading page ${now} of ${pages.length}`];
    about.reading = note(
      `Reading page ${now} of ${pages.length}`,
      count ? `${plural(count, "page is", "pages are")} done and can be looked at. Marks for a page appear when it is read.` : "You can look at each page as soon as it appears.",
      h("button", { class: "button", type: "button", on: { click: stop } }, icon("stop"), "Stop"),
    );
    const bar = h("div", { class: "progress", role: "progressbar", "aria-label": "Pages read", "aria-valuemin": 0, "aria-valuemax": pages.length, "aria-valuenow": count }, states.map((state) => h("span", { data: { state } })));
    about.reading.prepend(bar);
    drawDock();
    drawStatus();
  };
  const stop = () => {
    stopped = true;
    location.href = "side.html?state=stopped";
  };
  for (const page of pages) {
    page.state = "waiting";
    store.pages.set(page.number, { number: page.number, elements: [], findings: [] });
    show(page);
  }
  (async () => {
    say(1);
    await wait(700);
    for (const page of pages) {
      if (stopped) return;
      const target = whole.get(page.number);
      page.state = "reading";
      say(page.number);
      const { elements } = store.pages.get(page.number);
      if (frames.get(page.number - 1) && !globalThis.document.querySelector(".chosen")) goToPage(page.number);
      for (const element of target.elements) {
        elements.push({ ...element, status: "waiting", blocks: [], error: undefined });
        show(page);
        await wait(55);
      }
      await wait(260);
      for (const [index, element] of target.elements.entries()) {
        elements[index] = element;
        kept += 1;
        show(page);
        for (const node of globalThis.document.querySelectorAll(`[data-element="${element.id}"]`)) node.classList.add("fresh");
        await wait(element.type === "table" ? 1100 : 210);
      }
      store.pages.get(page.number).findings = target.findings;
      page.state = "done";
      show(page);
    }
    about.reading = undefined;
    about.status = undefined;
    globalThis.document.querySelector(".download").disabled = false;
    drawDock();
    globalThis.document.documentElement.dataset.read = String(kept);
  })();
}
