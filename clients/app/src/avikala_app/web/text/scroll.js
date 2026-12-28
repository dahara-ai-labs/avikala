// A table or formula wider than the text scrolls in its own frame, which a keyboard
// can then reach; a wide table keeps its first column where that leaves room.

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

/** @param {Element} root */
export function markScrollers(root) {
  for (const frame of root.querySelectorAll(".frame")) {
    const wide = frame.scrollWidth > frame.clientWidth + 1;
    reachable(frame, wide, "Table, wider than the text: scroll sideways");
    frame.classList.toggle("wide", wide);
    const first = /** @type {HTMLElement | null} */ (frame.querySelector(".first"));
    frame.classList.toggle(
      "pinned",
      wide && !!first && first.offsetWidth <= frame.clientWidth * 0.45,
    );
  }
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
