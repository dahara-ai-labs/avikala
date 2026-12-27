// A page's picture with its boxes over it, in the fractions the result gives.

import { h, svg } from "./dom.js";
import { KINDS, sign } from "./signs.js";

const box = (values) => ({ x: values[0], y: values[1], width: values[2] - values[0], height: values[3] - values[1] });

let patterns = 0;

/**
 * `kindOf(element)` gives an element's most pressing meaning, or nothing.
 */
export function drawBoxes(page, elements, { kindOf, choose, hover }) {
  patterns += 1;
  const hatch = `hatch-${patterns}`;
  const ratio = page.width / page.height;
  const layer = svg(
    "svg",
    { class: "boxes", viewBox: "0 0 1 1", preserveAspectRatio: "none", "aria-hidden": "true" },
    svg(
      "defs",
      null,
      svg(
        "pattern",
        { id: hatch, width: 0.014, height: 0.014 * ratio, patternUnits: "userSpaceOnUse" },
        svg("path", { d: `M0 ${0.014 * ratio}L0.014 0`, stroke: "var(--page-failed)", "stroke-width": 0.0011, opacity: 0.65 }),
      ),
    ),
  );
  for (const element of elements) {
    if (element.whole_page) continue;
    const place = box(element.box);
    const kind = kindOf(element);
    const group = svg("g", { data: { element: element.id, kind }, class: element.status === "waiting" ? "waiting" : undefined });
    group.append(svg("rect", { ...place, class: "ring-halo" }));
    if (kind) {
      group.append(svg("rect", { ...place, class: "halo" }), svg("rect", { ...place, class: "edge" }));
      if (kind === "does_not_add_up") group.append(svg("rect", { ...place, class: "core" }));
      if (kind === "failed") {
        const fill = svg("rect", { ...place, class: "fill" });
        fill.style.fill = `url(#${hatch})`;
        group.append(fill);
      }
    } else group.append(svg("rect", { ...place, class: "edge plain" }));
    group.append(svg("rect", { ...place, class: "ring" }));
    const hit = svg("rect", { ...place, class: "hit" });
    hit.addEventListener("click", () => choose(element));
    hit.addEventListener("pointerenter", () => hover?.(element, true));
    hit.addEventListener("pointerleave", () => hover?.(element, false));
    group.append(hit);
    layer.append(group);
  }
  return layer;
}

/** The signs at the corners of the marked boxes: for the pointer, as the text side
 * is what a keyboard and a screen reader go through. */
export function drawPins(elements, marksOf, choose) {
  return elements.flatMap((element) => {
    if (element.whole_page) return [];
    const kinds = marksOf(element);
    return kinds.map((entry, index) => {
      const pin = h("button", {
        class: "pin",
        type: "button",
        tabindex: -1,
        "aria-hidden": "true",
        title: entry.kind === "corrected" ? "Corrected" : KINDS[entry.kind].word,
        data: { kind: entry.kind },
        style: { left: `calc(${element.box[0] * 100}% + ${index * 20}px)`, top: `${element.box[1] * 100}%` },
        on: { click: () => choose(element, entry.finding) },
      });
      pin.append(...sign(entry.kind).childNodes);
      return pin;
    });
  });
}

/** The part around a row, twice for a phone: its left half and its right half. Where a
 * row stands is not known, so its share of the table is where the strip is put. */
export function drawStrips(source, element, label, place) {
  const table = element.blocks[0]?.table;
  const strips = [0, 1].map((side) => h("div", { class: "half-strip", "aria-hidden": side ? "true" : undefined }, drawCrop(source, element, side ? "" : label)));
  requestAnimationFrame(() => {
    for (const [side, strip] of strips.entries()) {
      if (table && place?.row && place.strip) {
        // Three rows, none of them cut, if the page's rows are of one height.
        const row = strip.firstChild.offsetHeight / table.rows;
        strip.style.height = `${row * 3}px`;
        strip.scrollTop = (place.row - 2) * row;
      }
      strip.scrollLeft = side * strip.scrollWidth;
    }
  });
  return strips;
}

/** One part of a page's picture, as wide as what holds it. */
export function drawCrop(source, element, label) {
  const [x0, y0, x1, y1] = element.box;
  const [width, height] = [x1 - x0, y1 - y0];
  const image = h("img", {
    src: source.picture,
    alt: label,
    style: { width: `${100 / width}%`, left: `${(-x0 / width) * 100}%`, top: `${(-y0 / height) * 100}%` },
  });
  return h("div", { class: "crop", style: { "aspect-ratio": `${width * source.width} / ${height * source.height}` } }, image);
}
