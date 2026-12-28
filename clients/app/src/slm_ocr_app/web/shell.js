// The frame of the app: which of its views is shown. The home page says what the app
// knows of the engine and holds the documents; `#doc=` in the address opens one. Text
// is only ever set as text: lit-html writes every value so (C310).

import { askState, takeKey } from "./api.js";
import { openHome } from "./home.js";
import { askAgainIn, screen } from "./state.js";
import { applyTheme, darkSystem } from "./theme.js";
import { openViewer } from "./viewer.js";

/** @typedef {import("./state.js").Known} Known */

/** @type {Known} */
let known = { kind: "asking" };
let key = takeKey(location, history, sessionStorage);
/** @type {ReturnType<typeof setTimeout> | undefined} */
let again;
// The number of the last time it asked, so that an older answer is let go.
let asked = 0;

const container = document.createElement("div");
container.className = "view";
document.body.append(container);
const send = fetch.bind(window);

/** @type {ReturnType<typeof openHome> | undefined} */
let home;
/** @type {(() => void) | undefined} */
let leave;

const wanted = () => new URLSearchParams(location.hash.slice(1)).get("doc");

async function refresh() {
  clearTimeout(again);
  const number = ++asked;
  const found = await askState(key, send);
  if (number !== asked) return;
  known = found;
  home?.show(screen(known));
  const wait = askAgainIn(known);
  if (wait !== null) again = setTimeout(refresh, wait);
}

function leaveAll() {
  asked += 1;
  clearTimeout(again);
  home?.close();
  home = undefined;
  leave?.();
  leave = undefined;
}

/** Show the view the address names. */
function route() {
  leaveAll();
  const id = wanted();
  if (id && key) {
    leave = openViewer({ container, id, key, send, noKey: showNoKey });
    return;
  }
  home = openHome({ container, key, send });
  home.show(screen(known));
  refresh();
}

function showNoKey() {
  leaveAll();
  known = { kind: "no_key" };
  home = openHome({ container, key: null, send });
  home.show(screen(known));
}

applyTheme();
darkSystem.addEventListener("change", () => home?.show(screen(known)));
// The address of another start, opened in this tab, changes only the fragment.
addEventListener("hashchange", () => {
  key = takeKey(location, history, sessionStorage);
  known = { kind: "asking" };
  route();
});
route();
