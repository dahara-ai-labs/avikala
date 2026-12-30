// Light or dark: as the system has it, until switched, and then as switched for the
// tab.

import { icon } from "./signs.js";
import { html } from "./vendor/lit-html/lit-html.js";

const THEME = "avikala-theme";

export const darkSystem = matchMedia("(prefers-color-scheme: dark)");

export function applyTheme() {
  const chosen = sessionStorage.getItem(THEME);
  if (chosen) document.documentElement.dataset.theme = chosen;
}

function isDark() {
  const chosen = document.documentElement.dataset.theme;
  return chosen ? chosen === "dark" : darkSystem.matches;
}

/** What a press on the switch leads to. */
export const otherTheme = () => (isDark() ? "Light" : "Dark");

/** @param {() => void} redraw Draws the switch again, once pressed. */
export function switchTheme(redraw) {
  const next = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  sessionStorage.setItem(THEME, next);
  redraw();
}

/** @param {() => void} redraw */
export function themeButton(redraw) {
  const label = otherTheme();
  return html`<button class="button plain icon" type="button" aria-label=${label}
    title=${label} @click=${() => switchTheme(redraw)}>${icon(isDark() ? "light" : "dark")}</button>`;
}

/** The same as a line of a menu, for where there is no room for the button.
 * @param {() => void} redraw */
export const themeLine = (redraw) =>
  html`<button class="button plain narrow-act" type="button"
    @click=${() => switchTheme(redraw)}>${icon(isDark() ? "light" : "dark")} ${otherTheme()}</button>`;
