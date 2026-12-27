// What every page of the design shares: light and dark.

import { h } from "./dom.js";
import { icon } from "./signs.js";

export function applyTheme(theme) {
  const kept = theme ?? sessionStorage.getItem("theme");
  if (kept) document.documentElement.dataset.theme = kept;
}

const dark = () => (document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches);

export function themeButton() {
  const button = h("button", { class: "button plain icon", type: "button" });
  const show = () => {
    const label = dark() ? "Light" : "Dark";
    button.setAttribute("aria-label", label);
    button.title = label;
    button.replaceChildren(icon(dark() ? "light" : "dark"));
  };
  button.addEventListener("click", () => {
    const next = dark() ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    sessionStorage.setItem("theme", next);
    show();
  });
  show();
  return button;
}
