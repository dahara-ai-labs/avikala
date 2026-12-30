// The looks under trial, switched live: the present one ("now") and two of the
// gallery, "a" and "b". `?look=` in the address, the small switch or Shift+L chooses
// one, and the tab remembers it. The styles are of `look/*.css`, all of them under
// `:root[data-look]`, so that "now" is as it was; `?switch=off` hides the switch.

import { html, render } from "../vendor/lit-html/lit-html.js";

/** @typedef {"now" | "a" | "b"} Look */

const KEPT = "avikala-look";
/** @type {[Look, string, string][]} */
const LOOKS = [
  ["now", "Now", "The present look"],
  ["a", "A", "Gallery"],
  ["b", "B", "Gallery, our voice"],
];

const asked = new URLSearchParams(location.search);

/** @param {string | null} said @returns {Look | undefined} */
const known = (said) => LOOKS.find(([name]) => name === said)?.[0];

/** @type {Look} */
let current = known(asked.get("look")) ?? known(sessionStorage.getItem(KEPT)) ?? "now";

export const look = () => current;
/** Whether the look is one of the gallery's two. */
export const gallery = () => current !== "now";

const holder = document.createElement("div");
holder.className = "look-switch";
holder.setAttribute("role", "group");
holder.setAttribute("aria-label", "Look");

function apply() {
  if (current === "now") delete document.documentElement.dataset.look;
  else document.documentElement.dataset.look = current;
  render(
    LOOKS.map(
      ([name, words, title]) =>
        html`<button type="button" title=${title} aria-pressed=${String(name === current)}
          @click=${() => choose(name)}>${words}</button>`,
    ),
    holder,
  );
}

/** @param {Look} next */
function choose(next) {
  if (next === current) return;
  current = next;
  sessionStorage.setItem(KEPT, next);
  // An address with a look in it would bring that one back on loading again.
  const said = new URLSearchParams(location.search);
  if (said.has("look")) {
    said.set("look", next);
    history.replaceState(history.state, "", `?${said}${location.hash}`);
  }
  apply();
  dispatchEvent(new Event("look"));
}

/** The switch is there once a look was asked for; Shift+L asks for the next. */
function showSwitch() {
  sessionStorage.setItem(KEPT, current);
  if (asked.get("switch") !== "off") document.body.append(holder);
}

export function applyLook() {
  apply();
  if (known(asked.get("look")) ?? known(sessionStorage.getItem(KEPT))) showSwitch();
  addEventListener("keydown", (event) => {
    const typing = /** @type {Element | null} */ (event.target)?.closest?.(
      "input, textarea",
    );
    if (event.key !== "L" || event.metaKey || event.ctrlKey || typing) return;
    const at = LOOKS.findIndex(([name]) => name === current);
    choose(LOOKS[(at + 1) % LOOKS.length][0]);
    showSwitch();
  });
}
