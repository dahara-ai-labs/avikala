// The changes of earlier readings of a document (14.8): a new reading starts
// without them, so they are listed, each with its page, what was read there and
// what the person had put, until the person closes the list. The app keeps the
// list, so it is there after the page or the app is started again.

import { documentPath } from "../api.js";
import { sign } from "../signs.js";
import { marked } from "../text/marked.js";
import { nameOf } from "../text/text.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";

/** @typedef {import("../types.js").EarlierReadings} EarlierReadings */
/** @typedef {import("../types.js").EarlierChange} EarlierChange */

const button = (/** @type {string} */ words, /** @type {() => void} */ run) =>
  html`<button class="button" type="button" @click=${run}>${words}</button>`;

/** The text that the person had put, as it is copied. @param {EarlierChange} one */
function had({ change }) {
  if ("finding" in change) return "";
  return "row_added" in change ? change.now.join("\t") : change.now;
}

/** @param {EarlierChange} one */
function line({ change, page, part, whole_document: all }) {
  const known = page ? `Page ${page}` : "A page that is not known";
  const where = all ? "The whole document" : known;
  if ("finding" in change) return `${where}: a mark you left as read.`;
  const text = (/** @type {string} */ words) =>
    html`<q dir="auto">${marked(words)}</q>`;
  if ("row_added" in change) {
    const row = `${where}, a row you added before row ${change.row_added.before}`;
    return html`${row}: ${text(change.now.filter(Boolean).join(", "))}`;
  }
  const { row, column } = change.place;
  const what =
    row === undefined
      ? part
        ? nameOf(
            /** @type {import("../types.js").Element} */ ({ type: part }),
          ).toLowerCase()
        : "a text"
      : `row ${row}, column ${column}`;
  const read = change.read ? html`read ${text(change.read)}` : "nothing was read there";
  const put = change.now ? html`you had put ${text(change.now)}` : "you had emptied it";
  return html`${where}, ${what}: ${read}, ${put}`;
}

/** The line that the folded list is. @param {number} count Changes that are
 * listed. @param {number} unread Readings whose changes cannot be read. */
function counted(count, unread) {
  if (!count) return "The changes of an earlier reading cannot be read.";
  const listed =
    count === 1
      ? "1 change of an earlier reading is not in this one"
      : `${count} changes of an earlier reading are not in this one`;
  if (!unread) return `${listed}.`;
  const readings = unread === 1 ? "one reading" : `${unread} readings`;
  return `${listed}, and those of ${readings} cannot be read.`;
}

/**
 * @param {object} options
 * @param {typeof fetch} options.send
 * @param {string | null} options.key
 * @param {string} options.id
 * @param {() => void} options.changed Told when what is to be shown is other.
 */
export function earlier({ send, key, id, changed }) {
  const path = `${documentPath(id)}/corrections/earlier`;
  /** @type {EarlierReadings | undefined} */
  let found;
  // Whether it could not be had, or closed.
  let failed = false;
  // Whether the latest asking brought no list, as while the document is read.
  let missed = false;
  let unclosed = false;
  // Folded to the line that says how many, which closes nothing.
  let folded = false;
  /** @type {EarlierChange | undefined} */
  let copied;
  // Which asking is the latest, so that an older answer is let go.
  let turn = 0;

  /** @param {string} at @param {RequestInit} [init] */
  const call = (at, init) =>
    send(at, {
      ...init,
      headers: {
        Authorization: `Bearer ${key}`,
        ...(init ? { "Content-Type": "application/json" } : {}),
      },
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });

  async function load() {
    turn += 1;
    const mine = turn;
    let next;
    let not = false;
    try {
      const answer = await call(path);
      if (answer.status === 200) {
        const body = await answer.json();
        if (Array.isArray(body.readings)) next = body;
      } else not = answer.status >= 500;
    } catch {
      not = true;
    }
    if (mine !== turn) return;
    missed = next === undefined;
    failed = not;
    // What was shown stays where it cannot be asked for.
    if (!not) found = next;
    changed();
  }

  async function close() {
    if (!found) return;
    const shown = found;
    const readings = [
      ...shown.readings.map(({ result, revision }) => ({ result, revision })),
      ...shown.unread.map(({ result }) => ({ result, revision: 0 })),
    ];
    let done = false;
    try {
      const answer = await call(`${path}/close`, {
        method: "POST",
        body: JSON.stringify({ readings }),
      });
      done = answer.status === 200;
    } catch {
      // Said below.
    }
    if (!done && found !== shown) return;
    unclosed = !done;
    if (done && found === shown) found = undefined;
    changed();
    // What came after the list was shown is still to be listed.
    if (done) await load();
  }

  /** @param {EarlierChange} one */
  async function copy(one) {
    try {
      await navigator.clipboard.writeText(had(one));
    } catch {
      return; // A browser that will not copy: the text is there to be selected.
    }
    copied = one;
    changed();
  }

  return {
    load,
    /** Ask once more where the latest asking brought no list. */
    lookAgain() {
      if (missed) void load();
    },
    /** Nothing is shown of what another reading had. */
    clear() {
      turn += 1;
      found = undefined;
      failed = false;
      unclosed = false;
      folded = false;
    },
    retry() {
      if (failed) void load();
    },
    view() {
      const items = found?.readings.flatMap((one) => one.items) ?? [];
      const unread = found?.unread ?? [];
      // Said also beside an older list, to which there may be more by now.
      const not = failed
        ? html`<p>Changes of an earlier reading could not be looked for.</p>
            ${button("Ask again", () => void load())}`
        : nothing;
      if (!items.length && !unread.length) {
        if (!failed) return nothing;
        return html`<div class="unsaved field" data-kind="failed" role="alert">
          ${sign("failed")}${not}</div>`;
      }
      const fold = () => {
        folded = !folded;
        changed();
      };
      const toggle = html`<button class="button" type="button"
        aria-expanded=${folded ? "false" : "true"}
        @click=${fold}>${folded ? "Show them" : "Fold the list"}</button>`;
      if (folded)
        return html`<div class="unsaved field earlier" data-kind="failed" role="alert">
          ${sign("failed")}<p>${counted(items.length, unread.length)}</p>${not}${toggle}</div>`;
      return html`<div class="unsaved field earlier" data-kind="failed" role="alert">
        ${sign("failed")}
        <p>You changed an earlier reading of this document. This one does not have
          those changes.</p>
        ${toggle}
        <ul>
          ${items.map(
            (one) =>
              html`<li dir="auto">${line(one)}
                ${
                  had(one)
                    ? button(copied === one ? "Copied" : "Copy", () => void copy(one))
                    : nothing
                }</li>`,
          )}
          ${unread.map(
            (one) =>
              html`<li>The changes of one reading cannot be read. The file is left as
                it is: <code>${one.path}</code></li>`,
          )}
        </ul>
        ${not}
        ${unclosed ? html`<p>The list could not be closed.</p>` : nothing}
        ${button("Close this list", () => void close())}</div>`;
    },
  };
}
