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

/** @param {() => void} redraw Draws the button again, once switched. */
export function themeButton(redraw) {
  const label = isDark() ? "Light" : "Dark";
  const switchTheme = () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    sessionStorage.setItem(THEME, next);
    redraw();
  };
  return html`<button class="button plain icon" type="button" aria-label=${label}
    title=${label} @click=${switchTheme}>${icon(isDark() ? "light" : "dark")}</button>`;
}
