// What was read, as elements of our own (C310): every string is text, set apart by
// its direction. A table and a formula are shown as their source, until task 14.6
// draws them.

import { icon, sign } from "../signs.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { marked } from "./marked.js";

/** @typedef {import("../types.js").Element} Element */
/** @typedef {import("../types.js").Block} Block */
/** @typedef {import("../types.js").PageShape} PageShape */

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

/** A recording's table, until 14.6 draws it: a line for each row.
 * @param {import("../types.js").Table} table */
function tableSource(table) {
  const rows = Array.from({ length: table.rows }, () =>
    Array.from({ length: table.columns }, () => ""),
  );
  for (const cell of table.cells) {
    const row = rows[cell.row - 1];
    if (row && cell.column <= table.columns) row[cell.column - 1] = cell.text;
  }
  return rows.map((cells) => cells.join(" | ")).join("\n");
}

/** @param {Block} block @param {Element} element */
function drawBlock(block, element) {
  switch (block.kind) {
    case "text": {
      const runs = block.runs.map((run) =>
        "math" in run
          ? html`<code class="math">${marked(run.math)}</code>`
          : marked(run.text),
      );
      // A heading of a page read whole says its level itself (C325).
      if (element.type === "title" || block.heading === 1)
        return html`<h2 class="title" dir="auto">${runs}</h2>`;
      if (element.type === "section_heading" || block.heading)
        return html`<h3 class="heading" dir="auto">${runs}</h3>`;
      return html`<p dir="auto">${runs}</p>`;
    }
    case "code":
      return html`<pre class="code" dir="auto">${marked(block.text)}</pre>`;
    case "formula":
      return html`<pre class="formula" dir="ltr">${marked(block.latex)}</pre>`;
    case "table":
      return html`<pre class="code rows" dir="auto">${marked(tableSource(block.table))}</pre>`;
    case "source":
      return html`<p class="why">${block.why}</p>
        <pre class=${element.whole_page ? "whole" : "code"} dir="auto">${marked(block.text)}</pre>`;
    default:
      return nothing;
  }
}

/** What an element holds. @param {Element} element @param {boolean} live */
function content(element, live) {
  if (element.status === "waiting") {
    return live
      ? html`<div class="unread" role="img" aria-label="Not read yet"></div>`
      : html`<p class="ended">${icon("minus")} Not read: the reading ended before
          this part.</p>`;
  }
  if (element.status === "failed") {
    return html`<div class="part-failed field" data-kind="failed">${sign("failed")}
      <span>This part could not be read. Look at it on the page.</span></div>`;
  }
  if (element.blocks.length === 0) {
    const figure = element.type === "figure";
    return html`<p class="nothing">${icon(figure ? "picture" : "minus")}
      ${figure ? "A picture" : "Nothing to read here"}</p>`;
  }
  return element.blocks.map((block) => drawBlock(block, element));
}

/**
 * @typedef {object} Choosing
 * @property {(at: number) => boolean} chosen
 * @property {(at: number) => boolean} hovered
 * @property {number | null} stop The part that Tab reaches, if on this page.
 * @property {(at: number) => void} choose
 * @property {(at: number | null) => void} hover
 * @property {boolean} away Whether the app is not answering.
 * @property {"waiting" | "reading" | "done" | "failed"} [state] The page's.
 * @property {boolean} [live] Whether the document is still being read.
 * @property {boolean} [inPart] Whether some of a page not read to its end was.
 * @property {(at: number) => boolean} [fresh] Whether a part was read just now.
 */

/**
 * One element on the reading side.
 *
 * @param {number} page
 * @param {number} at Its place on the page, from 0: the browser numbers what it
 *   builds, and no string of a result names anything (C310).
 * @param {Element} element
 * @param {Choosing} choosing
 */
function part(page, at, element, choosing) {
  // What a part is, is known once it is read: until then only its place is.
  const waiting = element.status === "waiting";
  const type = waiting ? undefined : kindOfType(element);
  const failed = element.status === "failed";
  let name = `${type ? TYPES[type] : "Part"}, page ${page}`;
  if (waiting)
    name += choosing.live ? ", not read yet" : ", not read: the reading ended";
  else if (failed) name += ", not read";
  const classes = [
    "part",
    type ?? "",
    waiting && !choosing.live ? "not-reached" : "",
    choosing.chosen(at) ? "chosen" : "",
    choosing.hovered(at) ? "hover" : "",
    choosing.fresh?.(at) ? "fresh" : "",
  ].join(" ");
  return html`<div class=${classes} role="group" tabindex=${choosing.stop === at ? "0" : "-1"}
    aria-label=${name}
    aria-current=${choosing.chosen(at) ? "true" : nothing}
    data-page=${page} data-at=${at} data-kind=${failed ? "failed" : nothing}
    @click=${() => choosing.choose(at)}
    @keydown=${(/** @type {KeyboardEvent} */ event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      choosing.choose(at);
    }}
    @pointerenter=${() => choosing.hover(at)}
    @pointerleave=${() => choosing.hover(null)}>${content(element, choosing.live ?? false)}</div>`;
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
  const told = readOf(state, data, choosing.inPart ?? false);
  const folio = html`<p class="folio">
    <strong><span class="away">Page </span>${number}</strong>
    <span class="quiet">${total > 1 ? `of ${total}${told ? ", " : ""}` : ""}${told}</span>
  </p>`;
  // A page that has not been looked at yet has nothing to show but its number.
  // What was read of it before is shown until it is read again.
  if (state === "waiting" && data && data.elements.length === 0) return folio;
  if (state === "failed" && data && data.elements.length === 0) {
    return html`${folio}
      <p class="nothing">${icon("minus")} This page was not read.</p>`;
  }
  if (!data) {
    return html`${folio}
      ${
        choosing.away
          ? html`<p class="nothing">${icon("minus")} Not loaded: the app is not
              answering.</p>`
          : html`<div class="unread" role="img" aria-label="Not here yet"></div>`
      }`;
  }
  const whole = data.elements.some((element) => element.whole_page);
  return html`${folio}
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
    ${data.elements.map((element, at) => part(number, at, element, choosing))}`;
}
