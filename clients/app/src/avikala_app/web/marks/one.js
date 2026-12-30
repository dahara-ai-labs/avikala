// The view "One at a time" (DESIGN.md): the places that need a look as a list of
// contents, and the one at hand as a headline, with the page's own picture above
// what was read right below it.

import { hint, others, padded, placeCrop, unjudgedToo, walk } from "../dock.js";
import { ways } from "../figure/figure.js";
import { place } from "../places.js";
import { icon, sign } from "../signs.js";
import { verdict } from "../state.js";
import { tableView } from "../table/table.js";
import { budget, cutText, told as number } from "../text/limits.js";
import { marked } from "../text/marked.js";
import { content, tableMarks } from "../text/text.js";
import { html, nothing, render } from "../vendor/lit-html/lit-html.js";
import {
  expectation,
  FROM_BEFORE,
  fillsPage,
  foundIn,
  kindOf,
  linesOf,
  places,
  REST_AS_READ,
  sinceWords,
  wordOf,
} from "./model.js";
import { headline, notChecked } from "./overview.js";
import { what, where } from "./where.js";

/** @typedef {import("./desk.js").Desk} Desk */
/** @typedef {import("./model.js").Mark} Mark */
/** @typedef {import("./model.js").Target} Target */
/** @typedef {import("../types.js").Element} Element */
/** @typedef {import("../types.js").Finding} Finding */

// The list of contents draws this many places at a time.
const LISTED = 100;
// The rows of a table that are shown below the page: the marked one, with one
// above and one below.
const AROUND = 3;

/**
 * @typedef {object} Told
 * @property {Desk} desk
 * @property {import("../dock.js").Told["chosen"]} chosen The part of the mark at
 *   hand, as the panel below the text has it.
 * @property {number | undefined} at Which of the document's places is at hand.
 * @property {number} total How many are stepped through.
 * @property {Target | null} target Where the mark at hand stands.
 * @property {Element | null} element The part it stands on.
 * @property {number} [picture] Which of its page's pictures that part is, from 1.
 * @property {Mark[]} marks Those of that part.
 * @property {boolean} whole Whether the whole page is shown.
 * @property {() => void} toggleWhole
 * @property {boolean} pictured Whether the pages' pictures can be shown.
 * @property {string} problem Why they cannot, in words.
 * @property {unknown} [reading] The panel of a document that is not read to its end.
 * @property {unknown} [after] What can be done with a whole document.
 * @property {() => void} start To the first place of all.
 * @property {boolean} [rests] Whether to stay at how the reading ended, rather than
 *   wait for a mark that is being gone to.
 * @property {Correcting} correcting What is chosen, changed and typed (14.8).
 *
 * @typedef {object} Correcting
 * @property {import("../text/text.js").Cell | null} cell The chosen cell.
 * @property {number | undefined} block The chosen block of the part.
 * @property {number | undefined} captioned The block whose caption is chosen.
 * @property {import("../corrections/dealt.js").Changes | undefined} changes
 * @property {import("../text/text.js").Typing | undefined} editing
 * @property {(block: number, at: import("../table/table.js").Spot,
 *   from: "click" | "key") => void} chooseCell
 * @property {(block: number) => void} chooseCaption
 * @property {(block: number) => void} chooseBlock
 * @property {() => void} leave Leave what is being typed, as Escape does.
 */

/** @param {Desk} desk @param {Finding} finding @param {boolean} same Whether the
 * one before it is of the same page. @param {number} at In the list. */
function entry(desk, finding, same, at) {
  const kind = kindOf(finding);
  const now = desk.current?.id === finding.id;
  const key = `c:${finding.id}`;
  if (!now && !desk.drawn(key, at))
    return html`<li class="undrawn" data-key=${key}></li>`;
  const name = what(finding, desk.read(finding.page));
  return html`<li data-key=${key}><button type="button" class=${now ? "field" : ""}
    aria-current=${now ? "step" : nothing} data-kind=${now ? kind : nothing}
    @click=${() => desk.go(finding)}>
    <span class="folio">${
      finding.whole_document
        ? nothing
        : html`<span class="away">Page </span><span
      class=${same ? "away" : ""}>${finding.page}</span>`
    }</span>
    <span class="what"><strong>${wordOf(finding)}</strong>
      ${sinceWords(finding) ? html`<span class="since">${sinceWords(finding)}</span>` : nothing}
      <span class="short" dir="auto">${name ? marked(name) : ""}</span></span>
    ${sign(kind)}
  </button></li>`;
}

/** @param {Desk} desk @param {Finding[]} list */
function contents(desk, list) {
  const here = list.findIndex((one) => one.id === desk.current?.id);
  const start = Math.max(0, Math.floor(Math.max(0, here) / LISTED) * LISTED);
  const shown = list.slice(start, start + LISTED);
  const after = list.length - start - shown.length;
  const jump = (/** @type {Finding} */ to, /** @type {string} */ words) =>
    html`<p class="elsewhere"><button class="button plain" type="button"
      @click=${() => desk.go(to)}>${words}</button></p>`;
  const unjudged = desk.document.findings.could_not_be_judged;
  // The column of the page numbers is as wide as the longest of them.
  const digits = Math.max(2, String(list.at(-1)?.page ?? 0).length);
  return html`<nav class="contents" data-digits=${digits} aria-label="Places to look at">
    ${start ? jump(list[start - 1], `${number(start)} places before`) : nothing}
    <ol>${shown.map((finding, at) =>
      entry(
        desk,
        finding,
        at > 0 && !shown[at - 1].whole_document && shown[at - 1].page === finding.page,
        at,
      ),
    )}</ol>
    ${after > 0 ? jump(list[start + LISTED], `${number(after)} places after`) : nothing}
    ${
      desk.complete
        ? nothing
        : html`<p class="elsewhere quiet" role="status">Some pages have not arrived yet.</p>`
    }
    ${
      unjudged
        ? html`<label class="toggle elsewhere">
          <input type="checkbox" .checked=${desk.unjudged}
            @change=${(/** @type {Event} */ event) =>
              desk.setUnjudged(
                /** @type {HTMLInputElement} */ (event.currentTarget).checked,
              )} />
          Also ${unjudged === 1 ? "the one that" : `the ${number(unjudged)} that`} could not
          be judged</label>`
        : nothing
    }
  </nav>`;
}

/** Nothing to go through: what can be said, and first what was not checked.
 * @param {Told} told */
function end({ desk, reading, after, total, start }) {
  const toFirst = total
    ? html`<button class="button main" type="button" @click=${start}>
      Start with the first ${hint(desk, "J")}</button>`
    : nothing;
  const beside = html`<a class="button" href=${desk.href("side")}>See it side by side ${hint(desk, "V")}</a>`;
  // Of a document that is not read to its end, how its reading stands, and what
  // can be done with it: nothing is said to have been found, or not.
  if (reading) {
    return html`<div class="end">
      ${reading}
      <div class="acts">${toFirst}${beside}</div>
    </div>`;
  }
  const { head, text } = verdict(desk.document);
  const unjudged = desk.document.findings.could_not_be_judged;
  return html`<div class="end">
    ${headline(head)}
    <p dir="auto">${marked(text)}</p>
    <div class="acts">
      ${toFirst}${beside}
      ${
        unjudged
          ? html`<button class="button plain" type="button"
            @click=${() => desk.setUnjudged(true)}>Go through what could not be judged</button>`
          : nothing
      }
      ${after ?? nothing}
    </div>
  </div>`;
}

/** The rows of a table that are shown below the page: those around the marked one.
 * @param {import("../types.js").Table} table @param {number} row */
function around(table, row) {
  const first = table.header_rows + 1;
  const from = Math.max(first, Math.min(row - 1, table.rows - AROUND + 1));
  return { from, to: from + AROUND - 1 };
}

/** The block of the part that the mark is on, if it is a table.
 * @param {Told} told */
export function markedTable({ element, target }) {
  const block = element?.blocks[(target?.block ?? 0) - 1];
  return block?.kind === "table" ? block.table : undefined;
}

/** What the table of a block is told, of the marked part.
 * @param {Told} told @param {number} block
 * @returns {import("../table/table.js").Choosing} */
function tableOf({ marks, correcting }, block) {
  const { cell, changes, editing } = correcting;
  return {
    cell: cell?.block === block ? cell : null,
    stop: true,
    choose: (at, from) => correcting.chooseCell(block, at, from),
    captioned: correcting.captioned === block,
    chooseCaption: () => correcting.chooseCaption(block),
    leave: () => correcting.leave(),
    marks: tableMarks(marks, block),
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
  };
}

/** What was read at the place of the mark. @param {Told} told */
function reading(told) {
  const { element, target, desk, pictured, correcting } = told;
  if (!element) {
    const words =
      target?.why === "undrawn"
        ? "What was read there is not drawn, as the page is very large. The result holds it."
        : target?.why === "no_part"
          ? "Nothing of what was read is shown, as the part it names is not on the page."
          : desk.current?.whole_document
            ? "This is about the document as a whole."
            : "This is about the page as a whole. Look at the page above.";
    return html`<p class="quiet">${words}</p>`;
  }
  const table = markedTable(told);
  if (table && target?.block !== undefined) {
    const block = target.block;
    return tableView(
      table,
      {
        ...tableOf(told, block),
        ...(target.row === undefined ? {} : { rows: around(table, target.row) }),
      },
      budget(),
    );
  }
  return content(
    {
      element,
      spent: budget(),
      marks: [],
      current: null,
      open: () => {},
      changes: correcting.changes,
      editing: correcting.editing,
      chosenBlock: correcting.block,
      ...(element.blocks.length > 1 && target?.block === undefined
        ? { chooseBlock: correcting.chooseBlock }
        : {}),
      table: (block) => tableOf(told, block),
    },
    desk.current?.page ?? 1,
    pictured,
    target?.block,
  );
}

/** A picture of a part, or of the page, put in its place once drawn. */
const crop = (/** @type {string} */ name, /** @type {string} */ label) =>
  html`<div class=${name} aria-hidden=${label ? nothing : "true"}>
    <div class="crop"><img alt=${label} hidden /></div>
  </div>`;

/** The page's picture above what was read: the part, or the page as a whole.
 * @param {Told} told */
function evidence(told) {
  const { element, desk, whole, pictured, problem } = told;
  if (!pictured) return html`<p class="quiet">${problem}</p>`;
  if (whole || !element || fillsPage(element))
    return html`<img class="sheet-picture" alt=${`Page ${desk.current?.page} of the document`} hidden />`;
  const table = markedTable(told);
  const [x0, , x1] = element.box;
  const broad = Boolean(table) && x1 - x0 > 0.6;
  return html`${table?.header_rows ? crop("heads", "") : nothing}
    ${crop("half left", "This part of the page")} ${broad ? crop("half right", "") : nothing}`;
}

/** @type {WeakMap<Element, HTMLElement>} */
const taking = new WeakMap();

/** The ways a picture is taken by itself, each picture's its own: what is said there,
 * as that it was copied, is of that one alone.
 * @param {Element} element @param {number} page @param {number} picture */
function waysOf(element, page, picture) {
  const held = taking.get(element) ?? document.createElement("div");
  if (!taking.has(element)) {
    taking.set(element, held);
    held.className = "taking";
    render(ways(element, page, { picture, reached: true }), held);
  }
  return held;
}

/** The page above what was read, with what turns it to the whole page. One about
 * the whole document has no page to show.
 * @param {Told & { desk: Desk & { current: Finding } }} told */
function pageHalf(told) {
  const { desk, element, picture, pictured, whole, toggleWhole } = told;
  const table = markedTable(told);
  return html`<section class="half-page">
      <div class="label">
        <h3>On the page</h3>
        ${
          element && picture && pictured
            ? waysOf(element, desk.current.page, picture)
            : nothing
        }
        ${
          element && !fillsPage(element)
            ? html`<button class="button plain" type="button" @click=${toggleWhole}>
              ${icon(whole ? "smaller" : "larger")} ${whole ? "This part" : "Whole page"}
              ${hint(desk, "Z")}</button>`
            : nothing
        }
      </div>
      <div class=${`evidence${table && !whole ? " tabled" : ""}${table && element && element.box[2] - element.box[0] > 0.6 ? " broad" : ""}`}
        tabindex="0" role="region" aria-label="The page, scroll for more">${evidence(told)}</div>
    </section>`;
}

/** @param {Told & { desk: Desk & { current: Finding } }} told */
function story(told) {
  const { desk, at, total, element, target } = told;
  const finding = desk.current;
  const kind = kindOf(finding);
  const dealt = kind === "corrected" || kind === "settled";
  const expected = dealt ? "" : expectation(finding);
  const notes = [
    target?.why === "no_part"
      ? "The part that this names is not among those of the page."
      : "",
    target?.why === "no_row" || target?.why === "no_block"
      ? "The exact place that this names is not there, so the mark stands on more of the part."
      : "",
    element?.whole_page
      ? "This page was read in one go, so where this stands on it is not known."
      : "",
    kind === "could_not_be_judged" ? "Nothing is claimed about this." : "",
    dealt ? foundIn(finding) : "",
  ].filter(Boolean);
  // Before an answer, moving on is the quieter way.
  const next = desk.correcting && !desk.correcting.done ? "button" : "button main next";
  // Stop, "Read it again" and Delete are not lost by being at a mark.
  const { reading: unended, after } = told;
  return html`${notChecked(desk.document.checks, 2)}
    <header class="field" data-kind=${kind}>
      <div class="title">${sign(kind)}<h2 class="cut" tabindex="-1">${wordOf(finding)}</h2></div>
      <p class="where" dir="auto">${marked(where(finding, desk.read(finding.page)))}</p>
      <p class="why" dir="auto">${marked(cutText(finding.reason, 1000).text)}</p>
      ${expected ? html`<p class="figures" dir="auto">${marked(expected)}</p>` : nothing}
      ${sinceWords(finding) ? html`<p class="note since">${sinceWords(finding)}</p>` : nothing}
      ${"rest" in finding && finding.rest ? html`<p class="note">${REST_AS_READ}</p>` : nothing}
      ${"since" in finding && finding.since ? html`<p class="note since">${FROM_BEFORE}</p>` : nothing}
      ${notes.map((note) => html`<p class="note">${note}</p>`)}
      ${unjudgedToo(desk, "narrow-only")}
      ${walk(desk, at, total)}
    </header>
    ${finding.whole_document ? nothing : pageHalf(told)}
    <section class="half-text">
      <div class="label"><h3>As it was read</h3></div>
      <div class="reading read">${reading(told)}</div>
    </section>
    ${unended ? html`<section class="end">${unended}</section>` : nothing}
    <footer>
      <div class="place" data-place="actions">${place("actions", told.chosen, desk)}</div>
      ${
        total > 1
          ? html`<button class=${next} type="button" @click=${() => desk.step(1)}>
            Next mark ${hint(desk, "J")}</button>`
          : nothing
      }
      <a class=${total > 1 ? "button plain across" : "button main across"}
        href=${desk.href("side")}>See it side by side ${hint(desk, "V")}</a>
      ${others("others-one", place("lesser", told.chosen, desk))}
      ${after ?? nothing}
    </footer>`;
}

/** @param {Told} told */
export function oneView(told) {
  const { desk } = told;
  const list = places(desk.findings, desk.unjudged);
  const current = desk.current;
  return html`<div class=${list.length || current ? "one-sheet" : "one-sheet alone"}>
    ${list.length || current ? contents(desk, list) : nothing}
    <main class="stage" tabindex="-1">
      ${
        current
          ? story({ ...told, desk: { ...desk, current } })
          : told.total && !told.rests
            ? html`<p class="end" role="status">Opening.</p>`
            : end(told)
      }
    </main>
  </div>`;
}

/**
 * Put the pictures of a drawn view in their places, and bring the marked row into
 * sight: where a row stands on the page is not known, so its share of the table's
 * height is where the picture is scrolled to, and no more.
 *
 * @param {HTMLElement} stage
 * @param {Told} told
 * @param {{ width: number, height: number }} page
 * @param {(image: HTMLImageElement, wide: number) => void} want
 */
export function arrangeOne(stage, told, page, want) {
  const holder = /** @type {HTMLElement | null} */ (stage.querySelector(".evidence"));
  if (!holder) return;
  const images = [...holder.querySelectorAll("img")];
  if (!images.length) return;
  const element = told.element;
  const sheet = holder.querySelector(".sheet-picture");
  if (sheet || !element) {
    holder.style.removeProperty("height");
    holder.scrollTop = 0;
    for (const image of images) want(image, holder.clientWidth * devicePixelRatio);
    return;
  }
  const [x0, y0, x1, y1] = element.box;
  const table = markedTable(told);
  // Where the row stands among the lines of the picture: a row that the reading
  // lost is a line of it all the same.
  const stands =
    table && told.target?.row !== undefined
      ? linesOf(
          told.marks.map((mark) => mark.finding),
          element.id,
          told.target.block ?? 0,
          told.target.row,
          table.rows,
        )
      : undefined;
  const lines = stands?.rows ?? table?.rows ?? 1;
  for (const image of images) {
    const heads = image.closest(".heads");
    const share = table ? (table.header_rows / lines) * (y1 - y0) : 0;
    const box = table ? element.box : padded(element.box, page);
    placeCrop(image, heads ? [x0, y0, x1, y0 + share] : box, page);
    want(image, (holder.clientWidth / (x1 - x0)) * devicePixelRatio);
  }
  const halves = /** @type {HTMLElement[]} */ ([...holder.querySelectorAll(".half")]);
  holder.style.removeProperty("height");
  for (const half of halves) half.style.removeProperty("height");
  const crops = /** @type {HTMLElement[]} */ ([...holder.querySelectorAll(".crop")]);
  for (const crop of crops) {
    crop.style.removeProperty("width");
    crop.style.removeProperty("margin-inline");
  }
  const cropped = /** @type {HTMLElement | null} */ (
    holder.querySelector(".half.left .crop")
  );
  const row = stands?.row;
  if (!table || row === undefined || !cropped) {
    holder.scrollTop = 0;
    return;
  }
  let line = cropped.offsetHeight / lines;
  if (holder.classList.contains("broad") && matchMedia("(max-width: 899px)").matches) {
    // Each half shows the row with one above and one below.
    for (const half of halves) {
      half.style.setProperty("height", `${Math.ceil(line * 3)}px`);
      half.scrollTop = Math.max(0, (row - 2) * line);
    }
    return;
  }
  // The headings, and the row with as many above and below as the window has room
  // for, in whole rows.
  const heads = table.header_rows;
  // A narrow table is enlarged so much that a few rows fill the window: it is
  // shown less large, so that the row is there with one above and one below.
  const most = Number.parseFloat(getComputedStyle(holder).maxHeight) || Infinity;
  const needed = line * Math.min(lines, heads + 3);
  if (!holder.classList.contains("broad") && needed > most) {
    const share = most / needed;
    for (const crop of crops) {
      crop.style.setProperty("width", `${share * 100}%`);
      crop.style.setProperty("margin-inline", "auto");
    }
    line *= share;
  }
  const wished = matchMedia("(min-height: 1000px)").matches ? 2 : 1;
  const fits = Math.floor((most / line - heads - 1) / 2 + 0.01);
  const around = Math.max(1, Math.min(wished, fits));
  holder.style.setProperty("height", `${Math.ceil(line * (heads + 2 * around + 1))}px`);
  holder.scrollTop = Math.max(0, (row - 1 - heads - around) * line);
}
