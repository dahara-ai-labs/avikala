// Everything that was found, as a panel over the text: how many pages, what was
// found, which pages to look at first, the places by page and by kind, what could not
// be judged, and what was and was not checked.

import { provide } from "../places.js";
import { icon, sign } from "../signs.js";
import {
  places as counted,
  inWords,
  missedHead,
  quietLine,
  unchecked,
  unjudgedWords,
  verdict,
} from "../state.js";
import { cutText, told } from "../text/limits.js";
import { marked } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";
import {
  FROM_BEFORE,
  kindOf,
  lookFirst,
  places,
  READ_KINDS,
  sinceWords,
  summary,
  WORDS,
  wordOf,
} from "./model.js";
import { what } from "./where.js";

/** @typedef {import("./desk.js").Desk} Desk */
/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").Check} Check */
/** @typedef {import("../types.js").Unjudged} Unjudged */

// The pages named to look at first; the rest are in the list.
const FIRST = 8;
// The places the list draws at once, judged and not (C321).
const JUDGED = 100;
const UNJUDGED = 20;
// Of the places said under a check, those named, and those only counted.
const SAID = 100;

/** A headline that holds a figure is not set in the display face. @param {string} text */
export const headline = (text) =>
  html`<h2 class=${/\d/.test(text) ? "counted" : ""}>${text}</h2>`;

/** @param {Desk} desk */
function head(desk) {
  const { pages, findings } = desk.document;
  if (!counted(findings)) return verdict(desk.document).head;
  const total = pages.length;
  if (total === 1) return "One page to look at";
  // Pages with something that still needs a look.
  const open = places(desk.findings).filter((one) => !("state" in one));
  const onPages = open.filter((one) => !one.whole_document);
  const marked = new Set(onPages.map((one) => one.page)).size;
  // What is left is about the document alone: no page is to be looked at for it.
  if (open.length && !marked && desk.complete) return verdict(desk.document).head;
  if (!desk.complete) return "Places to look at";
  return `${inWords(marked)} of ${total} pages to look at`;
}

/** @param {Desk} desk */
function tally(desk) {
  const { pages, findings } = desk.document;
  const unjudged = findings.could_not_be_judged;
  const all = [
    summary(findings),
    unjudged ? `${unjudged} could not be judged` : "",
  ].filter(Boolean);
  const count = `${told(pages.length)} ${pages.length === 1 ? "page" : "pages"}`;
  return all.length ? `${count}: ${all.join(", ")}.` : `${count}.`;
}

/**
 * The checks that could not run, or did not look at all they should have, each
 * with why.
 *
 * @param {import("../types.js").Check[]} checks
 * @param {number} [level] Of its heading: 2 where it stands above the view's own.
 */
export function notChecked(checks, level = 3) {
  const missed = unchecked(checks);
  // Said quietly: no check has failed.
  const quiet = checks.filter((check) => check.quiet);
  return html`${
    missed.length
      ? html`<div class="unchecked">
          <h3 aria-level=${level}>Not everything was checked</h3>
          <ul>${missed.map(
            (check) => html`<li>${icon("none")}<span>${missedHead(check)}
              <span dir="auto">${marked(cutText(check.why ?? "", 500).text)}</span></span></li>`,
          )}</ul>
        </div>`
      : nothing
  }${quiet.map((check) => html`<p class="quiet small">${quietLine(check)}</p>`)}`;
}

/** A place in the list. @param {Desk} desk @param {Finding} finding
 * @param {number} at In its list. */
function item(desk, finding, at) {
  const key = `p:${finding.id}`;
  const current = desk.current?.id === finding.id;
  if (!current && !desk.drawn(key, at))
    return html`<li class="undrawn" data-key=${key}></li>`;
  const kind = kindOf(finding);
  const name = what(finding, desk.read(finding.page));
  return html`<li data-key=${key}><button class="found-item" type="button"
    aria-current=${current ? "true" : nothing} @click=${() => desk.go(finding)}>
    ${sign(kind)}<span><strong>${wordOf(finding)}</strong>
      ${sinceWords(finding) ? html`<span class="since">${sinceWords(finding)}</span>` : nothing}
      ${"since" in finding && finding.since ? html`<span class="since">${FROM_BEFORE}</span>` : nothing}
      <span class="quiet" dir="auto">${name ? marked(name) : ""}</span><br />
      <span class="why" dir="auto">${marked(cutText(finding.reason, 300).text)}</span></span>
  </button></li>`;
}

/** The places of these, by page. @param {Desk} desk @param {Finding[]} shown */
function byPage(desk, shown) {
  /** @type {Map<number, Finding[]>} */
  const pages = new Map();
  for (const one of shown) {
    // Those about the whole document are under their own heading, not their page.
    const under = one.whole_document ? 0 : one.page;
    const of = pages.get(under);
    if (of) of.push(one);
    else pages.set(under, [one]);
  }
  let at = 0;
  return [...pages].map(
    ([
      number,
      of,
    ]) => html`<section><h3>${number ? `Page ${number}` : "The whole document"}</h3>
      <ul>${of.map((finding) => item(desk, finding, at++))}</ul></section>`,
  );
}

/**
 * The part of a long list that is drawn, with the ways to the parts before and after
 * it: one takes the other's place, so that the page holds no more for a long list.
 *
 * @param {Desk} desk
 * @param {"judged" | "unjudged"} which
 * @param {Finding[]} list
 * @param {number} size
 */
function part(desk, which, list, size) {
  const from = desk.listed[which] < list.length ? desk.listed[which] : 0;
  const shown = list.slice(from, from + size);
  const after = list.length - from - shown.length;
  // One goes on where one was: at the start of the new part, with the focus there.
  const button = (/** @type {string} */ words, /** @type {number} */ to) =>
    html`<button class="button" type="button" @click=${(/** @type {Event} */ event) => {
      const panel = /** @type {Element} */ (event.target).closest(".found-panel");
      desk.show(which, to);
      const list = which === "judged" ? ".listed" : ".unjudged";
      const first = panel?.querySelector(`${list} li`);
      (which === "judged" ? first?.closest("section") : first)?.scrollIntoView({
        block: "start",
      });
      desk.look();
      first?.querySelector("button")?.focus({ preventScroll: true });
    }}>${words}</button>`;
  const ways =
    list.length > size
      ? html`<p class="more-places"><span class="quiet">${told(from + 1)} to
        ${told(from + shown.length)} of ${told(list.length)}.</span>
        ${from ? button(`Show the ${size} before`, from - size) : nothing}
        ${after ? button(`Show the next ${Math.min(size, after)}`, from + size) : nothing}</p>`
      : nothing;
  return { shown, ways };
}

/**
 * What a check could not judge and is not marked for: one line, the places that are
 * named by it, and the others where they are asked for, each with a way to it.
 *
 * @param {Desk} desk @param {Check} check
 */
function unseen(desk, check) {
  const all = check.unjudged ?? [];
  if (!all.length) return nothing;
  const named = all.filter((place) => place.named);
  const counted = all.filter((place) => !place.named);
  const where = (/** @type {Unjudged} */ place) =>
    `Page ${place.page}${place.table ? `, table ${place.table}` : ""}`;
  const listed = (/** @type {Unjudged[]} */ places, /** @type {boolean} */ why) =>
    html`<ul>${places.slice(0, SAID).map(
      (place) => html`<li><button class="button plain" type="button"
          @click=${() => desk.goToPart(place.page, place.element)}>${where(place)}</button>
        ${why ? html`<span class="quiet" dir="auto">${marked(cutText(place.reason, 300).text)}</span>` : nothing}
        ${
          desk.unreached?.page === place.page &&
          desk.unreached.element === place.element
            ? html`<span class="quiet" role="status">It is not drawn here, as the page
              is very large. The result holds it.</span>`
            : nothing
        }</li>`,
    )}</ul>
    ${
      places.length > SAID
        ? html`<p class="quiet">And ${told(places.length - SAID)} more.</p>`
        : nothing
    }`;
  return html`<div class="gathered">
    <p>${icon("none")}<span>${unjudgedWords(check)}</span></p>
    ${named.length ? listed(named, true) : nothing}
    ${
      counted.length
        ? html`<details><summary>${named.length ? "Show the others" : "Show where"}</summary>
          ${listed(counted, false)}</details>`
        : nothing
    }
  </div>`;
}

/** @param {Desk} desk */
function panel(desk) {
  const { checks, findings } = desk.document;
  const judged = places(desk.findings);
  const unjudged = desk.findings.filter((one) => kindOf(one) === "could_not_be_judged");
  const kinds = READ_KINDS.filter(
    (kind) => kind !== "could_not_be_judged" && findings[kind] > 0,
  );
  const only = desk.only && kinds.includes(desk.only) ? desk.only : null;
  const filtered = only ? judged.filter((one) => kindOf(one) === only) : judged;
  const judgedPart = part(desk, "judged", filtered, JUDGED);
  const unjudgedPart = part(desk, "unjudged", unjudged, UNJUDGED);
  // What a person has answered no longer needs a look first.
  const first = lookFirst(desk.findings.filter((one) => !("state" in one)));
  const done = checks.filter((check) => check.state === "done");
  const said = checks.filter((check) => check.unjudged?.length);
  return html`<section class="found-panel" aria-label="What was found">
    <div class="overhead">
      ${headline(head(desk))}
      <button class="button plain icon close" type="button" aria-label="Close"
        @click=${() => desk.list(false)}>${icon("close")}</button>
    </div>
    <p>${tally(desk)}</p>
    ${notChecked(checks)}
    ${
      desk.complete
        ? nothing
        : html`<p class="quiet" role="status">Some pages have not arrived yet, and what
          was found on them is not listed.</p>`
    }
    ${
      first.length > 1
        ? html`<section class="first-pages"><h3>Look first at</h3>
          <ul>${first.slice(0, FIRST).map(
            ({
              page,
              places: count,
              kind,
            }) => html`<li><button class="button" type="button"
              @click=${() => {
                const found = desk.findings.find(
                  (one) =>
                    !one.whole_document && one.page === page && kindOf(one) === kind,
                );
                if (found) desk.go(found);
              }}>${sign(kind)}Page ${page}<span class="quiet">${told(count)}
                ${count === 1 ? "place" : "places"}</span></button></li>`,
          )}</ul>
          ${
            first.length > FIRST
              ? html`<p class="quiet">And ${told(first.length - FIRST)} more pages.</p>`
              : nothing
          }</section>`
        : nothing
    }
    ${
      kinds.length > 1
        ? html`<div class="kinds" role="group" aria-label="Show only">${kinds.map(
            (kind) => html`<button class="button" type="button"
              aria-pressed=${String(only === kind)}
              @click=${() => desk.narrow(only === kind ? null : kind)}>
              ${sign(kind)}${WORDS[kind]} <span class="quiet">${told(findings[kind])}</span></button>`,
          )}</div>`
        : nothing
    }
    <div class="listed">${byPage(desk, judgedPart.shown)}</div>
    ${judgedPart.ways}
    ${
      unjudged.length
        ? html`<section class="unjudged"><h3>Could not be judged</h3>
          <p class="quiet">Nothing is claimed about these, and they are not among the
            marks you step through unless you ask.</p>
          <label class="toggle"><input type="checkbox" .checked=${desk.unjudged}
            @change=${(/** @type {Event} */ event) =>
              desk.setUnjudged(
                /** @type {HTMLInputElement} */ (event.currentTarget).checked,
              )} />
            Step through these too</label>
          <ul>${unjudgedPart.shown.map((finding, at) => item(desk, finding, at))}</ul>
          ${unjudgedPart.ways}</section>`
        : nothing
    }
    ${
      done.length || said.length
        ? html`<section class="checks"><h3>What was checked</h3>
          <ul>${done.map((check) => html`<li>${icon("check")}<span>${check.name}</span></li>`)}</ul>
          ${said.map((check) => unseen(desk, check))}
        </section>`
        : nothing
    }
    <p class="quiet small">A mistake that these checks cannot see is still possible, and
      a sum that fails can be the document's own.</p>
    <p class="narrow-only"><button class="button" type="button" @click=${desk.showKeys}>
      ${icon("keys")}Keys</button></p>
  </section>`;
}

provide("overview", (_, desk) => {
  const given = /** @type {Desk} */ (desk);
  return given.listing ? panel(given) : nothing;
});
