// A table or a formula that is wider than a sheet of paper is made smaller until it
// fits, as paper has no way to scroll: what is past its edge is lost. How wide one
// is on paper is measured on a copy, set out as paper sets it, beside the page.

// The width of a sheet between its margins, in CSS pixels: A4, the narrower of the
// two usual ones, with the margins that print.css asks for.
const SHEET = 680;

/**
 * Note on each table and formula under `root` how much smaller it is printed; only
 * the print styles read the note, so nothing moves on the screen.
 *
 * @param {Element} root
 */
export function fitForPaper(root) {
  const found = /** @type {(HTMLElement | MathMLElement)[]} */ ([
    ...root.querySelectorAll("table.grid, .tex.is-drawn math"),
  ]);
  const beside = document.createElement("div");
  beside.className = "paper-measure read";
  beside.style.setProperty("width", `${SHEET}px`);
  const holders = found.map((node) => {
    const holder = document.createElement("div");
    holder.className = node.matches("table") ? "frame" : "tex";
    holder.append(node.cloneNode(true));
    beside.append(holder);
    return holder;
  });
  document.body.append(beside);
  // All are read before any is noted, so that the page is laid out once.
  const widths = holders.map((holder) => holder.scrollWidth);
  beside.remove();
  for (const [at, node] of found.entries()) {
    if (widths[at] > SHEET + 1)
      node.style.setProperty("--on-paper", String(SHEET / widths[at]));
    else node.style.removeProperty("--on-paper");
  }
}
