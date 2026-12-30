// The frame of the app: which of its views is shown. The home page says what the app
// knows of the engine and holds the documents; `#doc=` in the address opens one. A
// file dropped anywhere is given to the app. Text is only ever set as text: lit-html
// writes every value so (C310).

import { appCommand, askState, takeKey } from "./api.js";
import { anyNote, notSaved } from "./corrections/held.js";
import { openHome } from "./home.js";
import { applyLook } from "./look/look.js";
import { askAgain } from "./reading/acts.js";
import { intake } from "./reading/intake.js";
import "./reading/panel.js";
import { watchDrops } from "./reading/take.js";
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
// The most bytes of one document, once the app has said.
/** @type {number | undefined} */
let most;

const container = document.createElement("div");
container.className = "view";
// What a file dragged over the page is told, where nothing else says it.
const drop = document.createElement("div");
drop.className = "drop";
drop.setAttribute("aria-hidden", "true");
drop.textContent = "Drop it to read it.";
document.body.append(container, drop);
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

const taking = intake({
  key: () => key,
  send,
  limit: async () => {
    if (most === undefined) {
      const found = await askState(key, send);
      if (found.kind === "state") most = found.state.limits.document_bytes;
    }
    return most;
  },
  changed: (state) => {
    // A refusal has a place of its own in the history, so that Back leads home.
    if (state.refused.length && !wanted().id && !history.state?.refused)
      history.pushState({ refused: true }, "");
    home?.taking(state);
  },
  open: (id) => {
    location.hash = `doc=${encodeURIComponent(id)}`;
  },
  unsaved: () => notSaved().map(({ id }) => id),
  again: (id, held, unsaved) => askAgain(key, send, id, held, unsaved),
  noKey: showNoKey,
});

/** @param {File[]} files */
function give(files) {
  // What is being taken in, and what is not, is said on the home page.
  if (!wanted().id) return taking.give(files);
  // Once the document is left, so that what was not saved of it is known.
  addEventListener("hashchange", () => taking.give(files), { once: true });
  location.hash = "";
}

watchDrops(window, {
  over: (on) => document.documentElement.toggleAttribute("data-over", on && !!key),
  given: (files) => {
    if (key) give(files);
  },
});

async function refresh() {
  clearTimeout(again);
  const number = ++asked;
  const found = await askState(key, send);
  if (number !== asked) return;
  known = found;
  if (known.kind === "state") most = known.state.limits.document_bytes;
  home?.show(screen(known, appCommand()));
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

/** @param {string | null} holds The key the page asks with. */
const openIt = (holds) =>
  openHome({ container, key: holds, send, give, given: taking.state });

/** Open the document that is shown anew, as the app has it now. The page is not
 * loaded again, so that what is noted here stays. */
function reopen() {
  leaveAll();
  route();
}

/** Show the view the address names. */
function route() {
  const { id, view, at } = wanted();
  // Another view of the document that is shown keeps what was done in it.
  if (viewer && id === open) return viewer.show({ view, at });
  leaveAll();
  if (id && key) {
    taking.clear();
    open = id;
    const asked = { view, at };
    viewer = openViewer({
      container,
      id,
      key,
      send,
      noKey: showNoKey,
      asked,
      reopen,
    });
    return;
  }
  home = openIt(key);
  home.show(screen(known, appCommand()));
  refresh();
}

function showNoKey() {
  leaveAll();
  known = { kind: "no_key" };
  taking.clear();
  home = openIt(null);
  home.show(screen(known, appCommand()));
}

// Changes of a document that was left and could not be saved are asked about too.
addEventListener("beforeunload", (event) => {
  if (notSaved().length || anyNote()) event.preventDefault();
});

// Back from a refusal: the page takes a document again.
addEventListener("popstate", () => {
  if (!history.state?.refused) taking.clear();
});
applyTheme();
applyLook();
// What a look adds to the page is drawn, or goes.
addEventListener("look", () => {
  home?.show(screen(known, appCommand()));
  viewer?.redraw();
});
darkSystem.addEventListener("change", () => home?.show(screen(known, appCommand())));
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
