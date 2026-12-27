// The signs of the meanings, each with an outline of its own so that they are told
// apart without colour, and the app's icons. All drawn here, on a grid of 16.

import { svg } from "./dom.js";

export const KINDS = {
  failed: { word: "Not read", list: "not read" },
  doubtful: { word: "Doubtful", list: "doubtful" },
  does_not_add_up: { word: "Does not add up", list: "that does not add up", many: "that do not add up" },
  could_not_be_judged: { word: "Could not be judged", list: "that could not be judged" },
};

const line = (d, width = 1.6) => svg("path", { d, fill: "none", stroke: "currentColor", "stroke-width": width, "stroke-linecap": "round", "stroke-linejoin": "round" });
const solid = (d) => svg("path", { d, fill: "currentColor" });
const knock = (d, width = 1.7) => {
  const path = line(d, width);
  path.setAttribute("stroke", "var(--knock, #fff)");
  return path;
};

const SIGNS = {
  // A filled square, crossed out.
  failed: () => [solid("M3 1h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z"), knock("M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6")],
  // An open circle with a question mark.
  doubtful: () => [svg("circle", { cx: 8, cy: 8, r: 6.7, fill: "none", stroke: "currentColor", "stroke-width": 1.6 }), line("M6.1 6.3a1.95 1.95 0 1 1 2.9 1.7c-.65.38-1 .8-1 1.5", 1.6), svg("circle", { cx: 8, cy: 11.7, r: 0.95, fill: "currentColor" })],
  // A filled diamond with a crossed equals sign.
  does_not_add_up: () => [solid("M8 -.4l8.4 8.4L8 16.4-.4 8z"), knock("M5 6.5h6M5 9.5h6M9.6 4.4L6.4 11.6", 1.4)],
  // A dotted circle with a bar.
  could_not_be_judged: () => [svg("circle", { cx: 8, cy: 8, r: 6.6, fill: "none", stroke: "currentColor", "stroke-width": 1.7, "stroke-dasharray": "1.7 2.45" }), line("M5.4 8h5.2", 1.7)],
  // A pencil.
  corrected: () => [solid("M10.9 1.6a1.6 1.6 0 0 1 2.26 0l1.24 1.24a1.6 1.6 0 0 1 0 2.26l-8.3 8.3-4.3.8a.3.3 0 0 1-.35-.35l.8-4.3z"), knock("M9.4 4l2.6 2.6", 1.2)],
};

/** The sign for several marks: theirs if they are of one kind, else a neutral one. */
export function signOf(findings) {
  const kinds = new Set(findings.map((finding) => finding.kind));
  return kinds.size === 1 ? sign([...kinds][0]) : icon("list");
}

export function sign(kind) {
  const node = document.createElement("span");
  node.className = "sign";
  node.dataset.kind = kind;
  node.setAttribute("aria-hidden", "true");
  node.append(svg("svg", { viewBox: "0 0 16 16" }, SIGNS[kind]()));
  return node;
}

const ICONS = {
  back: () => line("M9.5 3.5L5 8l4.5 4.5"),
  next: () => line("M6.5 3.5L11 8l-4.5 4.5"),
  down: () => line("M4 6.2l4 4 4-4"),
  close: () => line("M4 4l8 8M12 4l-8 8"),
  find: () => [svg("circle", { cx: 7, cy: 7, r: 4.4, fill: "none", stroke: "currentColor", "stroke-width": 1.6 }), line("M10.4 10.4L14 14")],
  download: () => line("M8 2v8M4.6 6.9L8 10.3l3.4-3.4M2.5 13.5h11"),
  larger: () => line("M9.5 2.5h4v4M13.3 2.7L9.4 6.6M6.5 13.5h-4v-4M2.7 13.3l3.9-3.9"),
  smaller: () => line("M13.5 6.5h-4v-4M9.7 6.3l3.9-3.9M2.5 9.5h4v4M6.3 9.7l-3.9 3.9"),
  minus: () => line("M3.5 8h9"),
  plus: () => line("M3.5 8h9M8 3.5v9"),
  undo: () => line("M5.5 3L2.5 6l3 3M2.8 6h6.4a4 4 0 0 1 0 8H6.5"),
  keys: () => [line("M2.5 3.5h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z", 1.4), line("M4.5 6.5h.01M7 6.5h.01M9.4 6.5h.01M11.7 6.5h.01M5 9.7h6")],
  light: () => [svg("circle", { cx: 8, cy: 8, r: 3, fill: "none", stroke: "currentColor", "stroke-width": 1.6 }), line("M8 1.2v1.4M8 13.4v1.4M1.2 8h1.4M13.4 8h1.4M3.2 3.2l1 1M11.8 11.8l1 1M12.8 3.2l-1 1M4.2 11.8l-1 1")],
  dark: () => line("M13.5 9.6A5.9 5.9 0 0 1 6.4 2.5a5.9 5.9 0 1 0 7.1 7.1z"),
  bin: () => line("M2.8 4.3h10.4M6.2 4.2V2.6h3.6v1.6M4.2 4.5l.6 9h6.4l.6-9M6.7 7v4M9.3 7v4", 1.4),
  list: () => line("M2.5 4h11M2.5 8h11M2.5 12h7"),
  picture: () => [line("M2.5 3h11a.5.5 0 0 1 .5.5v9a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5v-9a.5.5 0 0 1 .5-.5zM2.4 11.2l3.4-3.6 2.7 2.8 1.7-1.6 3.4 3.2", 1.4), line("M10.8 6h.01", 2)],
  row: () => line("M2 4.5h12M2 11.5h5M11.5 8.7v5.6M8.7 11.5h5.6"),
  stop: () => solid("M4 4h8v8H4z"),
  out: () => line("M6.5 3.5h-3v9h9v-3M9 2.8h4.2V7M13 3L7.6 8.4"),
  check: () => line("M3 8.5l3.2 3.2L13 4.8", 1.8),
};

export function icon(name) {
  return svg("svg", { class: "icon", viewBox: "0 0 16 16", "aria-hidden": "true" }, ICONS[name]());
}
