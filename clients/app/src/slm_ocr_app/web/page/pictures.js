// The pictures of pages that the web page holds (C321): few, however long the
// document is. Each is fetched with the key, held as long as something shows it, and
// released at once when nothing does. No more than a limit are held or on their way
// at once; the pictures of pages come before the thumbnails of the strip, which give
// way when there is no room.

/**
 * @typedef {object} Want
 * @property {number} page
 * @property {number} width In pixels.
 * @property {boolean} [thumb] Whether it gives way to the pages.
 * @property {boolean} [atLeast] Whether a wider picture of the page serves.
 *
 * @typedef {(url: string | null, failed?: string) => void} Shown Told the picture's
 *   address, or `null` with why it cannot be had, or `null` while it waits again.
 *
 * @typedef {object} Entry
 * @property {string} key
 * @property {number} page
 * @property {number} width
 * @property {Map<object, { on: Shown, thumb: boolean }>} holders
 * @property {string} [url]
 * @property {AbortController} [loading]
 *
 * @typedef {object} Holder
 * @property {Entry} [shown] The picture it shows.
 * @property {Entry} [wanted] The one it waits for.
 */

/**
 * @param {object} options
 * @param {(page: number, width: number, signal: AbortSignal) => Promise<Blob>} options.load
 * @param {(blob: Blob) => string} [options.make]
 * @param {(url: string) => void} [options.drop]
 * @param {number} [options.limit] The most pictures held or on their way.
 * @param {number} [options.atOnce] The most on their way.
 */
export function pictureStore({
  load,
  make = (blob) => URL.createObjectURL(blob),
  drop = (url) => URL.revokeObjectURL(url),
  limit = 12,
  atOnce = 2,
}) {
  /** @type {Map<string, Entry>} */
  const entries = new Map();
  /** @type {Map<object, Holder>} */
  const holders = new Map();
  let onTheWay = 0;
  let closed = false;

  /** @param {Entry} entry */
  const thumbOnly = (entry) => [...entry.holders.values()].every((use) => use.thumb);

  /** @param {Entry} entry */
  const held = (entry) => Boolean(entry.url || entry.loading);

  /** @param {Entry} entry */
  function discard(entry) {
    entries.delete(entry.key);
    entry.loading?.abort();
    if (entry.url) drop(entry.url);
    entry.url = entry.loading = undefined;
  }

  /** @param {Entry | undefined} entry @param {object} holder */
  function detach(entry, holder) {
    if (!entry?.holders.delete(holder)) return;
    if (entry.holders.size === 0) discard(entry);
  }

  /** @param {Entry} entry @param {object} holder */
  function deliver(entry, holder) {
    const state = holders.get(holder);
    const use = entry.holders.get(holder);
    if (!state || !use || !entry.url) return;
    if (state.shown && state.shown !== entry) detach(state.shown, holder);
    state.shown = entry;
    state.wanted = undefined;
    use.on(entry.url);
  }

  /** Make room by taking a picture from thumbnails, which wait for it again. */
  function makeRoom() {
    const spare = [...entries.values()].find(
      (entry) => held(entry) && thumbOnly(entry),
    );
    if (!spare) return false;
    const waiting = [...spare.holders];
    discard(spare);
    entries.set(spare.key, spare);
    for (const [holder, use] of waiting) {
      const state = holders.get(holder);
      if (state?.shown === spare) state.shown = undefined;
      if (state) state.wanted = spare;
      use.on(null);
    }
    return true;
  }

  /** The next picture to ask for: a page's before a thumbnail. */
  function next() {
    const waiting = [...entries.values()].filter((entry) => !held(entry));
    return waiting.find((entry) => !thumbOnly(entry)) ?? waiting[0];
  }

  function pump() {
    while (!closed && onTheWay < atOnce) {
      const entry = next();
      if (!entry) return;
      if ([...entries.values()].filter(held).length >= limit) {
        if (thumbOnly(entry) || !makeRoom()) return;
      }
      fetchOne(entry);
    }
  }

  /** @param {Entry} entry */
  async function fetchOne(entry) {
    const loading = new AbortController();
    entry.loading = loading;
    onTheWay += 1;
    try {
      const blob = await load(entry.page, entry.width, loading.signal);
      if (entry.loading !== loading) return; // Nothing waits for it any more.
      entry.loading = undefined;
      entry.url = make(blob);
      for (const holder of [...entry.holders.keys()]) deliver(entry, holder);
    } catch (error) {
      if (entry.loading !== loading) return;
      const why = /** @type {{ reason?: string }} */ (error).reason ?? "failed";
      const waiting = [...entry.holders];
      entry.holders.clear();
      discard(entry);
      for (const [holder, use] of waiting) {
        const state = holders.get(holder);
        if (state?.wanted === entry) state.wanted = undefined;
        use.on(null, why);
      }
    } finally {
      onTheWay -= 1;
      pump();
    }
  }

  return {
    /**
     * Show the picture of a page in `holder`, about `width` pixels wide. What it
     * shows stays until the new picture is there.
     *
     * @param {object} holder
     * @param {Want} want
     * @param {Shown} on
     */
    show(holder, { page, width, thumb = false, atLeast = false }, on) {
      if (closed) return;
      const state = holders.get(holder) ?? {};
      holders.set(holder, state);
      // What it shows of another page would now be shown as this one's.
      const stale = state.shown;
      if (stale && stale.page !== page) {
        state.shown = undefined;
        on(null);
        detach(stale, holder);
      }
      // A wider picture of the page serves as well, for a small one of it and for
      // a part cut from it.
      let entry = [...entries.values()].find(
        (one) =>
          one.page === page &&
          one.width >= width &&
          (thumb || atLeast || one.width === width),
      );
      if (!entry) {
        entry = { key: `${page}:${width}`, page, width, holders: new Map() };
        entries.set(entry.key, entry);
      }
      if (state.wanted && state.wanted !== entry) {
        detach(state.wanted, holder);
        state.wanted = undefined;
      }
      entry.holders.set(holder, { on, thumb });
      if (state.shown === entry) return;
      state.wanted = entry;
      if (entry.url) deliver(entry, holder);
      pump();
    },

    /** `holder` shows nothing any more. @param {object} holder */
    release(holder) {
      const state = holders.get(holder);
      if (!state) return;
      holders.delete(holder);
      detach(state.shown, holder);
      detach(state.wanted, holder);
      pump();
    },

    /** Release everything, as the document is left. */
    close() {
      closed = true;
      for (const entry of [...entries.values()]) discard(entry);
      holders.clear();
    },
  };
}
