// Which entries of a long list are drawn in full: those in sight of their pane and
// near it, as pages of the text are (C321). The others keep their place, empty.

// How many are drawn before the list has been looked at.
const FIRST = 16;

export function nearList() {
  /** @type {Set<string> | null} */
  let near = null;
  return {
    /** Whether the entry of this key, `at` in its list, is drawn. The first of a
     * list always is, so that the way into it is there.
     * @param {string} key @param {number} at */
    drawn: (key, at) => at === 0 || (near ? near.has(key) : at < FIRST),
    /**
     * Look at the lists under `root`: true where others are to be drawn now.
     *
     * @param {Element} root
     */
    look(root) {
      const panes = [...root.querySelectorAll(".contents, .found-panel")];
      if (!panes.length) {
        near = null;
        return false;
      }
      /** @type {Set<string>} */
      const next = new Set();
      for (const pane of panes) {
        const view = pane.getBoundingClientRect();
        if (!view.height) continue;
        const [top, bottom] = [
          view.top - view.height / 2,
          view.bottom + view.height / 2,
        ];
        for (const entry of pane.querySelectorAll("li[data-key]")) {
          const box = entry.getBoundingClientRect();
          const seen = box.bottom >= top && box.top <= bottom;
          // What has the focus stays, wherever the list is scrolled to.
          if (seen || entry.contains(document.activeElement))
            next.add(/** @type {string} */ (entry.getAttribute("data-key")));
        }
      }
      const same =
        near !== null &&
        near.size === next.size &&
        [...next].every((k) => near?.has(k));
      near = next;
      return !same;
    },
  };
}
