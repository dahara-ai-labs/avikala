// Naming the language of a document (#388): the list it is chosen from, the quiet
// line that says which is named, and the question asked where the text is in two
// kinds of letters.

import { icon } from "../signs.js";
import { html, nothing, render } from "../vendor/lit-html/lit-html.js";
import { found, ordered } from "./model.js";

/** @typedef {import("./model.js").Entry} Entry */
/** @typedef {import("./model.js").Chosen} Chosen */
/** @typedef {import("../types.js").NamedLanguage} NamedLanguage */
/** @typedef {import("../types.js").Question} Question */

const NOT_NAMED = "Not named";
const SEVERAL = "More than one language";

/** A language by its own name and its English one. @param {{ code?: string,
 *   name?: string, own?: string | string[] }} language */
export function nameOf({ code, name, own }) {
  const first = Array.isArray(own) ? own[0] : own;
  return first
    ? html`<bdi class="own" lang=${code ?? nothing}>${first}</bdi>
        <span class="english">${name}</span>`
    : html`<span class="english">${name}</span>`;
}

/**
 * The list, opened over the page. Resolves to what was chosen, or `null` where it
 * was closed without a choice.
 *
 * @param {object} options
 * @param {Entry[]} options.languages
 * @param {Chosen} [options.current]
 * @param {string} [options.last] The one chosen last.
 * @param {string[]} [options.offered] Those that the text's letters allow.
 * @param {string} options.text What the choice is of.
 * @param {AbortSignal} [options.signal] The view that asked is left: the list goes.
 * @returns {Promise<Chosen | null>}
 */
export function chooseLanguage({ languages, current, last, offered, text, signal }) {
  if (signal?.aborted || document.querySelector("dialog.languages"))
    return Promise.resolve(null);
  const list = ordered(languages, last, offered);
  const dialog = document.createElement("dialog");
  dialog.className = "languages";
  dialog.setAttribute("aria-labelledby", "languages-head");
  let typed = "";
  /** @type {Chosen | null} */
  let chosen = null;

  const choose = (/** @type {Chosen} */ what) => {
    chosen = what;
    dialog.close();
  };

  /** Whether it is the one that is named now. @param {Chosen} what */
  const is = (what) =>
    current !== undefined &&
    what.language === current.language &&
    what.several === current.several;

  /** @param {Chosen} what @param {unknown} words @param {string} [note] */
  const choice = (what, words, note) =>
    html`<li><button type="button" aria-current=${is(what) ? "true" : nothing}
      @click=${() => choose(what)}><span class="names">${words}</span>${
        note ? html`<span class="note">${note}</span>` : nothing
      }${is(what) ? icon("check") : nothing}</button></li>`;

  function draw() {
    const matches = found(list, typed);
    // What stands above and below them is found by its own words too.
    const also = (/** @type {string} */ words) =>
      !typed.trim() || words.toLowerCase().startsWith(typed.trim().toLowerCase());
    const count = matches.length;
    render(
      html`<header>
          <h2 id="languages-head">Language</h2>
          <button class="button plain icon" type="button" aria-label="Close"
            @click=${() => dialog.close()}>${icon("close")}</button>
        </header>
        <p class="quiet">${text}</p>
        <input type="search" autofocus aria-label="Search for a language"
          placeholder="Search by name or code" autocomplete="off" spellcheck="false"
          dir="auto" .value=${typed}
          @input=${(/** @type {Event} */ event) => {
            typed = /** @type {HTMLInputElement} */ (event.target).value;
            draw();
          }} />
        <p class="away" role="status">${
          typed.trim() ? `${count} ${count === 1 ? "language" : "languages"}` : ""
        }</p>
        <ul role="list">
          ${also(NOT_NAMED) ? choice({}, NOT_NAMED) : nothing}
          ${matches.map((one) =>
            choice(
              { language: one.code },
              nameOf(one),
              one.note ? "Cannot be read well yet." : undefined,
            ),
          )}
          ${also(SEVERAL) ? choice({ several: true }, SEVERAL) : nothing}
        </ul>
        ${
          count || also(NOT_NAMED) || also(SEVERAL)
            ? nothing
            : html`<p class="quiet none">No language of the list is called so.</p>`
        }`,
      dialog,
    );
  }

  const buttons = () =>
    /** @type {HTMLButtonElement[]} */ ([...dialog.querySelectorAll("li button")]);

  dialog.addEventListener("keydown", (event) => {
    const { key } = event;
    const searching = /** @type {Element} */ (event.target).matches("input");
    // A search field takes Escape to empty itself in some browsers: here it
    // closes, as everywhere.
    if (key === "Escape") {
      event.preventDefault();
      dialog.close();
      return;
    }
    if (key === "Enter" && searching) {
      event.preventDefault();
      if (typed.trim()) buttons()[0]?.click();
      return;
    }
    if (key !== "ArrowDown" && key !== "ArrowUp") return;
    const all = buttons();
    const at = all.indexOf(/** @type {HTMLButtonElement} */ (event.target));
    if (at < 0 && !(searching && key === "ArrowDown")) return;
    event.preventDefault();
    const next = all[at + (key === "ArrowDown" ? 1 : -1)];
    if (next) next.focus();
    else if (at === 0) dialog.querySelector("input")?.focus();
  });

  draw();
  document.body.append(dialog);
  dialog.showModal();
  const leave = () => dialog.close();
  signal?.addEventListener("abort", leave);
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      signal?.removeEventListener("abort", leave);
      dialog.remove();
      resolve(chosen);
    });
  });
}

/** What is named, in words. @param {NamedLanguage} line */
const named = (line) => {
  if (line.several) return SEVERAL.toLowerCase();
  return line.code ? nameOf(line) : "not named";
};

/**
 * The quiet line that says which language is named, with the way to change it.
 *
 * @param {NamedLanguage} line
 * @param {() => void} change
 */
export function languageLine(line, change) {
  return html`<div class="language-line">
    <p><span>Language: ${named(line)}${
      line.waiting ? ", once your change is saved" : ""
    }</span>
      <button class="link" type="button" aria-label="Change the language"
        @click=${change}>Change</button></p>
    ${
      line.latin
        ? html`<p class="note">The language you chose before was not used, as nearly
          all of this is in Latin letters.</p>`
        : nothing
    }
    ${line.note ? html`<p class="note">${line.note}</p>` : nothing}
  </div>`;
}

/** @param {string[]} words */
const andLast = (words) =>
  words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words.at(-1)}` : words[0];

/** @param {number} count */
const kinds = (count) => (count === 2 ? "two" : count === 3 ? "three" : "several");

/**
 * The question, where the text is in two kinds of letters and no language is
 * named: one line, which takes no focus.
 *
 * @param {object} options
 * @param {Question} options.asks
 * @param {Entry[]} options.languages
 * @param {(chosen: Chosen) => void} options.choose
 * @param {() => void} options.other Open the list.
 */
export function question({ asks, languages, choose, other }) {
  const likely = asks.likely.flatMap(
    (code) => languages.find((one) => one.code === code) ?? [],
  );
  return html`<div class="asks" role="status">
    <div class="answers">
    <p>The text is in ${kinds(asks.scripts.length)} kinds of letters,
      ${andLast(asks.scripts)}. Which language is the document in?</p>
    ${likely.map(
      (one) => html`<button class="button" type="button"
        @click=${() => choose({ language: one.code })}>${nameOf(one)}</button>`,
    )}
    <button class="button plain" type="button" @click=${other}>Another…</button>
    <button class="button plain" type="button" @click=${() => choose({ several: true })}>
      ${SEVERAL}</button>
    </div>
    <button class="button plain icon" type="button" aria-label="Close the question"
      @click=${() => choose({})}>${icon("close")}</button>
  </div>`;
}
