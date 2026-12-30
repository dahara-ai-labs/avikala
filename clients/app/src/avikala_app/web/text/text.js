// What was read, as elements of our own (C310): every string is text, set apart by
// its direction. What is very large is cut for its size, and says so (C321).

import { elementChecked } from "../corrections/dealt.js";
import { area, changed } from "../corrections/editor.js";
import { figureView } from "../figure/figure.js";
import { isPicture, kindWord } from "../figure/words.js";
import { formulaView } from "../formula/formula.js";
import { MOST_LATEX } from "../formula/rules.js";
import { kindOf, places, sinceWords, wordOf, worst } from "../marks/model.js";
import { icon, sign } from "../signs.js";
import { tableView } from "../table/table.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { budget, cutText, LIMITS, told } from "./limits.js";
import { marked } from "./marked.js";

/** @typedef {import("../types.js").Element} Element */
/** @typedef {import("../types.js").Block} Block */
/** @typedef {import("../types.js").PageShape} PageShape */
/** @typedef {import("./limits.js").Budget} Budget */
/** @typedef {import("../table/grid.js").Chosen} Cell */

export const TYPES = {
  title: "Title",
  section_heading: "Heading",
  paragraph: "Paragraph",
  list_item: "List item",
  table: "Table",
  formula: "Formula",
  figure: "Picture",
  caption: "Caption",
  page_header: "Page header",
  page_footer: "Page footer",
  page_number: "Page number",
  footnote: "Footnote",
  code: "Code",
  other: "Other text",
};

/** The kind of an element, one of ours whatever the string. @param {Element} element */
export const kindOfType = (element) =>
  Object.hasOwn(TYPES, element.type) ? element.type : "other";

/** Whether the part is print that layout detection found no part for: it was not
 * read, it has no label, and its box is its own, not the page's.
 * @param {Element} element */
export const isPrint = (element) =>
  element.status === "failed" &&
  element.type === "other" &&
  element.label === undefined &&
  !element.whole_page &&
  element.box.join() !== "0,0,1,1";

/** What is said of such print. That one box stands around several places only the
 * message tells; should its words change, what is said stays true.
 * @param {Element} element */
export const printNotRead = (element) =>
  element.error?.includes("in several places")
    ? "Print in several places here was not read."
    : "Print here was not read.";

/** What a part is called: a figure by its kind. @param {Element} element */
export const nameOf = (element) => {
  if (element.type === "figure") return kindWord(element);
  return isPrint(element) ? "Print" : TYPES[kindOfType(element)];
};

/** Whether the part holds a table drawn as a grid. @param {Element} element */
export const hasTable = (element) =>
  element.status === "succeeded" && element.blocks.some((one) => one.kind === "table");

/** A note that something is cut for its size. @param {number} left
 * @param {string} what */
const cutNote = (left, what) =>
  left > 0
    ? html`<p class="cut-note">Cut for its size: ${told(left)} more ${what} in the
        result, which holds all of it.</p>`
    : nothing;

/**
 * The text as far as the page's budget goes, and how many characters are left out.
 *
 * @param {string} text
 * @param {Budget} spent
 */
function taken(text, spent) {
  const cut = cutText(text, Math.min(LIMITS.characters, spent.characters));
  spent.characters -= cut.text.length;
  return cut;
}

/**
 * A formula, drawn if it is not too long and the page has not drawn very many
 * already; else its source.
 *
 * @param {string} latex
 * @param {boolean} display
 * @param {Budget} spent
 */
function formula(latex, display, spent) {
  const { text, left } = taken(latex, spent);
  const long = latex.length > MOST_LATEX;
  if (!long && !left && spent.formulas > 0 && latex.length <= spent.latex) {
    spent.formulas -= 1;
    spent.latex -= latex.length;
    return formulaView(latex, display);
  }
  // One that is too long says so here; the page counts the others, at its end.
  if (!long) spent.undrawn += 1;
  const why = long
    ? html`<span class="why">This formula could not be drawn. It is too long to
        draw.</span>`
    : nothing;
  const cut = cutNote(left, "characters are");
  return display
    ? html`<pre class="formula" dir="ltr">${marked(text)}</pre><p>${why}</p>${cut}`
    : html`<code class="math">${marked(text)}</code> ${why}${cut}`;
}

/** @param {import("../types.js").TextBlock} block @param {Budget} spent */
function runs(block, spent) {
  let left = 0;
  const drawn = block.runs.slice(0, spent.runs);
  spent.runs -= drawn.length;
  const made = drawn.map((run) => {
    if ("math" in run) return formula(run.math, false, spent);
    const cut = taken(run.text, spent);
    left += cut.left;
    return marked(cut.text);
  });
  for (const run of block.runs.slice(drawn.length))
    left += ("math" in run ? run.math : run.text).length;
  return { made: made.length === 1 ? made[0] : made, left };
}

/** @typedef {import("../marks/model.js").Mark} Mark */
/** @typedef {import("../types.js").Finding} Finding */

/**
 * @typedef {object} Drawing What the blocks of one element are drawn with.
 * @property {Element} element
 * @property {number} [picture] Which of its page's pictures it is, from 1.
 * @property {boolean} [reached] Whether Tab reaches its part.
 * @property {import("../figure/take.js").Told} [told] What is being made of its
 *   picture, and said.
 * @property {Budget} spent
 * @property {Mark[]} marks Those of the element.
 * @property {(finding: Finding) => void} open A mark's name is pressed.
 * @property {string | null} current The mark that is at hand, by its ID.
 * @property {(block: number) => import("../table/table.js").Choosing} table
 * @property {import("../corrections/dealt.js").Changes} [changes] What a person
 *   changed in this element (14.8).
 * @property {Typing} [editing] What is being typed in it.
 * @property {number} [chosenBlock] The block that is chosen, of several.
 * @property {(block: number) => void} [chooseBlock] Choose one of several by key.
 *
 * @typedef {import("../table/table.js").TableEditing & { block: number }} Typing
 */

// More names than this at one place are only counted; all are listed.
const MOST_NAMED = 5;

/**
 * The names of the marks that stand at one place, each a sign and a word; the one at
 * hand is always among them.
 *
 * @param {Mark[]} marks
 * @param {Drawing} drawing
 */
function markNames(marks, { open, current }) {
  if (!marks.length) return nothing;
  const shown = marks.slice(0, MOST_NAMED);
  const held = marks.slice(MOST_NAMED).find((one) => one.finding.id === current);
  if (held) shown[MOST_NAMED - 1] = held;
  return html`<div class="mark-names">${shown.map(({ finding }) => {
    const kind = kindOf(finding);
    return html`<p class="mark-name" data-kind=${kind}
      aria-current=${finding.id === current ? "true" : nothing}
      @click=${(/** @type {Event} */ event) => {
        event.stopPropagation();
        open(finding);
      }}>${sign(kind)}<strong>${wordOf(finding)}</strong>${
        sinceWords(finding)
          ? html`<span class="since">${sinceWords(finding)}</span>`
          : nothing
      }</p>`;
  })}${
    marks.length > shown.length
      ? html`<p class="cut-note">${told(marks.length - shown.length)} more here.</p>`
      : nothing
  }</div>`;
}

/**
 * What a table of a block is told of the marks on its cells and rows.
 *
 * @param {Mark[]} marks
 * @param {number} block
 * @returns {import("../table/table.js").Marked}
 */
export function tableMarks(marks, block) {
  /** @type {import("../table/table.js").Marked} */
  const found = { cells: [], rows: [], columns: [] };
  for (const { finding, target } of marks) {
    if (target.block !== block) continue;
    // Of a mark that was answered by a change, the cells that were changed say so
    // themselves, and no other of its cells was.
    if (kindOf(finding) === "corrected") continue;
    const kind = kindOf(finding);
    if (finding.missing_after !== undefined)
      found.columns.push({ after: finding.missing_after, kind });
    if (target.level !== "cell" && target.level !== "row") continue;
    const rows = finding.rows ?? [];
    for (const row of rows.length ? rows : [/** @type {number} */ (target.row)]) {
      if (target.level === "cell") {
        for (const column of finding.columns ?? [])
          found.cells.push({ row, column, kind });
      }
      if (rows.length)
        found.rows.push({
          row,
          kind,
          gap: Boolean(finding.missing_above) && row === Math.min(...rows),
        });
    }
  }
  return found;
}

/** What a person put in place of a block, beside what was read.
 * @param {Block} block @param {import("../types.js").Correction} change
 * @param {Budget} spent */
function rewritten(block, { read, now }, spent) {
  // A formula is drawn as it was put, with the source it was read as.
  return block.kind === "formula" && now
    ? html`<div class="corrected" data-kind="corrected">${sign("corrected")}<span
        class="away">Changed by you. Not checked since you changed it. Now </span>
        ${formula(now, true, spent)}<p class="quiet">Read as
        <s class="was" dir="ltr">${marked(cutText(read, 2000).text)}</s></p></div>`
    : html`<div class="corrected" data-kind="corrected">${changed(read, now)}</div>`;
}

/** @param {Block} block @param {number} number Of the block, from 1.
 * @param {Drawing} drawing */
function drawBlock(block, number, { element, spent, table, changes, editing }) {
  if (block.kind !== "table") {
    if (editing?.block === number && !editing.cell && !editing.row)
      return area(editing);
    const change = changes?.blocks.get(number);
    if (change) return rewritten(block, change, spent);
  }
  switch (block.kind) {
    case "text": {
      // A formula set apart in brackets: one run of math, kept with its source.
      const [run, ...others] = block.runs;
      if (block.source?.startsWith("\\[") && others.length === 0 && "math" in run)
        return formula(run.math, true, spent);
      const { made, left } = runs(block, spent);
      /** @param {unknown} drawnText */
      const noted = (drawnText) =>
        left ? [drawnText, cutNote(left, "characters are")] : drawnText;
      // A heading of a page read whole says its level itself (C325). Each is
      // under the heading of its page, which is there however little of the
      // document is.
      if (element.type === "title" || block.heading === 1)
        return noted(html`<h3 class="title" dir="auto">${made}</h3>`);
      if (element.type === "section_heading" || block.heading)
        return noted(html`<h3 class="heading" dir="auto">${made}</h3>`);
      return noted(html`<p dir="auto">${made}</p>`);
    }
    case "code": {
      const { text, left } = taken(block.text, spent);
      return html`<pre class="code" dir="auto">${marked(text)}</pre>${cutNote(left, "characters are")}`;
    }
    case "formula":
      return formula(block.latex, true, spent);
    case "table":
      return tableView(block.table, table(number), spent);
    case "source": {
      const { text, left } = taken(block.text, spent);
      return html`<p class="why">${block.why}</p>
        <pre class=${element.whole_page ? "whole" : "code"} dir="auto">${marked(text)}</pre>
        ${cutNote(left, "characters are")}`;
    }
    default:
      return nothing;
  }
}

/** The blocks of an element, each in its own place, numbered from 1.
 * @param {Drawing} drawing
 * @param {number} [only] One of them alone. */
function blocks(drawing, only) {
  const all = drawing.element.blocks;
  /** @type {Map<number, Mark[]>} */
  const own = new Map();
  for (const mark of drawing.marks) {
    const { level, block } = mark.target;
    if (level !== "block" || block === undefined) continue;
    const found = own.get(block);
    if (found) found.push(mark);
    else own.set(block, [mark]);
  }
  // A block with no mark of its own takes no node for one (C321).
  const made = (/** @type {Block} */ block, /** @type {number} */ number) => {
    const marks = own.get(number);
    const names = marks ? markNames(marks, drawing) : nothing;
    // Of several blocks of a chosen part, each can be chosen by key.
    if (drawing.chooseBlock && block.kind !== "table") {
      const chosen = drawing.chosenBlock === number;
      return html`<div class="block" data-block=${number} tabindex="0" role="group"
        aria-label=${`Block ${number}`} aria-current=${chosen ? "true" : nothing}
        @keydown=${(/** @type {KeyboardEvent} */ event) => {
          if (event.key !== "Enter" || event.target !== event.currentTarget) return;
          event.preventDefault();
          event.stopPropagation();
          drawing.chooseBlock?.(number);
        }}>${names}${drawBlock(block, number, drawing)}</div>`;
    }
    return marks
      ? html`<div class="block" data-block=${number} tabindex="-1">${names}${drawBlock(block, number, drawing)}</div>`
      : html`<div class="block" data-block=${number}>${drawBlock(block, number, drawing)}</div>`;
  };
  if (only !== undefined) return made(all[only - 1], only);
  if (all.length === 1) return made(all[0], 1);
  const drawn = all.slice(0, LIMITS.blocks).map((block, at) => made(block, at + 1));
  return all.length > LIMITS.blocks
    ? [drawn, cutNote(all.length - LIMITS.blocks, "blocks are")]
    : drawn;
}

/**
 * What an element holds, under the names of the marks on the whole of it.
 *
 * @param {Drawing} drawing
 * @param {number} page
 * @param {boolean} pictured Whether the page's picture can be shown.
 * @param {number} [only] One of its blocks alone.
 * @param {boolean} [live] Whether the document is still being read.
 */
export function content(drawing, page, pictured, only, live = false) {
  // A part that was not read says so itself, in its own words.
  const whole = drawing.marks.filter(
    (mark) =>
      mark.target.level === "part" &&
      !(drawing.element.status === "failed" && kindOf(mark.finding) === "failed"),
  );
  const said = held(drawing, page, pictured, only, live);
  return whole.length ? [markNames(whole, drawing), said] : said;
}

/**
 * @param {Drawing} drawing
 * @param {number} page
 * @param {boolean} pictured
 * @param {number | undefined} only
 * @param {boolean} live
 */
function held(drawing, page, pictured, only, live) {
  const { element } = drawing;
  // What a part is, is known once it is read: a waiting one shows no picture of
  // its own, as it may turn out to be no figure.
  if (element.status === "waiting") {
    return live
      ? html`<div class="unread" role="img" aria-label="Not read yet"></div>`
      : html`<p class="ended">${icon("minus")} Not read: the reading ended before
          this part.</p>`;
  }
  const { picture, reached = false, told } = drawing;
  const place = picture ? { picture, reached, told } : undefined;
  const figure = isPicture(element) ? figureView(element, page, pictured, place) : null;
  /** @param {unknown} said */
  const withPicture = (said) => (figure ? [said, figure] : said);
  if (element.status === "failed") {
    const { editing, changes } = drawing;
    if (editing?.block === 1) return withPicture(area(editing));
    const typed = changes?.blocks.get(1);
    if (typed)
      return withPicture(
        html`<p class="why">This part was not read. What a person typed:</p>
        <div class="corrected" data-kind="corrected">${changed("", typed.now)}</div>`,
      );
    const said = isPrint(element)
      ? printNotRead(element)
      : "This part could not be read.";
    return withPicture(
      html`<div class="part-failed field" data-kind="failed">${sign("failed")}
      <span>${said} Look at it on the page.</span></div>`,
    );
  }
  // A figure's picture and what was not read of it, then its lettering.
  if (figure) return [figure, blocks(drawing, only)];
  if (element.blocks.length === 0) {
    return html`<p class="nothing">${icon("minus")} Nothing to read here</p>`;
  }
  return blocks(drawing, only);
}

// A list item that starts with a mark of its own needs no bullet.
const OWN_MARK = /^\s*(?:[-*+•‣◦·–—]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)]|\[\d+\])\s/u;

/** Whether a list item is given a bullet. @param {Element} element */
function bulleted(element) {
  const first = element.blocks[0];
  if (element.type !== "list_item" || first?.kind !== "text") return false;
  const run = first.runs[0];
  return !run || !("text" in run) || !OWN_MARK.test(run.text.slice(0, 20));
}

/**
 * @typedef {object} Choosing
 * @property {(at: number) => boolean} chosen
 * @property {(at: number) => boolean} hovered
 * @property {number | null} stop The part that Tab reaches, if on this page.
 * @property {(at: number, from?: "key", block?: number) => void} choose
 * @property {(at: number | null) => void} hover
 * @property {(at: number) => Cell | null} cell The chosen cell of a part.
 * @property {(at: number, cell: Cell, from: "click" | "key") => void} chooseCell
 * @property {(at: number) => void} enter Into the part's first table.
 * @property {(at: number) => void} leave Back from a cell to its part.
 * @property {boolean} pictured Whether the page's picture can be shown.
 * @property {(at: number) => Mark[]} marks What the checks say of a part.
 * @property {Mark[]} pageMarks What they say of the page, or of what is not on it.
 * @property {string | null} current The mark at hand, by its ID.
 * @property {(finding: Finding) => void} open A mark is pressed.
 * @property {boolean} away Whether the app is not answering.
 * @property {(element: Element) => import("../corrections/dealt.js").Changes | undefined}
 *   changes What a person changed in an element.
 * @property {(element: Element) => Typing | undefined} editing What is typed in it.
 * @property {(at: number) => number | undefined} block The chosen block of a part.
 * @property {(at: number) => number | undefined} captioned The block whose caption
 *   is chosen.
 * @property {(element: string) => import("../figure/take.js").Told} [taking] What
 *   is being made of a picture, and said.
 * @property {(at: number, block: number, from: "click" | "key") => void} chooseCaption
 * @property {"waiting" | "reading" | "done" | "failed"} [state] The page's.
 * @property {boolean} [live] Whether the document is still being read.
 * @property {boolean} [inPart] Whether some of a page not read to its end was.
 * @property {(at: number) => boolean} [fresh] Whether a part was read just now.
 * @property {boolean} [stale] Whether what is held of the page is of before it
 *   changed, and the newer is on its way.
 */

/**
 * One element on the reading side.
 *
 * @param {number} page
 * @param {number} at Its place on the page, from 0: the browser numbers what it
 *   builds, and no string of a result names anything (C310).
 * @param {Element} element
 * @param {Choosing} choosing
 * @param {Budget} spent
 * @param {number} [picture] Which of the page's pictures it is, from 1.
 */
function part(page, at, element, choosing, spent, picture) {
  // What a part is, is known once it is read: until then only its place is.
  const waiting = element.status === "waiting";
  const type = waiting ? undefined : kindOfType(element);
  const changes = choosing.changes(element);
  const editing = choosing.editing(element);
  // What a person typed for a part that was not read stands in its place.
  const failed = element.status === "failed" && !changes?.blocks.has(1);
  let name = `${waiting ? "Part" : nameOf(element)}, page ${page}`;
  if (waiting)
    name += choosing.live ? ", not read yet" : ", not read: the reading ended";
  const marks = choosing.marks(at);
  const found = marks.map((mark) => mark.finding);
  const kind = failed ? "failed" : worst(found);
  const words = [...new Set(places(found).map((one) => wordOf(one).toLowerCase()))];
  if (failed && !words.includes("not read")) words.unshift("not read");
  if (changes || words.includes("changed by you")) {
    if (!words.includes("changed by you")) words.push("changed by you");
    words.push(
      changes && elementChecked(changes)
        ? "checked again since"
        : "not checked since you changed it",
    );
  }
  const chosen = choosing.chosen(at);
  const several = element.blocks.length > 1;
  const classes = [
    "part",
    type ?? "",
    choosing.chosen(at) ? "chosen" : "",
    choosing.hovered(at) ? "hover" : "",
    !waiting && bulleted(element) ? "bulleted" : "",
    // Of a reading, and so in no document that was opened with its result.
    ...(waiting && !choosing.live ? ["not-reached"] : []),
    ...(choosing.fresh?.(at) ? ["fresh"] : []),
  ].join(" ");
  const cell = choosing.cell(at);
  /** @type {Drawing} */
  const drawing = {
    element,
    picture,
    reached: choosing.stop === at,
    told: choosing.taking?.(element.id),
    spent,
    marks,
    current: choosing.current,
    open: choosing.open,
    changes,
    editing,
    chosenBlock: choosing.block(at),
    ...(chosen && several
      ? { chooseBlock: (block) => choosing.choose(at, "key", block) }
      : {}),
    table: (block) => ({
      marks: tableMarks(marks, block),
      cell:
        cell?.block === block
          ? {
              row: cell.row,
              column: cell.column,
              ...(cell.added === undefined ? {} : { added: cell.added }),
              ...(cell.via ? { via: cell.via } : {}),
            }
          : null,
      captioned: choosing.captioned(at) === block,
      chooseCaption: (from) => choosing.chooseCaption(at, block, from),
      ...(changes
        ? {
            changes: {
              cells: changes.cells.get(block) ?? new Map(),
              rows: changes.rows.get(block) ?? [],
              caption: changes.blocks.get(block),
              checked: changes.checked.has(block),
            },
          }
        : {}),
      ...(editing?.block === block ? { editing } : {}),
      // Every table of the part that Tab reaches has a stop of its own: the
      // arrows do not leave a table.
      stop: choosing.stop === at,
      choose: (place, from) => choosing.chooseCell(at, { block, ...place }, from),
      leave: () => choosing.leave(at),
    }),
  };
  return html`<div class=${classes} role="group" tabindex=${choosing.stop === at ? "0" : "-1"}
    aria-label=${[name, ...words].join(", ")}
    aria-current=${choosing.chosen(at) ? "true" : nothing}
    data-page=${page} data-at=${at} data-kind=${kind ?? nothing}
    @click=${(/** @type {Event} */ event) => {
      // Of several blocks, the one that was pressed.
      const pressed = /** @type {HTMLElement} */ (event.target).closest(".block");
      const block = several && pressed ? Number(pressed.getAttribute("data-block")) : 0;
      choosing.choose(at, undefined, block || undefined);
    }}
    @keydown=${(/** @type {KeyboardEvent} */ event) => {
      // Not what a cell or a frame inside the part is pressed with, nor what the
      // browser's own keys are.
      if (event.target !== event.currentTarget) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const into =
        hasTable(element) &&
        (event.key === "ArrowRight" || (event.key === "Enter" && choosing.chosen(at)));
      if (!into && event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      if (into) choosing.enter(at);
      else choosing.choose(at, "key");
    }}
    @pointerenter=${() => choosing.hover(at)}
    @pointerleave=${() => choosing.hover(null)}>${content(drawing, page, choosing.pictured, undefined, choosing.live ?? false)}</div>`;
}

/**
 * What is said of a page beside its number: what of it is not read, and why.
 *
 * @param {NonNullable<Choosing["state"]>} state The page's.
 * @param {PageShape | undefined} data
 * @param {boolean} inPart
 */
function readOf(state, data, inPart) {
  const count = (/** @type {Element["status"]} */ status) =>
    data?.elements.filter((element) => element.status === status).length ?? 0;
  const failed = count("failed");
  if (state === "waiting") return "waiting";
  if (state === "reading") return "being read";
  if (state === "done") return failed ? `${failed} not read` : "";
  // The reading ended before the page was read to its end.
  const found = count("waiting");
  let told = inPart ? "partly read" : "not read";
  if (found) {
    const parts = found === 1 ? "part" : "parts";
    told += `, ${found} ${parts} ${inPart ? "not read" : "found"}`;
  }
  return failed ? `${told}, ${failed} could not be read` : told;
}

/** The marks on no part of the page, each as a button: the page as a whole, and
 * what names a part that is not there. @param {Choosing} choosing */
function pageNames({ pageMarks, current, open }) {
  if (!pageMarks.length) return nothing;
  const shown = pageMarks.slice(0, MOST_NAMED).map((mark, at) => ({ mark, at }));
  const held = pageMarks.findIndex((one) => one.finding.id === current);
  if (held >= MOST_NAMED) shown[MOST_NAMED - 1] = { mark: pageMarks[held], at: held };
  const more = pageMarks.length - shown.length;
  return html`<div class="page-marks">
    ${shown.map(({ mark: { finding } }) => {
      const kind = kindOf(finding);
      return html`<button class="mark-name" type="button" data-kind=${kind}
        aria-current=${finding.id === current ? "true" : nothing}
        @click=${() => open(finding)}>${sign(kind)}<strong>${wordOf(finding)}</strong>
        <span>${
          // It stands on the first page, and is not about that page.
          finding.whole_document ? "The whole document: " : nothing
        }<span dir="auto">${marked(cutText(finding.reason, 120).text)}</span></span></button>`;
    })}
    ${
      more
        ? html`<p class="cut-note">${told(more)} more on this page are listed under what
          was found.</p>`
        : nothing
    }
  </div>`;
}

/**
 * The reading side of one page.
 *
 * @param {number} number
 * @param {number} total
 * @param {PageShape | undefined} data What was read on it, once it is here.
 * @param {Choosing} choosing
 */
export function pageText(number, total, data, choosing) {
  const state = choosing.state ?? "done";
  const notRead = readOf(state, data, choosing.inPart ?? false);
  // Those still open: not what was answered, holds or is gone.
  const count = places(data?.findings ?? []).filter(
    (one) => !one.whole_document && !("state" in one),
  ).length;
  const look = count ? `${told(count)} to look at` : "";
  // Of a page that was read to its end, what was marked says all of it.
  const said =
    state === "done" && look ? look : [notRead, look].filter(Boolean).join(", ");
  const folio = html`<h2 class="folio">
    <strong><span class="away">Page </span>${number}</strong>
    <span class="quiet">${total > 1 ? `of ${total}${said ? ", " : ""}` : ""}${said}</span>
  </h2>`;
  // A page that has not been looked at yet has nothing to show but its number.
  // What was read of it before is shown until it is read again.
  if (state === "waiting" && data && data.elements.length === 0) return folio;
  if (state === "failed" && data && data.elements.length === 0) {
    return html`${folio}
      <p class="nothing">${icon("minus")} This page was not read.</p>`;
  }
  // Nothing is said to be missing from a page that is being read, or of which what
  // is held is of before it changed.
  const early = data?.elements.length === 0 && (state !== "done" || choosing.stale);
  if (!data || early) {
    return html`${folio}
      ${
        choosing.away
          ? html`<p class="nothing">${icon("minus")} Not loaded: the app is not
              answering.</p>`
          : html`<div class="unread" role="img" aria-label="Not here yet"></div>`
      }`;
  }
  const whole = data.elements.some((element) => element.whole_page);
  const spent = budget();
  let pictures = 0;
  return html`${folio}
    ${pageNames(choosing)}
    ${
      data.elements.length === 0
        ? html`<p class="nothing">${icon("minus")} Nothing was found on this page: no
            text, table or picture. Look at the page to see that it is blank.</p>`
        : nothing
    }
    ${
      whole
        ? html`<p class="whole-note quiet">This page was read in one go, so nothing
            says where on the page each part stands. Choosing it shows the whole
            page.</p>`
        : nothing
    }
    ${data.elements
      .slice(0, LIMITS.parts)
      .map((element, at) =>
        part(number, at, element, choosing, spent, isPicture(element) ? ++pictures : 0),
      )}
    ${
      spent.undrawn
        ? html`<p class="cut-note">${told(spent.undrawn)} formulas of this page are
            shown as their source, as it holds very many.</p>`
        : nothing
    }
    ${cutNote(data.elements.length - LIMITS.parts, "parts of this page are")}`;
}
