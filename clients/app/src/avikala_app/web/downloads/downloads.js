// Taking a document away (14.9): one button in the masthead, and the screen it
// opens. What the files will not hold, and what is still open in them, is said
// there first, in the words the files say it in; then the files, each with its
// button. A file is fetched with the key and saved from memory, so that the
// address holds no key.

import { provide } from "../places.js";
import { icon, sign } from "../signs.js";
import { marked } from "../text/marked.js";
import { html, nothing, render } from "../vendor/lit-html/lit-html.js";
import { keepFailure, takeFailure } from "./failed.js";
import { addressOf, formats, leftOut, nameOf, offerable } from "./model.js";
import { NotPrinted } from "./paper.js";

/** @typedef {import("../types.js").Offer} Offer */
/** @typedef {import("../types.js").Line} Line */
/** @typedef {import("./model.js").Kind} Kind */
/** @typedef {import("./model.js").File} File */
/** @typedef {import("./model.js").Format} Format */
/** @typedef {import("../marks/desk.js").Desk} Desk */

// How long a file that was handed to the browser is held, which it may read
// after the click has returned.
const HELD = 60_000;

/** @param {Response} answer */
export async function refusal(answer) {
  if (answer.status === 401)
    return "The app was started again, and this page's key is from before.";
  const said = await answer.json().catch(() => ({}));
  return typeof said.error === "string" ? said.error : "It could not be made.";
}

export const SILENT = "The app does not answer.";
const DELETED = "It was deleted in another window.";

/**
 * Why a file of a document, or what there is of them, was refused: that the
 * document is not there may be that it was deleted, which the list of documents
 * says.
 *
 * @param {Response} answer @param {string} id @param {typeof fetch} send
 * @param {RequestInit} asking
 */
export async function whyRefused(answer, id, send, asking) {
  if (answer.status !== 404) return refusal(answer);
  const listed = await send("/api/documents", asking)
    .then((found) => found.json())
    .catch(() => ({}));
  return listed.deleted?.includes(id) ? DELETED : refusal(answer);
}

// Two presses closer than this are one, in milliseconds.
const DOUBLE = 500;
// Why printing was given up: by a press of the button.
const STOPPED = "stopped";

/** One line of what is said of a file. @param {Line} line */
export const said = ({ kind, text }) =>
  html`<li>${kind === "none" ? html`<span class="sign"></span>` : sign(kind)}<span
    dir="auto">${marked(text)}</span></li>`;

/**
 * The lines with no sign, which say what kind of file it is, stand as one.
 *
 * @param {Line[]} lines
 * @returns {Line[]}
 */
function together(lines) {
  const plain = lines.filter((line) => line.kind === "none").map((line) => line.text);
  if (plain.length < 2) return lines;
  const one = { kind: /** @type {const} */ ("none"), text: plain.join(" ") };
  return [one, ...lines.filter((line) => line.kind !== "none")];
}

/**
 * Open the screen of a document's files.
 *
 * @param {object} options
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {string} options.id
 * @param {string} options.name The document's, as it is shown.
 * @param {() => boolean} options.unsaved Whether a change on screen is not saved.
 * @param {ReturnType<typeof import("./paper.js").paper>["print"]} options.print
 *   Bring all of the document and open the browser's print window.
 * @param {AbortSignal} options.left Aborted as the document is left.
 */
export function openDownloads({ key, send, id, name, unsaved, print, left }) {
  const opener = /** @type {HTMLElement | null} */ (document.activeElement);
  const dialog = document.createElement("dialog");
  dialog.className = "take";
  dialog.setAttribute("aria-labelledby", "take-head");
  /** @type {Offer | undefined} */
  let offer;
  let asRead = false;
  /** Why the screen could not be filled. @type {string} */
  let trouble = "";
  /** The file that could not be had, and why.
   * @type {{ kind: Kind, words: string } | undefined} */
  let failed = takeFailure(id);
  /** @type {Kind | undefined} The file that is being made. */
  let making;
  let saved = "";
  /** What the saved file leaves out. */
  let short = "";
  /** While a PDF is made ready: what stops it. @type {AbortController | undefined} */
  let printing;
  /** How far it is. */
  let got = "";

  const asking = () => ({
    headers: { Authorization: `Bearer ${key}` },
    cache: /** @type {const} */ ("no-store"),
    referrerPolicy: /** @type {const} */ ("no-referrer"),
  });

  async function load() {
    try {
      const how = { asRead: false, unsaved: unsaved() };
      const answer = await send(addressOf(id, undefined, how), asking());
      if (answer.ok) offer = await answer.json();
      else trouble = await whyRefused(answer, id, send, asking());
    } catch {
      trouble = SILENT;
    }
    draw();
  }

  /** @param {File} kind */
  async function take(kind) {
    if (making) return;
    making = kind;
    failed = undefined;
    saved = "";
    short = "";
    draw();
    let words = "";
    try {
      const address = addressOf(id, kind, { asRead, unsaved: unsaved() });
      const answer = await send(address, asking());
      if (!answer.ok) words = await whyRefused(answer, id, send, asking());
      else {
        const file = nameOf(answer.headers.get("content-disposition"), kind);
        keep(await answer.blob(), file);
        saved = file;
        short = leftOut(answer.headers.get("avikala-pictures"));
      }
    } catch {
      words = SILENT;
    }
    making = undefined;
    if (words) failed = { kind, words };
    // Closed while it was made: what could not be made is still to be said, on
    // the page, as the screen is not to open over what one has gone on to.
    if (words && !dialog.open) keepFailure(id, { name, kind, words });
    draw();
    // Where the button was, which on a small screen may be far down.
    dialog.querySelector("li .trouble")?.scrollIntoView({ block: "nearest" });
  }

  /** What stands on paper is what stands on the screen, so it says what the
   * files with the changes say, as they would now. */
  async function lines() {
    const how = { asRead: false, unsaved: unsaved(), paper: true };
    const answer = await send(addressOf(id, undefined, how), asking());
    if (!answer.ok) return whyRefused(answer, id, send, asking());
    return /** @type {Offer} */ (await answer.json());
  }

  // When the print button was last pressed.
  let pressed = Number.NEGATIVE_INFINITY;

  /** Bring all of the document and open the print window; a press while it is
   * brought stops it. */
  async function toPaper() {
    // A double click is one press.
    if (performance.now() - pressed < DOUBLE) return;
    pressed = performance.now();
    if (printing) return printing.abort(STOPPED);
    if (making) return;
    const stop = new AbortController();
    printing = stop;
    making = "pdf";
    failed = undefined;
    saved = "";
    short = "";
    got = "Looking at what it holds…";
    draw();
    let words = "";
    /** What is said of the files now, or why that cannot be had. */
    const look = async () => {
      const found = await lines();
      if (typeof found === "string")
        throw new NotPrinted(`${found.replace(/\.$/, "")}, so nothing was printed.`);
      return found;
    };
    try {
      await print({
        signal: stop.signal,
        told: (far) => {
          got = far;
          draw();
        },
        look,
        name,
      });
    } catch (error) {
      if (stop.signal.reason === STOPPED) words = "Nothing was printed.";
      else if (!stop.signal.aborted)
        words =
          error instanceof NotPrinted
            ? error.message
            : "It could not be made ready for printing, so nothing was printed.";
    }
    printing = undefined;
    making = undefined;
    got = "";
    if (words) failed = { kind: "pdf", words };
    draw();
    dialog.querySelector("li .trouble")?.scrollIntoView({ block: "nearest" });
  }

  /** Hand a file to the browser to save. @param {Blob} content @param {string} file */
  function keep(content, file) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(content);
    link.download = file;
    link.hidden = true;
    // Of the page, not of the screen, which may have been closed meanwhile.
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), HELD);
  }

  /** @param {File} kind @param {string} words @param {string} of */
  const button = (kind, words, of, look = "button") =>
    html`<button class=${look} type="button" data-kind-of=${kind}
      aria-disabled=${making ? "true" : nothing} @click=${() => take(kind)}>
      ${making === kind ? "Making it…" : words}<span class="away"> ${of}</span></button>`;

  /** @param {Format} one */
  const row = (one) => html`<li data-format=${one.kind}>
    <div class="said">
      <h4>${one.name}</h4>
      <p>${one.words}</p>
    </div>
    <div class="ways">
      ${
        one.press === null
          ? nothing
          : one.kind === "pdf"
            ? html`<button class="button main" type="button" data-kind-of="pdf"
              aria-disabled=${making && !printing ? "true" : nothing} @click=${toPaper}>
              ${printing ? "Stop" : one.press}<span class="away">
              ${printing ? "getting the PDF ready" : "to PDF"}</span></button>`
            : button(one.kind, "Download", one.name, "button main")
      }
      ${one.second ? button(one.second.kind, one.second.words, one.second.of) : nothing}
    </div>
    ${
      one.kind === "pdf" && printing
        ? html`<p class="getting"><span aria-hidden="true">${got}</span><span
          class="away" role="status">Getting the pages ready for printing.</span></p>`
        : nothing
    }
    ${
      failed && (failed.kind === one.kind || failed.kind === one.second?.kind)
        ? troubled(failed.words)
        : nothing
    }
  </li>`;

  /** @param {boolean} value @param {string} words */
  const version = (value, words) =>
    html`<button type="button" aria-pressed=${String(asRead === value)}
      @click=${() => {
        asRead = value;
        saved = "";
        short = "";
        draw();
      }}>${words}</button>`;

  /** @param {string} words */
  const troubled = (words) =>
    html`<p class="trouble field" data-kind="failed" role="alert">${sign("failed")}<span
      dir="auto">${marked(words)}</span></p>`;

  /** @param {Offer} found */
  function contents(found) {
    const lines = together(asRead ? found.read : found.changed);
    return html`${
      found.changes
        ? html`<div class="switch version" role="group" aria-label="Which to take">
          ${version(false, "With your changes")} ${version(true, "As read")}
        </div>`
        : nothing
    }
      <section class="before">
        <h3>Before you take it</h3>
        <ul>${lines.map(said)}</ul>
      </section>
      ${formats(found, asRead).map(
        (
          group,
          at,
        ) => html`<section class="group" aria-labelledby=${`take-group-${at}`}>
          <h3 id=${`take-group-${at}`}>${group.name}</h3>
          <ul class="formats">${group.rows.map(row)}</ul>
        </section>`,
      )}
      ${found.tables ? nothing : html`<p class="quiet">No table was read, so there is no Excel or CSV file.</p>`}
      ${[found.pictures_note, found.no_pictures].map((words) =>
        words ? html`<p class="quiet">${words}</p>` : nothing,
      )}
      ${[
        ["Word file and no web page", found.no_document],
        ["Excel file", found.no_excel],
        ["CSV file", found.no_csv],
      ].map(([file, why]) =>
        why ? html`<p class="quiet">There is no ${file}: ${why}.</p>` : nothing,
      )}`;
  }

  function draw() {
    render(
      html`<header>
          <h2 id="take-head">Take it with you.</h2>
          <button class="button plain icon close" type="button" aria-label="Close"
            @click=${() => dialog.close()}>${icon("close")}</button>
        </header>
        <p class="of quiet" dir="auto">${marked(name)}</p>
        ${trouble ? troubled(trouble) : nothing}
        ${
          offer
            ? contents(offer)
            : trouble
              ? nothing
              : html`<p class="quiet">Looking at what it holds…</p>`
        }
        <p class="saved" role="status">${
          saved
            ? html`Downloaded <bdi>${marked(saved)}</bdi>.${short ? ` ${short}` : nothing}`
            : nothing
        }</p>`,
      dialog,
    );
  }

  draw();
  document.body.append(dialog);
  dialog.showModal();
  // Of the document's: it does not stay over another page, as after going back.
  const leave = () => dialog.close();
  // Closed while the pages are on their way, nothing is printed.
  dialog.addEventListener("close", () => printing?.abort());
  left.addEventListener("abort", leave);
  dialog.addEventListener("close", () => {
    left.removeEventListener("abort", leave);
    dialog.remove();
    // What opened it may have been drawn anew.
    const back = opener?.isConnected
      ? opener
      : /** @type {HTMLElement | null} */ (document.querySelector(".take-button"));
    back?.focus();
  });
  void load();
}

provide("downloads", (context, desk) => {
  const opened = /** @type {import("../types.js").DocumentShape} */ (context);
  const given = /** @type {Desk} */ (desk);
  if (!offerable(opened)) return nothing;
  return html`<button class="button plain take-button" type="button"
    aria-label="Download" title="Download" aria-haspopup="dialog"
    @click=${given.download}>${icon("download")}<span class="long">Download</span></button>`;
});
