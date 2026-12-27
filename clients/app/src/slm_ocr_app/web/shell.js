// The frame of the app: the masthead with the engine's state and the theme, and the
// page when no document is open. Text is only ever set as text: lit-html writes
// every value so (C310).

import { askState, takeKey } from "./api.js";
import { askAgainIn, headline, screen } from "./state.js";
import { html, nothing, render, svg } from "./vendor/lit-html/lit-html.js";

/** @typedef {import("./state.js").Known} Known */
/** @typedef {import("./state.js").Cover} Cover */

const THEME = "slm-ocr-theme";
const darkSystem = matchMedia("(prefers-color-scheme: dark)");

/** @type {Known} */
let known = { kind: "asking" };
let key = takeKey(location, history, sessionStorage);
let copied = false;
/** @type {ReturnType<typeof setTimeout> | undefined} */
let again;
// The number of the last time it asked, so that an older answer is let go.
let asked = 0;

function isDark() {
  const chosen = document.documentElement.dataset.theme;
  return chosen ? chosen === "dark" : darkSystem.matches;
}

function switchTheme() {
  const next = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  sessionStorage.setItem(THEME, next);
  draw();
}

/** @param {string} d */
const line = (d) =>
  svg`<path d=${d} fill="none" stroke="currentColor" stroke-width="1.6"
    stroke-linecap="round" stroke-linejoin="round" />`;

const SIGNS = {
  here: line("M3 8.5l3.2 3.2L13 4.8"),
  none: line("M3.5 8h9"),
  dark: line("M13.5 9.6A5.9 5.9 0 0 1 6.4 2.5a5.9 5.9 0 1 0 7.1 7.1z"),
  light: svg`<circle cx="8" cy="8" r="3" fill="none" stroke="currentColor"
      stroke-width="1.6" />${line(
        "M8 1.2v1.4M8 13.4v1.4M1.2 8h1.4M13.4 8h1.4M3.2 3.2l1 1M11.8 11.8l1 1M12.8 3.2l-1 1M4.2 11.8l-1 1",
      )}`,
};

/** @param {keyof typeof SIGNS} name */
const icon = (name) =>
  html`<svg class="icon" viewBox="0 0 16 16" aria-hidden="true">${SIGNS[name]}</svg>`;

function themeButton() {
  const label = isDark() ? "Light" : "Dark";
  return html`<button class="button plain icon" type="button" aria-label=${label}
    title=${label} @click=${switchTheme}>${icon(isDark() ? "light" : "dark")}</button>`;
}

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

/** @param {Cover} cover */
function coverPage(cover) {
  const { command, note } = cover;
  return html`<main class="cover">
    ${heading(cover.title)}
    <p class="lead">${cover.lead}</p>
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

function draw() {
  const { status, remote, cover } = screen(known);
  render(
    html`<div class="home">
      <header class="masthead">
        <p class="engine" role="status">
          ${status ? html`${icon(status.sign)}<span>${status.words}</span>` : nothing}
        </p>
        <div class="rest">${themeButton()}</div>
        ${remote ? html`<p class="remote">${remote}</p>` : nothing}
      </header>
      ${cover ? coverPage(cover) : html`<main class="cover"></main>`}
    </div>`,
    document.body,
  );
}

async function refresh() {
  clearTimeout(again);
  const number = ++asked;
  const found = await askState(key, fetch.bind(window));
  if (number !== asked) return;
  known = found;
  draw();
  const wait = askAgainIn(known);
  if (wait !== null) again = setTimeout(refresh, wait);
}

const chosen = sessionStorage.getItem(THEME);
if (chosen) document.documentElement.dataset.theme = chosen;
darkSystem.addEventListener("change", draw);
// The address of another start, opened in this tab, changes only the fragment.
addEventListener("hashchange", () => {
  key = takeKey(location, history, sessionStorage);
  refresh();
});
draw();
refresh();
