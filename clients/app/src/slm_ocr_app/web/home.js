// Nothing opened yet: what the app says of the engine, and the documents it holds,
// each with its first page.

import { ask, fetchPicture } from "./api.js";
import { notSaved, onNotSaved } from "./corrections/held.js";
import { pictureStore } from "./page/pictures.js";
import { icon, sign } from "./signs.js";
import { headline, listedWords } from "./state.js";
import { marked } from "./text/marked.js";
import { themeButton } from "./theme.js";
import { html, nothing, render } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./types.js").Listed} Listed */
/** @typedef {import("./state.js").Screen} Screen */
/** @typedef {import("./state.js").Cover} Cover */

const STILL_OPENING = 500;

// The headline comes into focus as it is read, from left to right: its parts are
// set in cuts of the face that break up less and less, the last one whole.
const CUTS = ["cut-70", "cut-50", "cut-35", "cut-0"];

/** @param {string[][]} title */
function heading(title) {
  let left = title.flat().length;
  const cut = () => CUTS[Math.max(0, CUTS.length - left--)];
  return html`<h1 aria-label=${headline(title)}>${title.map(
    (parts, at) =>
      html`${at > 0 ? html`<br />` : nothing}${parts.map(
        (part) => html`<span class=${cut()} aria-hidden="true">${part}</span>`,
      )}`,
  )}</h1>`;
}

/**
 * The home page. `show` draws it anew, `close` leaves it.
 *
 * @param {object} options
 * @param {HTMLElement} options.container
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 */
export function openHome({ container, key, send }) {
  /** @type {Screen} */
  let screen = { status: null, remote: null, cover: null };
  /** @type {Listed[]} */
  let documents = [];
  let copied = false;
  let closed = false;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let again;
  /** @type {Map<string, ReturnType<typeof pictureStore>>} */
  const stores = new Map();

  /** @param {string} command */
  async function copy(command) {
    try {
      await navigator.clipboard.writeText(command);
    } catch {
      return; // A browser that will not copy: the command is there to be selected.
    }
    copied = true;
    draw();
  }

  /** @param {Cover} cover */
  function coverPage({ title, lead, command, note }) {
    return html`<main class="cover">
      ${heading(title)}
      <p class="lead">${lead}</p>
      ${
        command
          ? html`<div class="how">
            <div class="command">
              <code>${command}</code>
              <button class="button" type="button" @click=${() => copy(command)}>
                ${copied ? "Copied" : "Copy"}
              </button>
            </div>
            ${note ? html`<p>${note}</p>` : nothing}
          </div>`
          : nothing
      }
    </main>`;
  }

  // The documents of which the list, as it was last given, is behind what has
  // been done here: with changes not saved, or saved since it was asked for.
  const behind = new Set(notSaved().map(({ id }) => id));
  // Which request for the list is the latest, so that an older answer is let go.
  let asked = 0;

  /** @param {Listed} listed */
  function entry(listed) {
    const about = [
      listed.pages ? `${listed.pages} ${listed.pages === 1 ? "page" : "pages"}` : "",
      listed.read_by?.shape === "single-stage" ? "read whole" : "",
    ].filter(Boolean);
    return html`<li>
      <a href=${`#doc=${encodeURIComponent(listed.id)}`}>
        <span class="front"><img alt="" data-document=${listed.id} hidden /></span>
        <span class="what">
          <strong dir="auto">${marked(listed.name)}</strong>
          <span class="quiet">${about.join(", ")}</span>
          <span class="state">${listedWords({
            ...listed,
            unsaved: behind.has(listed.id),
          })}</span>
        </span>
      </a>
    </li>`;
  }

  /** @param {string} title @param {Listed[]} listed @param {string} [note] */
  function shelf(title, listed, note) {
    if (listed.length === 0) return nothing;
    return html`<section class="issues" aria-label=${title}>
      <div>
        <h2>${title}</h2>
        ${note ? html`<p class="quiet">${note}</p>` : nothing}
      </div>
      <ul>${listed.map(entry)}</ul>
    </section>`;
  }

  /** What was changed in a document and is not saved yet. */
  const unsaved = () =>
    notSaved().map(({ id, name, saving }) =>
      // A save on its way is no alarm, and is said only quietly.
      saving
        ? html`<p class="saving quiet" role="status">Saving the changes to
            <bdi>${marked(name)}</bdi>…</p>`
        : html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
            <p>Changes to <bdi>${marked(name)}</bdi> are not saved yet.
              <a href=${`#doc=${encodeURIComponent(id)}`}>Open it</a> to see them.</p>
          </div>`,
    );

  function draw() {
    if (closed) return;
    const { status, remote, cover } = screen;
    const opened = documents.filter((one) => one.source !== "recording");
    const samples = documents.filter((one) => one.source === "recording");
    render(
      html`<div class="home">
        <header class="masthead">
          <p class="engine" role="status">
            ${status ? html`${icon(status.sign)}<span>${status.words}</span>` : nothing}
          </p>
          <div class="rest">${themeButton(draw)}</div>
          ${remote ? html`<p class="remote">${remote}</p>` : nothing}
        </header>
        ${unsaved()}
        ${cover ? coverPage(cover) : html`<main class="cover"></main>`}
        ${shelf("Your document", opened)}
        ${shelf("Samples", samples, "Our own documents, with what a reader might have read written by hand.")}
      </div>`,
      container,
    );
    pictures();
  }

  /** The first page of each document that has one. */
  function pictures() {
    for (const image of /** @type {NodeListOf<HTMLImageElement>} */ (
      container.querySelectorAll("img[data-document]")
    )) {
      const id = image.dataset.document ?? "";
      const listed = documents.find((one) => one.id === id);
      if (!listed?.pages || stores.has(id)) continue;
      const store = pictureStore({
        load: (page, width, signal) => fetchPicture(key, send, id, page, width, signal),
      });
      stores.set(id, store);
      store.show(image, { page: 1, width: 200, thumb: true }, (url) => {
        if (!url) return;
        image.src = url;
        image.hidden = false;
      });
    }
  }

  async function list() {
    clearTimeout(again);
    asked += 1;
    const turn = asked;
    const found =
      /** @type {Awaited<ReturnType<typeof ask<{ documents: Listed[] }>>>} */ (
        await ask(key, send, "/api/documents")
      );
    if (closed || turn !== asked) return;
    if (found.kind !== "ok") {
      documents = [];
      draw();
      return;
    }
    documents = found.value.documents;
    behind.clear();
    for (const { id } of notSaved()) behind.add(id);
    draw();
    if (documents.some((one) => one.state === "opening")) {
      again = setTimeout(list, STILL_OPENING);
    }
  }

  // A save that arrives later changes what the list says.
  const unwatch = onNotSaved(() => {
    for (const { id } of notSaved()) behind.add(id);
    draw();
    list();
  });
  list();

  return {
    /** @param {Screen} next */
    show(next) {
      screen = next;
      draw();
    },
    close() {
      closed = true;
      unwatch();
      clearTimeout(again);
      for (const store of stores.values()) store.close();
      render(nothing, container);
    },
  };
}
