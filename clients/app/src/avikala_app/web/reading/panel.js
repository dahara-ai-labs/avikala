// The parts of the document view that are about the reading: the panel below the text
// while a document is not read to its end, the few words of the masthead, and where
// its pictures go.

import { provide } from "../places.js";
import { icon } from "../signs.js";
import { marked } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { live, panel, progress, progressWords, readAt, sentWords } from "./words.js";

/** @typedef {import("../types.js").DocumentShape} DocumentShape */

/**
 * @typedef {object} Acts What a person can do with a document of the app's own.
 * @property {() => void} stop Its reading, or its wait for one.
 * @property {(finished?: DocumentShape) => void} read Read it again; with the
 *   document, where its reading came to its end.
 * @property {() => void} remove Delete everything kept of it.
 * @property {(command: string) => void} copy
 */

// Above this many pages one bar stands for them all.
const SEGMENTS = 40;

/** What is said of what a person asked for.
 * @param {string} [notice] @param {string} [doing] */
const outcome = (notice, doing) => html`
  ${doing ? html`<p class="notice" role="status">${doing}</p>` : nothing}
  ${notice ? html`<p class="notice" role="alert">${notice}</p>` : nothing}`;

/** How far the reading is. @param {DocumentShape} document */
function bar(document) {
  const { done, total } = progress(document);
  return html`<div class="bar" role="progressbar" aria-label="Pages read"
    aria-valuemin="0" aria-valuemax=${total} aria-valuenow=${done}>
    ${
      total > SEGMENTS
        ? html`<span class="done" data-share=${done / total}></span>`
        : document.pages.map((page) => html`<span data-state=${page.state}></span>`)
    }
  </div>`;
}

/**
 * The panel of a document that is not read to its end.
 *
 * @param {object} told
 * @param {DocumentShape} told.document
 * @param {string} [told.now] The name of the one being read now.
 * @param {string} [told.notice] Why what was asked for was not done.
 * @param {string} [told.doing] What was asked for and is not answered yet.
 * @param {string} told.copied The command that was just copied.
 * @param {Acts} told.acts
 */
export function readingPanel({ document, now, notice, doing, copied, acts }) {
  const said = panel(document, now);
  if (!said) return null;
  const { head, text, also, action, command } = said;
  const deletable = html`<button class="button plain" type="button"
    @click=${acts.remove}>Delete</button>`;
  return html`${live(document.state) ? bar(document) : nothing}
    <div class="head">
      <h2 class=${/\d/.test(head) ? "counted" : ""} tabindex="-1">${head}</h2>
    </div>
    <p dir="auto">${marked(text)}</p>
    ${also ? html`<p>${also}</p>` : nothing}
    ${
      command
        ? html`<div class="command"><code>${command}</code>
          <button class="button" type="button" @click=${() => acts.copy(command)}>
            ${copied === command ? "Copied" : "Copy"}
          </button></div>`
        : nothing
    }
    ${outcome(notice, doing)}
    <div class="acts">
      ${
        action === "read"
          ? html`<button class="button main" type="button" data-primary
              @click=${() => acts.read(document.kept_whole && document)}
              >Read it again</button> ${deletable}`
          : html`<button class="button" type="button" data-primary @click=${acts.stop}>
              ${icon("stop")} ${action === "stop" ? "Stop" : "Do not read it"}
            </button>`
      }
    </div>`;
}

/**
 * What can be done with a document that was read to its end.
 *
 * @param {DocumentShape} document
 * @param {Acts} acts
 * @param {string} [notice]
 * @param {string} [doing]
 */
export const finishedActs = (document, acts, notice, doing) =>
  // Quiet where nothing is left to read: a later app may read it better.
  html`<button class=${document.findings.failed ? "button" : "button plain"}
    type="button" @click=${() => acts.read(document)}>Read it again</button>
  <button class="button plain" type="button" @click=${acts.remove}>Delete</button>
  ${outcome(notice, doing)}`;

/** A menu goes once something in it was pressed, and before that is done: what then
 * takes the focus, as a question does, gives it back to the menu's button. */
export const closeMenu = {
  /** @param {Event} event */
  handleEvent(event) {
    const menu = /** @type {HTMLElement} */ (event.currentTarget);
    menu.hidePopover();
    /** @type {HTMLElement | null | undefined} */ (
      menu.parentElement?.querySelector(`[popovertarget="${menu.id}"]`)
    )?.focus({ preventScroll: true });
  },
  capture: true,
};

/**
 * What can be done with the document as a whole, behind one button above both views:
 * it is there at a mark, and on a narrow screen, where it holds the theme and the keys
 * too, for which there is no room beside it.
 *
 * @param {object} options
 * @param {DocumentShape | undefined} options.document One that was read here to its
 *   end, which can be read again or deleted.
 * @param {Acts} options.acts
 * @param {string | undefined} options.notice
 * @param {string | undefined} options.doing
 * @param {unknown} options.narrow What is in it on a narrow screen alone.
 * @param {import("../types.js").NamedLanguage | undefined} [options.named] Its
 *   language, where it can be named.
 * @param {() => void} options.name Name it.
 */
export const aboutDocument = ({ document, acts, notice, doing, narrow, named, name }) =>
  html`<div class=${document || named ? "about" : "about narrow-place"}>
    <button class="button plain icon" type="button" aria-label="More" title="More"
      popovertarget="about-document">${icon("more")}<span class="word">More</span></button>
    <div id="about-document" class="menu" popover @click=${closeMenu}>
      ${
        named
          ? html`<button class="button plain" type="button" @click=${name}>
              Language: ${named.name ?? (named.several ? "several" : "not named")}
            </button>`
          : nothing
      }
      ${
        document
          ? html`<button class="button plain" type="button"
              @click=${() => acts.read(document)}>${icon("again")} Read it again</button>
            <button class="button plain" type="button" @click=${acts.remove}
              >${icon("bin")} Delete</button>`
          : nothing
      }
      ${narrow}
    </div>
    ${document ? outcome(notice, doing) : nothing}
  </div>`;

provide("progress", (context) => {
  const { document, chosen, stop } = /**
    @type {{ document: DocumentShape, chosen: boolean, stop: () => void }} */ (context);
  const words = progressWords(document);
  if (!words) return nothing;
  // With a part chosen the panel is its own, and the reading is stopped from here.
  return html`<span class="progress">${words}</span>
    ${
      chosen && live(document.state)
        ? html`<button class="button plain" type="button" @click=${stop}>
            ${icon("stop")} Stop</button>`
        : nothing
    }`;
});

provide("remote", (context) => {
  const { document, engine } = /** @type {{ document: DocumentShape,
    engine: { host: string, on_this_computer: boolean } | undefined }} */ (context);
  const { goes, went } = sentWords(document, engine);
  const named = (/** @type {string} */ host) =>
    html`<strong dir="auto">${marked(host)}</strong>`;
  // Said all the time while its regions can be sent.
  if (goes) {
    const before = went ? html`; before, they went to ${named(went)}` : nothing;
    // Beside one that is not being read, they are sent only if it is read again.
    const words = live(document.state)
      ? "Pictures of its parts go to"
      : "If it is read again, pictures of its parts go to";
    return html`<p class="sent">${words} ${named(goes)}${before}</p>`;
  }
  if (went)
    return html`<p class="sent">Pictures of its parts went to ${named(went)}</p>`;
  // An engine that the app did not start, said once.
  const at = readAt(document);
  return at
    ? html`<p class="read-at quiet">Read by the engine at ${named(at)}</p>`
    : nothing;
});
