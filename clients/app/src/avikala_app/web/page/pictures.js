// The pictures of pages that the web page holds (C321): few, however long the
// document is. Each is fetched with the key, held as long as something shows it, and
// released at once when nothing does. No more than a limit are held or on their way
// at once. The pictures of pages come before the thumbnails of the strip, and among
// pages the one on the screen comes first. Where there is no room, thumbnails give
// way, and then pages farther from the screen.

/**
 * @typedef {object} Want
 * @property {number} page
 * @property {number} width In pixels.
 * @property {boolean} [thumb] Whether it gives way to the pages.
 * @property {boolean} [atLeast] Whether a wider picture of the page serves.
 *
 * @typedef {(url: string | null, failed?: string) => void} Shown Told the picture's
 *   address, or why the one asked for cannot be had, with the address of what it
 *   still shows or `null`; or `null` while it waits again.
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
 * @param {(page: number, width: number, signal: AbortSignal, small: boolean) =>
 *   Promise<Blob>} options.load `small` says that only thumbnails wait for it.
 * @param {(blob: Blob) => string} [options.make]
 * @param {(url: string) => void} [options.drop]
 * @param {number} [options.limit] The most pictures held or on their way.
 * @param {number} [options.atOnce] The most on their way, of which thumbnails take
 *   one place at most.
 * @param {(page: number) => number} [options.rank] How far a page is from what is
 *   on the screen: the less, the sooner its picture is wanted.
 */
export function pictureStore({
  load,
  make = (blob) => URL.createObjectURL(blob),
  drop = (url) => URL.revokeObjectURL(url),
  limit = 12,
  atOnce = 2,
  rank = () => 0,
}) {
  /** @type {Map<string, Entry>} */
  const entries = new Map();
  /** @type {Map<object, Holder>} */
  const holders = new Map();
  let onTheWay = 0;
  let closed = false;
  // No more than so many are held, but while the document goes to paper.
  let most = limit;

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

  /**
   * Make room for a page's picture by taking one from the thumbnails, or else from
   * the page farthest from the screen, if it is farther than this one. What loses
   * its picture waits for it again.
   *
   * @param {Entry} wanting
   */
  function makeRoom(wanting) {
    const others = [...entries.values()].filter(held);
    const spare =
      others.find(thumbOnly) ??
      others
        .filter((entry) => rank(entry.page) > rank(wanting.page))
        .sort((one, two) => rank(two.page) - rank(one.page))[0];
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

  /** The next picture to ask for: a page's before a thumbnail, the nearest first. */
  function next() {
    const all = [...entries.values()];
    const waiting = all
      .filter((entry) => !held(entry))
      .sort((one, two) => rank(one.page) - rank(two.page));
    const page = waiting.find((entry) => !thumbOnly(entry));
    if (page) return page;
    // One thumbnail on its way at a time, so that a page never waits for two.
    const under = all.some((entry) => entry.loading && thumbOnly(entry));
    return under ? undefined : waiting[0];
  }

  function pump() {
    while (!closed && onTheWay < atOnce) {
      const entry = next();
      if (!entry) return;
      if ([...entries.values()].filter(held).length >= most) {
        if (thumbOnly(entry) || !makeRoom(entry)) return;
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
      const blob = await load(
        entry.page,
        entry.width,
        loading.signal,
        thumbOnly(entry),
      );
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
        use.on(state?.shown?.url ?? null, why);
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

    /** What is on the screen has changed: ask again for what is now nearest. */
    reorder: pump,

    /** For paper every picture is there at once: hold past the limit, or no
     * longer. @param {boolean} all */
    keepAll(all) {
      most = all ? Number.POSITIVE_INFINITY : limit;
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
