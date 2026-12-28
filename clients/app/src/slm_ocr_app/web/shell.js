// The frame of the app: which of its views is shown. The home page says what the app
// knows of the engine and holds the documents; `#doc=` in the address opens one. Text
// is only ever set as text: lit-html writes every value so (C310).

import { askState, takeKey } from "./api.js";
import { anyNote, notSaved } from "./corrections/held.js";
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
/** @type {ReturnType<typeof openViewer> | undefined} */
let viewer;
// The document the viewer shows.
let open = "";

/** What the address says: the document, its view and a mark of it. */
function wanted() {
  const said = new URLSearchParams(location.hash.slice(1));
  /** @type {import("./marks/desk.js").View} */
  const view = said.get("view") === "one" ? "one" : "side";
  return { id: said.get("doc"), view, at: said.get("at") };
}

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
  viewer?.leave();
  viewer = undefined;
}

/** Show the view the address names. */
function route() {
  const { id, view, at } = wanted();
  // Another view of the document that is shown keeps what was done in it.
  if (viewer && id === open) return viewer.show({ view, at });
  leaveAll();
  if (id && key) {
    open = id;
    const asked = { view, at };
    viewer = openViewer({ container, id, key, send, noKey: showNoKey, asked });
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

// Changes of a document that was left and could not be saved are asked about too.
addEventListener("beforeunload", (event) => {
  if (notSaved().length || anyNote()) event.preventDefault();
});
applyTheme();
darkSystem.addEventListener("change", () => home?.show(screen(known)));
// The address of another start, opened in this tab, changes only the fragment.
addEventListener("hashchange", () => {
  const next = takeKey(location, history, sessionStorage);
  // A new key is of another start of the app: what is shown is of the old one.
  if (next !== key) leaveAll();
  key = next;
  if (!viewer || wanted().id !== open) known = { kind: "asking" };
  route();
});
route();
