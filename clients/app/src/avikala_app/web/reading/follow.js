// While a reading may change what is shown, or its letters are still being counted,
// the page asks every half second for what changed since the revision it has (C304).

import { ask, documentPath } from "../api.js";
import { live } from "./words.js";

/** @typedef {import("../types.js").DocumentShape} DocumentShape */

const EVERY = 500;

/**
 * @param {object} options
 * @param {string | null} options.key
 * @param {typeof fetch} options.send
 * @param {string} options.id
 * @param {() => DocumentShape | undefined} options.shown What the page has now.
 * @param {(next: DocumentShape) => void} options.changed
 * @param {(kind: "missing" | "no_key" | "gone") => void} options.failed
 */
export function follow({ key, send, id, shown, changed, failed }) {
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let next;
  let asking = false;
  // Asked again while an answer was on its way, which may be of before.
  let more = false;
  let stopped = false;

  async function now() {
    clearTimeout(next);
    const have = shown();
    if (asking) more = true;
    if (stopped || asking || !have) return;
    asking = true;
    more = false;
    const found = /** @type {Awaited<ReturnType<typeof ask<DocumentShape>>>} */ (
      await ask(key, send, `${documentPath(id)}?since=${have.revision}`)
    );
    asking = false;
    if (stopped) return;
    if (found.kind !== "ok") return failed(found.kind);
    changed(found.value);
    if (more) void now();
    else later();
  }

  /** Ask again in a while, if there is anything to wait for. */
  function later() {
    clearTimeout(next);
    const have = shown();
    if (!stopped && have && (live(have.state) || have.caution?.counting))
      next = setTimeout(now, EVERY);
  }

  return {
    now,
    later,
    stop() {
      stopped = true;
      clearTimeout(next);
    },
  };
}
