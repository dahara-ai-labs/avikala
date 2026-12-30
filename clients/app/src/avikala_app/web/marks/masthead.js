// What the marks put above both views: the switch between them, the button that
// counts what was found, and the button that lists the keys.

import { provide } from "../places.js";
import { live } from "../reading/words.js";
import { icon, sign } from "../signs.js";
import { places as counted, unchecked, verdict } from "../state.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { needing, READ_KINDS } from "./model.js";

/** @typedef {import("./desk.js").Desk} Desk */

/** @param {Desk} desk */
export function switchViews(desk) {
  const link = (
    /** @type {import("./desk.js").View} */ view,
    /** @type {string} */ words,
  ) =>
    html`<a href=${desk.href(view)} aria-current=${desk.view === view ? "page" : nothing}
      title=${desk.view === view || !desk.letters ? nothing : `${words} (V)`}>${words}</a>`;
  return html`<nav class="switch views" aria-label="View">
    ${link("side", "Side by side")} ${link("one", "One at a time")}
  </nav>`;
}

/** @param {Desk} desk */
function found(desk) {
  const { findings, checks, state } = desk.document;
  const count = counted(findings);
  // While it is read nothing is checked; and of one that was not read to its end,
  // where nothing was marked, nothing is said here of what was found.
  // `opening` is one that is live too.
  if (live(state) || (state !== "finished" && !count)) return nothing;
  const missed = unchecked(checks).length > 0;
  const words = count ? needing(count, findings.failed) : verdict(desk.document).head;
  const kinds = READ_KINDS.filter(
    (kind) => kind !== "could_not_be_judged" && findings[kind] > 0,
  );
  // Something is open where nothing needs a look: it is not the sign of a list.
  const open = missed || findings.could_not_be_judged || findings.gathered;
  const shown =
    kinds.length === 1 ? sign(kinds[0]) : icon(!count && open ? "none" : "list");
  const all = count && missed ? `${words}. Not everything was checked` : words;
  return html`<button class="button plain status" type="button" aria-label=${all}
    aria-expanded=${String(desk.listing)} @click=${() => desk.list(!desk.listing)}>
    ${shown}<span class="long">${words}</span><span class="short"
      aria-hidden="true">${count || ""}</span>${icon("down")}</button>`;
}

/** @param {Desk} desk */
const keys = (desk) =>
  html`<button class="button plain icon keys-button" type="button" aria-label="Keys"
    title=${desk.letters ? "Keys (?)" : "Keys"} @click=${desk.showKeys}>${icon("keys")}</button>`;

provide("views", (_, desk) => switchViews(/** @type {Desk} */ (desk)));
provide("found", (_, desk) => found(/** @type {Desk} */ (desk)));
provide("keys", (_, desk) => keys(/** @type {Desk} */ (desk)));
