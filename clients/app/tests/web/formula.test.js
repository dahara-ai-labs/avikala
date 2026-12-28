// What the app does not draw of a formula, and why, before Temml sees it (C311).

import assert from "node:assert/strict";
import { test } from "node:test";
import { macros, problem, reason } from "../../src/avikala_app/web/formula/rules.js";

test("a formula of a printed document has nothing against it", () => {
  for (const latex of [
    "S = \\frac{L_0 - L_1}{L_0} \\times 100\\,\\%",
    "\\bar{S} = \\frac{1}{n} \\sum_{i=1}^{n} S_i",
    "x \\\\ def",
    "\\pmb{x}",
    "\\begin{aligned} a &= b \\\\ c &= d \\end{aligned}",
    "r < 0.3",
    "100\\,\\%",
  ]) {
    assert.equal(problem(latex), null, latex);
  }
});

test("a formula that could change the page or the app is not drawn", () => {
  for (const [latex, why] of [
    ["\\def\\a{\\a}\\a", /commands of its own/],
    ["\\newcommand{\\x}{y}\\x", /commands of its own/],
    ["\\gdef\\x{y}", /commands of its own/],
    ["\\let\\a\\b", /commands of its own/],
    ["x\\label{evil}", /\\label/],
    ["\\ref{a}", /\\ref/],
    ["\\eqref{a}", /\\eqref/],
    ["\\cancelto{0}{x}", /\\cancelto/],
    ["\\sideset{a}{b}\\sum", /\\sideset/],
    // LaTeX reads nothing after it, so the rest of the formula would be lost.
    ["x = 50% \\times 3", /%/],
    ["x‮y", /reorder/],
    [`${"x+".repeat(3000)}x`, /too long/],
    [`${"{".repeat(100)}x${"}".repeat(100)}`, /deeply/],
  ]) {
    assert.match(problem(latex) ?? "", why, latex);
  }
});

test("\\pmb is drawn with \\boldsymbol and \\sideset is refused (C311)", () => {
  assert.equal(macros()["\\pmb"], "\\boldsymbol{#1}");
  assert.equal(macros()["\\sideset"], "\\avikalaNoSideset");
  // A table of its own for each formula: Temml writes into it.
  assert.notEqual(macros(), macros());
});

test("why Temml could not draw one is said without its excerpt", () => {
  const thrown = new Error(
    "Expected '}', got 'EOF' at end of input: x^{\nmore of the document",
  );
  assert.equal(reason(thrown), "Expected '}', got 'EOF'");
  assert.equal(
    reason(new Error("Unsupported function name: \\href at position 1: \\href")),
    "Unsupported function name: \\href",
  );
  assert.equal(
    reason(new RangeError("Maximum call stack size exceeded")),
    "It is nested too deeply to draw",
  );
  assert.equal(reason(new Error("y".repeat(500))).length, 120);
});
