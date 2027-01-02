// Nothing opened yet: where a document is dropped or chosen, what the app says of the
// engine, and the documents it holds, each with its first page.

import {
  act,
  appCommand,
  ask,
  documentPath,
  fetchPicture,
  forgets,
  NOT_TO_BE_SAVED,
  sameAgain,
} from "./api.js";
import { wentNotes } from "./corrections/gone.js";
import {
  answered,
  forget,
  forgetDeleted,
  notKept,
  notSaved,
  onNotSaved,
  ordering,
  stillThere,
  unanswered,
} from "./corrections/held.js";
import { failureNotes, onFailure } from "./downloads/failed.js";
import { chooseLanguage, languageLine } from "./language/language.js";
import { lineOf } from "./language/model.js";
import { pictureStore } from "./page/pictures.js";
import { confirmDelete, confirmDeleteAll, whyNot } from "./reading/acts.js";
import { live, NOT_YET } from "./reading/words.js";
import { icon, sign } from "./signs.js";
import { BREAK, headline, listedWords, refusal } from "./state.js";
import { marked } from "./text/marked.js";
import { themeButton } from "./theme.js";
import { html, nothing, render } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./types.js").Listed} Listed */
/** @typedef {{ documents: Listed[], deleted?: string[] }} Documents */
/** @typedef {import("./state.js").Screen} Screen */
/** @typedef {import("./state.js").Cover} Cover */
/** @typedef {import("./reading/intake.js").Taking} Taking */

// How often the list is asked for while something on it may change.
// The widths that the documents' pictures are asked for in: a few, as the app draws each.
const STEP = 80;
const AGAIN = 1000;
// What is said of the samples.
const OURS = "Our own documents, with what a reader might have read written by hand.";
const TAKEN = ".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg";

// The headline comes into focus, out of cuts of its face that break up less and less:
// once, as the app opens, and in clean letters after that (shell.css).
let focused = false;

/** Have the headline come into focus, once its cuts are there to be shown. */
async function focusOnce() {
  if (focused || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  focused = true;
  const root = document.documentElement;
  const cuts = ["70", "50", "35"].map((cut) =>
    document.fonts.load(`1em "Redaction ${cut}"`),
  );
  await Promise.race([
    Promise.all(cuts),
    new Promise((resolve) => setTimeout(resolve, 400)),
  ]);
  root.dataset.focusing = "";
  setTimeout(() => delete root.dataset.focusing, 1500);
}

/** @param {string[][]} title */
const heading = (title) =>
  html`<h1 aria-label=${headline(title)}>${title.map(
    (parts, at) =>
      html`${at > 0 ? html`<br />` : nothing}${parts.map((part) =>
        part === BREAK
          ? html`<br class="narrow" />`
          : html`<span aria-hidden="true">${part}</span>`,
      )}`,
  )}</h1>`;

// The kinds of marks that are shown by their signs on the list, the first of them
// the most pressing.
const SHOWN = /** @type {const} */ (["failed", "does_not_add_up", "doubtful"]);

/** The signs of what a document holds, before the words that say it.
 * @param {Listed} listed */
function kinds({ findings, corrected, state }) {
  const found = SHOWN.filter(
    (kind) => findings[kind] > 0 || (kind === "failed" && state === "failed"),
  );
  const all = [...found, ...(corrected?.changed ? ["corrected"] : [])];
  if (!all.length) return nothing;
  return html`<span class="kinds">${all.map((kind) =>
    sign(/** @type {Parameters<typeof sign>[0]} */ (kind)),
  )}</span>`;
}

/**
 * The home page. `show` draws it anew, `taking` says what is being given to the
 * app, `close` leaves it.
 *
 * @param {object} options
 * @param {HTMLElement} options.container
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {(files: File[]) => void} options.give
 * @param {Taking} options.given What is being given, as the page opens.
 * @param {ReturnType<typeof import("./language/chosen.js").chosenLanguage>}
 *   options.language The one chosen where documents are given.
 */
export function openHome({ container, key, send, give, given, language }) {
  /** @type {Screen} */
  let screen = { status: null, remote: null, cover: null };
  /** @type {Listed[]} */
  let documents = [];
  // Whether the documents have been listed, so that one can be said to be missing.
  let known = false;
  let intake = given;
  let copied = false;
  let closed = false;
  // What was asked of this page goes with it.
  const leaving = new AbortController();
  // Whether the app did not answer when the documents were last asked for.
  let silent = false;
  // Also what came while another page was shown.
  let notice = given.notice;
  if (notice) given.seen = true;
  // The deletes that are not answered yet.
  let deleting = 0;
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

  /** @param {Event} event */
  function chosen(event) {
    const input = /** @type {HTMLInputElement} */ (event.target);
    const files = [...(input.files ?? [])];
    // The same file can be chosen again.
    input.value = "";
    if (files.length) give(files);
  }

  const choose = () =>
    /** @type {HTMLInputElement} */ (container.querySelector("#file")).click();

  async function chooseTheirs() {
    if (!(await language.load()) || closed) return;
    const { languages, last } = language;
    const chosen = await chooseLanguage({
      languages,
      current: last ?? {},
      last: last?.language,
      signal: leaving.signal,
      text: "Which language are your documents in? Parts that come back in other letters are then marked. It does not change how well they are read.",
    });
    if (!chosen) return;
    await language.pick(chosen);
    draw();
  }

  /** @param {string} words */
  const chooseButton = (words) =>
    html`<button class="button main" type="button" @click=${choose}>${words}</button>`;

  /** @param {Cover} cover */
  function coverPage({ title, lead, command, note, choose: chooses }) {
    return html`<main class=${chooses ? "cover takes" : "cover"}>
      ${heading(title)}
      ${lead ? html`<p class="lead">${lead}</p>` : nothing}
      ${
        chooses
          ? html`<div class="how">${chooseButton("Choose a file")}<p>${note}</p>
            ${languageLine(lineOf(language.last, language.languages), chooseTheirs)}</div>`
          : nothing
      }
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
  /** The page while files are given, and where one was not taken. */
  function takenPage() {
    if (intake.name !== null) {
      return html`<main class="cover takes">
        <h1>Opening.</h1>
        <p class="lead" role="status" dir="auto">Taking in <bdi>${marked(intake.name)}</bdi>.</p>
      </main>`;
    }
    const [first, ...more] = intake.refused;
    if (!first) return null;
    const { title, lead } = refusal(first.name, first.error);
    return html`<main class="cover refused field" data-kind="failed">
      <div class="said" role="alert">
        <h1 dir="auto">${marked(title)}</h1>
        <p class="lead" dir="auto">${marked(lead)}</p>
        ${more.map(({ name, error }) => {
          const said = refusal(name, error);
          return html`<p class="lead" dir="auto">${marked(said.title)}. ${marked(said.lead)}</p>`;
        })}
      </div>
      <div class="how">${chooseButton("Choose another file")}</div>
    </main>`;
  }

  /** @param {Listed} listed */
  async function remove(listed) {
    if (!(await confirmDelete(listed.name))) return;
    ordering([listed.id]);
    deleting += 1;
    draw();
    const found = await act(key, send, "DELETE", documentPath(listed.id));
    deleting -= 1;
    // Deleted on the person's word: what was not saved of it goes unsaid.
    if (found.kind === "ok" || found.kind === "missing") forget(listed.id);
    if (found.kind === "gone") unanswered([listed.id]);
    else answered([listed.id]);
    notice = whyNot(found);
    list();
  }

  async function removeAll() {
    if (!(await confirmDeleteAll())) return;
    const all = documents.map((one) => one.id);
    ordering(all);
    deleting += 1;
    draw();
    const found = await act(key, send, "DELETE", "/api/documents");
    deleting -= 1;
    if (found.kind === "gone") unanswered(all);
    else {
      // Where another app holds one, the others are gone: the list says which.
      const left = found.kind === "ok" ? [] : await stillListed();
      if (left) for (const id of all) if (!left.includes(id)) forget(id);
      answered(all);
    }
    notice = whyNot(found);
    list();
  }

  /** The IDs of the documents that the app has now; `null` where it does not say. */
  async function stillListed() {
    const found = /** @type {Awaited<ReturnType<typeof ask<Documents>>>} */ (
      await ask(key, send, "/api/documents")
    );
    return found.kind === "ok" ? found.value.documents.map((one) => one.id) : null;
  }

  /** @param {Listed} listed @param {boolean} large Whether it is the one that lies
   * beside the headline. */
  function entry(listed, large) {
    const about = [
      listed.pages ? `${listed.pages} ${listed.pages === 1 ? "page" : "pages"}` : "",
      listed.read_by?.shape === "single-stage" ? "read whole" : "",
    ].filter(Boolean);
    const sample = listed.source === "recording";
    return html`<li class=${large ? "next" : ""}>
      <a href=${`#doc=${encodeURIComponent(listed.id)}`}>
        <span class="front"><img alt="" data-document=${listed.id} hidden /></span>
        <span class="what">
          <strong dir="auto">${marked(listed.name)}</strong>
          <span class="quiet">${about.join(", ")}</span>
          <span class="state">${kinds(listed)}${listedWords({
            ...listed,
            unsaved: behind.has(listed.id),
          })}</span>
          ${large && sample ? html`<span class="button open">Open this sample</span>` : nothing}
        </span>
      </a>
      ${
        listed.source === "library"
          ? html`<button class="button plain icon bin" type="button" title="Delete"
              aria-label=${`Delete ${listed.name}`} @click=${() => remove(listed)}
              >${icon("bin")}</button>`
          : nothing
      }
    </li>`;
  }

  /** What came of deleting, and that it is being done. */
  const ofDeleting = () => html`
    ${notice ? html`<p class="notice" role="alert">${notice}</p>` : nothing}
    ${deleting ? html`<p class="notice" role="status">Deleting…</p>` : nothing}`;

  /** The person's own documents, the latest of them beside the headline. One alone
   * has their heading above it there, as the row beside it is the samples'.
   * @param {Listed[]} listed */
  function own(listed) {
    if (listed.length === 0) return nothing;
    const kept = keptNote(listed);
    return html`<section class=${listed.length === 1 ? "issues alone" : "issues"}
      aria-label="Your documents">
      <div class="about-shelf">
        <h2>Your documents</h2>
        ${kept ? html`<p class="quiet">${kept.how} ${kept.all}</p>` : nothing}
        ${ofDeleting()}
      </div>
      <ul role="list">${listed.map((one, at) => entry(one, at === 0))}</ul>
    </section>`;
  }

  /** @param {Listed[]} listed @param {boolean} first Whether the first of them lies
   * beside the headline. */
  function samples(listed, first) {
    if (listed.length === 0) return nothing;
    return html`<section class="issues" aria-label="Samples">
      <div class="about-shelf"><h2>Samples</h2><p class="quiet">${OURS}</p></div>
      <ul role="list">${listed.map((one, at) => entry(one, first && at === 0))}</ul>
    </section>`;
  }

  /** Whether the app does not answer this page, as when it has stopped or has
   * another key. */
  const gone = () => silent || (screen.status === null && screen.cover !== null);

  /** What was changed in a document and is not saved yet. */
  const unsaved = () =>
    notSaved().map(({ id, name, saving }) =>
      // One that is only not listed is not said to be deleted: it is held.
      known && !documents.some((one) => one.id === id)
        ? html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
            <p><bdi>${marked(name)}</bdi> is not there just now. What you changed in
              it and had not saved is held while this page stays open.</p>
          </div>`
        : // A save on its way is no alarm, and is said only quietly.
          saving
          ? html`<p class="saving quiet" role="status">Saving the changes to
            <bdi>${marked(name)}</bdi>…</p>`
          : html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
            <p>Changes to <bdi>${marked(name)}</bdi> are not saved${
              forgets() && gone() ? ", and cannot be" : " yet"
            }.
              <a href=${`#doc=${encodeURIComponent(id)}`}>Open it</a> to see them.</p>
          </div>`,
    );

  /** Where the app would not keep something that was changed: said here too
   * until the note in the document is closed. */
  const refused = () =>
    notKept().map((id) => {
      const name = documents.find((one) => one.id === id)?.name ?? "a document";
      return html`<div class="unsaved field" data-kind="failed" role="alert">${sign("failed")}
        <p>Not all of what you changed in <bdi>${marked(name)}</bdi> was kept.
          <a href=${`#doc=${encodeURIComponent(id)}`}>Open it</a> to see what.</p>
      </div>`;
    });

  /** While the app does not answer this page, as when it has stopped or has
   * another key: the way to save what is only in this tab. */
  const wayBack = () => {
    if (!gone() || !notSaved().length) return nothing;
    if (forgets())
      return html`<p class="silent notice" role="status">${NOT_TO_BE_SAVED}</p>`;
    return html`<p class="silent notice" role="status">What is not saved is only in
      this tab. Start the app again, if it is not running, with
      <code>${sameAgain(appCommand())}</code> and paste the address it prints into
      this tab.</p>`;
  };

  /** What is said of how long the documents are kept. @param {Listed[]} own */
  function keptNote(own) {
    if (!own.some((one) => one.source === "library")) return undefined;
    const how =
      screen.keeps === "until_stopped"
        ? "Kept in a temporary folder that is removed when the app stops."
        : "Kept where only you can read them, until you delete them.";
    return {
      how,
      all: html`<button class="link" type="button" @click=${removeAll}>Delete all</button>`,
    };
  }

  function draw() {
    if (closed) return;
    const { status, remote, cover } = screen;
    const mine = documents.filter((one) => one.source !== "recording");
    const ours = documents.filter((one) => one.source === "recording");
    const keyed = screen.cover !== null && key !== null;
    render(
      html`<div class="home">
        <header class="masthead">
          <span class="logo" role="img" aria-label="Avikala"></span>
          <p class="engine" role="status">
            ${status ? html`${icon(status.sign)}<span>${status.words}</span>` : nothing}
          </p>
          <div class="rest">${themeButton(draw)}</div>
          ${remote ? html`<p class="remote">${remote}</p>` : nothing}
          ${
            keyed
              ? html`<input class="away" id="file" type="file" multiple tabindex="-1"
                  aria-label="Choose a file" accept=${TAKEN} @change=${chosen} />`
              : nothing
          }
        </header>
        ${wentNotes(draw)}
        ${failureNotes(draw)}
        ${unsaved()}
        ${refused()}
        ${wayBack()}
        ${
          silent
            ? html`<p class="silent notice" role="status">The app does not answer.
              This page asks again.</p>`
            : nothing
        }
        <div class="spread">
          ${takenPage() ?? (cover ? coverPage(cover) : html`<main class="cover"></main>`)}
          ${own(mine)}${mine.length > 1 ? nothing : samples(ours, mine.length === 0)}
        </div>
        ${mine.length > 1 ? samples(ours, false) : nothing}
      </div>`,
      container,
    );
    pictures();
  }

  // The masthead stays over what is scrolled under it, as high as its words make it:
  // what is gone to is brought clear of it.
  const root = document.documentElement;
  const over = new ResizeObserver(([{ target }]) => {
    const { offsetHeight } = /** @type {HTMLElement} */ (target);
    root.style.setProperty("scroll-padding-top", `${offsetHeight + 12}px`);
  });

  /** What is gone to by the keyboard is brought into sight whole: Firefox leaves what
   * is there in part as it is. @param {Event} event */
  function whole(event) {
    const held = /** @type {Element} */ (event.target);
    if (held.matches(":focus-visible") && !held.closest(".masthead"))
      held.scrollIntoView({ block: "nearest" });
  }

  /** The first page of each document that has one, as large as it is shown, once it is
   * near the window: there may be hundreds. */
  function pictures() {
    for (const image of /** @type {NodeListOf<HTMLImageElement>} */ (
      container.querySelectorAll("img[data-document]")
    )) {
      const id = image.dataset.document ?? "";
      const front = /** @type {HTMLElement} */ (image.parentElement);
      const listed = documents.find((one) => one.id === id);
      // An entry's place may hold another document after one is deleted.
      if (image.dataset.shows && image.dataset.shows !== id) {
        stores.get(image.dataset.shows)?.release(image);
        delete image.dataset.shows;
        image.removeAttribute("src");
        image.hidden = true;
      }
      if (!listed?.pages) continue;
      if (!near.has(front)) {
        // Told of it when it comes near.
        coming.observe(front);
        continue;
      }
      const wide = shownWide(image, front);
      if (image.dataset.shows && Number(image.dataset.wide) >= wide) continue;
      let store = stores.get(id);
      if (!store) {
        store = pictureStore({
          load: (page, width, signal) =>
            fetchPicture(key, send, id, page, width, signal),
        });
        stores.set(id, store);
      }
      image.dataset.shows = id;
      image.dataset.wide = String(wide);
      store.show(image, { page: 1, width: wide, thumb: true }, (url) => {
        if (!url || image.dataset.shows !== id) return;
        image.src = url;
        image.hidden = false;
      });
    }
  }

  /** The entries' pictures that have been near the window. @type {WeakSet<Element>} */
  const near = new WeakSet();
  const coming = new IntersectionObserver(
    (entries) => {
      const come = entries.filter((one) => one.isIntersecting);
      for (const { target } of come) {
        near.add(target);
        coming.unobserve(target);
      }
      if (come.length) pictures();
    },
    { rootMargin: "50% 0px" },
  );

  /** How many pixels wide the picture of a page is to be, in steps: it fills its place
   * from the top, so that one that lies on its side is wider than that.
   * @param {HTMLImageElement} image @param {HTMLElement} front */
  function shownWide(image, front) {
    const { clientWidth, clientHeight } = front;
    const across = image.naturalWidth / image.naturalHeight || 0;
    const wide = Math.max(clientWidth, clientHeight * across) * devicePixelRatio;
    return Math.max(STEP, Math.ceil(wide / STEP) * STEP);
  }

  async function list() {
    clearTimeout(again);
    asked += 1;
    const turn = asked;
    const found = /** @type {Awaited<ReturnType<typeof ask<Documents>>>} */ (
      await ask(key, send, "/api/documents")
    );
    if (closed || turn !== asked) return;
    if (found.kind === "no_key") {
      documents = [];
      draw();
      return;
    }
    // What was listed stays: that the app does not answer deletes nothing.
    silent = found.kind !== "ok";
    if (found.kind !== "ok") {
      draw();
      again = setTimeout(list, AGAIN);
      return;
    }
    documents = found.value.documents;
    known = true;
    stillThere(documents.map((one) => one.id));
    // What was held of a document that was deleted goes with it.
    forgetDeleted(found.value.deleted ?? []);
    behind.clear();
    for (const { id } of notSaved()) behind.add(id);
    for (const [id, store] of stores) {
      if (documents.some((one) => one.id === id)) continue;
      store.close();
      stores.delete(id);
    }
    draw();
    // The list does not wait for checks that are still at work: it is asked for
    // again until they have said what they found.
    const unsettled = documents.some(
      (one) =>
        live(one.state) ||
        one.caution?.counting ||
        one.checks.some((check) => check.why === NOT_YET),
    );
    if (unsettled) again = setTimeout(list, AGAIN);
  }

  // A file whose screen was closed before it failed is said here too.
  const unheard = onFailure(() => draw());
  // A save that arrives later changes what the list says.
  const unwatch = onNotSaved(() => {
    for (const { id } of notSaved()) behind.add(id);
    draw();
    list();
  });
  draw();
  over.observe(/** @type {Element} */ (container.querySelector(".masthead")));
  container.addEventListener("focusin", whole);
  // Loaded, a picture may show that its page lies on its side.
  container.addEventListener("load", pictures, true);
  addEventListener("resize", pictures);
  list();
  focusOnce();
  // The names of the languages, for the line beside the button.
  if (key) language.load().then(draw);

  return {
    /** @param {Screen} next */
    show(next) {
      screen = next;
      draw();
    },
    /** @param {Taking} next */
    taking(next) {
      intake = next;
      if (next.notice) {
        notice = next.notice;
        next.seen = true;
      }
      draw();
      // One of several may have been taken in while another was refused.
      if (next.name === null && (next.refused.length || next.notice)) list();
    },
    close() {
      closed = true;
      leaving.abort();
      unheard();
      unwatch();
      clearTimeout(again);
      for (const store of stores.values()) store.close();
      over.disconnect();
      coming.disconnect();
      container.removeEventListener("focusin", whole);
      container.removeEventListener("load", pictures, true);
      removeEventListener("resize", pictures);
      root.style.removeProperty("scroll-padding-top");
      render(nothing, container);
    },
  };
}
