// A table or formula wider than the text scrolls in its own frame, which a keyboard
// can then reach; a wide table keeps its first column where that leaves room. A
// table's headings are held in view as it is scrolled: at the top of the text's pane
// where the table fits, and else at the top of its frame, which for a long table is
// kept to part of the pane so that it scrolls both ways. Where a frame holds more to
// a side than it shows, it says which (`data-more`: its start, its end), so that
// what is cut there is faded: a part of a figure is not read as a whole one.

/**
 * Let a keyboard reach what scrolls: through the stop of the Tab key inside it,
 * where it holds one, and else by itself. A browser may make what scrolls a stop of
 * its own, which the one inside stands for.
 *
 * @param {Element} node
 * @param {boolean} scrolls
 * @param {string} name
 */
function reachable(node, scrolls, name) {
  for (const attribute of ["tabindex", "role", "aria-label"])
    node.removeAttribute(attribute);
  if (!scrolls) return;
  if (node.querySelector('[tabindex="0"]')) node.setAttribute("tabindex", "-1");
  else {
    node.setAttribute("tabindex", "0");
    node.setAttribute("role", "region");
    node.setAttribute("aria-label", name);
  }
}

// The most of the pane that headings may take to be held in it, and that the frame
// of a long table that is wide takes.
const HEADINGS = 0.35;
const FRAME = 0.75;

/** The sides of the table on which a frame holds more than it shows.
 * @param {HTMLElement} frame */
function sidesOf(frame) {
  const far = frame.scrollWidth - frame.clientWidth;
  // In a table that runs from right to left, the way from its start is negative.
  const at = Math.abs(frame.scrollLeft);
  return [at > 1 && "start", at < far - 1 && "end"].filter(Boolean).join(" ");
}

/** @param {HTMLElement} frame @param {string} sides */
function sayMore(frame, sides) {
  if (sides) frame.setAttribute("data-more", sides);
  else frame.removeAttribute("data-more");
}

/**
 * What a table's frame is, from how it lies; nothing is changed by looking.
 *
 * @param {HTMLElement} frame
 * @param {number} room The height of the pane.
 */
function looked(frame, room) {
  const table = /** @type {HTMLTableElement} */ (frame.querySelector("table"));
  const wide = table.offsetWidth > frame.clientWidth + 1;
  const first = /** @type {HTMLElement | null} */ (
    wide ? frame.querySelector(".first") : null
  );
  const width = first?.offsetWidth ?? 0;
  const stays = width <= frame.clientWidth * 0.45 ? width : 0;
  const head = table.tHead?.offsetHeight ?? 0;
  const held = head > 0 && head <= room * HEADINGS;
  const tall = held && wide && table.offsetHeight > room * FRAME;
  return { frame, wide, stays, head: held ? head : 0, held, tall };
}

/** Mark the frames of the tables. All are looked at before any is changed, so that
 * the page is laid out once for them all, and not once for each (C321).
 * @param {Element} root @param {HTMLElement[]} frames */
function markTables(root, frames) {
  const room = root.closest(".texts, .stage")?.clientHeight ?? 0;
  // One that is not on screen is looked at again when it is.
  const found = frames
    .filter((frame) => frame.clientWidth)
    .map((frame) => looked(frame, room));
  for (const { frame, wide, stays, head, held, tall } of found) {
    reachable(frame, wide, "Table, wider than the text: scroll sideways");
    frame.classList.toggle("wide", wide);
    frame.classList.toggle("fits", !wide);
    frame.classList.toggle("pinned", stays > 0);
    frame.classList.toggle("held", held);
    frame.classList.toggle("tall", tall);
    if (wide) frame.style.setProperty("--stays", `${stays}px`);
    if (held) frame.style.setProperty("--head-height", `${head}px`);
    if (tall)
      frame.style.setProperty("--frame-height", `${Math.floor(room * FRAME)}px`);
    frame.onscroll = wide ? () => sayMore(frame, sidesOf(frame)) : null;
  }
  const sides = found.map(({ frame, wide }) => (wide ? sidesOf(frame) : ""));
  for (const [at, { frame }] of found.entries()) sayMore(frame, sides[at]);
}

/** @param {Element} root */
export function markScrollers(root) {
  const frames = /** @type {HTMLElement[]} */ ([...root.querySelectorAll(".frame")]);
  if (frames.length) markTables(root, frames);
  for (const holder of root.querySelectorAll(".tex.is-drawn")) {
    const math = holder.querySelector("math");
    if (!math) continue;
    // An inline formula that is wider than its line is set apart, to scroll.
    if (!holder.classList.contains("display")) {
      const room = holder.parentElement?.clientWidth ?? 0;
      const wide = math.getBoundingClientRect().width > room + 1;
      if (wide) holder.classList.add("wide");
    }
    // One in its line takes the room it needs, and scrolls nothing.
    if (holder.classList.contains("display") || holder.classList.contains("wide")) {
      const scrolls = holder.scrollWidth > holder.clientWidth + 1;
      reachable(holder, scrolls, "Formula, wider than the text: scroll sideways");
    }
  }
}
