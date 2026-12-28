// Every command that Temml knows is sorted: drawn, drawn without its pull, or not
// drawn. A new version that brings one that is in no list fails here.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { macros, REFUSED } from "../../src/avikala_app/web/formula/rules.js";

const SOURCE = new URL(
  "../../src/avikala_app/web/vendor/temml/temml.mjs",
  import.meta.url,
);

/** The strings written in `code`, as JavaScript reads them. */
const strings = (code) =>
  [...code.matchAll(/"((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)'/g)].map((found) =>
    (found[1] ?? found[2]).replace(/\\(.)/g, "$1"),
  );

/** The names of the commands that Temml's source defines, without their backslash. */
function commands() {
  const source = readFileSync(SOURCE, "utf8");
  const names = [];
  const lists = /defineFunction\(\{[\s\S]*?names:\s*(\[[\s\S]*?\])\s*,/g;
  for (const [, list] of source.matchAll(lists)) names.push(...strings(list));
  const macro = /defineMacro\(\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')/g;
  for (const [, name] of source.matchAll(macro)) names.push(...strings(name));
  // What starts with no backslash is a character, and what starts with two cannot
  // be written in a formula.
  return new Set(
    names.filter((name) => /^\\(?!\\)./.test(name)).map((name) => name.slice(1)),
  );
}

// Drawn as Temml draws them: none moves, hides, overlaps or paints anything that is
// not its own. (\color and \textcolor: the app's styles take the colour away.)
const DRAWN = [
  "\" ' ( ) , . : ; = > @binrel AA Bbb Bbbk Big Bigg Biggl Biggm Biggr Bigl Bigm",
  "Bigr Bqty Bra Braket Colonapprox Coloneq Colonsim Complex DOTSB DOTSI DOTSX",
  "Dagger Darr Eqcolon Eqqcolon H Harr Huge Im Ket LARGE LaTeX Large Larr Lrarr",
  "N Overrightarrow PV Pr R Rarr Re Reals Res Set TeX Temml Tiny Tr Uarr Z ] ^ `",
  "aa abs absolutevalue acomm acute alef alefsym angl angln anticommutator",
  "arccos arcctg arcsin arctan arctg arg argmax argmin arraycolsep arraystretch",
  "atop bar begin bf bgroup big bigcap bigcup bigcupdot bigcupplus bigdoublevee",
  "bigdoublewedge bigg biggl biggm biggr bigl bigm bigodot bigoplus bigotimes",
  "bigr bigsqcap bigsqcup bigtimes biguplus bigvee bigwedge binom bm bmod bold",
  "boldsymbol bordermatrix boxed bqty bra brace brack braket breve bull c cal ce",
  "centerdot cfrac ch check chemequilibrium choose clubs cnums coh colon",
  "colonapprox coloncolon coloncolonapprox coloncolonequals coloncolonminus",
  "coloncolonsim coloneq colonequals colonminus colonsim color comm commutator",
  "coprod cos cosec cosh cot cotg coth cp cross crossproduct csc ctg cth curl",
  "dArr darr dbinom dd ddddot dddot ddot deg derivative det dfrac diamonds",
  "differential dim displaystyle div divergence dot dotproduct dots dotsb dotsi",
  "dotsm dotsx dv dyad egroup emph empty end enskip enspace env@notag env@tag",
  "equalscolon equalscoloncolon equilibriumLeft equilibriumRight erf ev eval",
  "evaluated exist exp expandafter expectationvalue expval fbox fdv fint",
  "footnotesize frac frak functionalderivative gcd genfrac grad gradient grave",
  "hArr harr hat hbox hdashline hearts hline hom huge idotsint iff iiiint iiint",
  "iint image impliedby implies incoh inf infin injlim innerproduct int intBar",
  "intbar intcap intclockwise intcup intlarhk intop intx invamp isin it ker ket",
  "ketbra lArr lang laplacian large larr left leftmodels lg lim liminf limsup ln",
  "log longdiv longleftharpoondown longrightharpoonup lq lrArr lrarr mathbb",
  "mathbf mathbin mathcal mathclose mathfrak mathinner mathit mathnormal mathop",
  "mathopen mathord mathpunct mathrel mathring mathrm mathscr mathsf mathsfit",
  "mathstrut mathtt matrix matrixel matrixelement max medspace mel mesomerism",
  "middle min minuscolon minuscoloncolon mod multimapboth multimapinv natnums",
  "newline noexpand nonumber norm normalsize not notag notni odv odv@next",
  "odv@numerator oiiint oiint oint op operatorname operatorname@",
  "operatornamewithlimits order ordinarycolon outerproduct over overbrace",
  "overbracket overgroup overleftarrow overleftharpoon overleftrightarrow",
  "overline overparen overrightarrow overrightharpoon overset parr",
  "partialderivative pb pdv pdv@next pdv@numerator phase plim plusmn pmb pmod",
  "pod pointint poissonbracket pqty pres@cript prescript principalvalue prod",
  "projlim pu pv qall qand qas qassume qc qcc qcomma qelse qeven qfor qgiven qif",
  "qin qinteger qlet qodd qor qotherwise qq qqtext qquad qsince qthen qty quad",
  "quantity qunless qusing r rArr rang rank rarr ratio real reals relax right rm",
  "rppolint rq scoh scpolint scriptscriptstyle scriptsize scriptstyle sdot sec",
  "sect set sf sfrac sgn sh sin sincoh sinh sixptsize small smallint spades",
  "sqint sqrt stackrel standardstate sub sube substack sum sup supe surd tag",
  "tag@literal tag@paren tan tanh tbinom text textbf textcircled textcolor",
  "textit textmd textnormal textrm textsc textsf textstyle texttt textup tfrac",
  "tg th thetasym thickspace thinspace tilde tiny tr triDash tripleDash",
  "tripleDashBetweenDoubleLine tripleDashOverDoubleLine tripleDashOverLine tt u",
  "uArr uarr underbar underbrace underbracket undergroup underleftarrow",
  "underleftrightarrow underline underparen underrightarrow underset uniDash",
  "up@greek upalpha upand upbeta upchi updelta upepsilon upeta upgamma upiota",
  "upkappa uplambda upmu upnu upomega upomicron upphi uppi uppsi uprho upsigma",
  "uptau uptheta upupsilon upxi upzeta utilde v va var variation varinjlim",
  "varliminf varlimsup varointclockwise varprojlim vb vcentcolon vcenter vdot",
  "vdots vec vectorarrow vectorbold vectorunit verb vqty vu weierp widecheck",
  "widehat wideparen widetilde with xLeftarrow xLeftrightarrow xRightarrow",
  "xhookleftarrow xhookrightarrow xleftarrow xleftharpoondown xleftharpoonup",
  "xleftrightarrow xleftrightharpoons xlongequal xmapsto xrightarrow",
  "xrightharpoondown xrightharpoonup xrightleftharpoons xtofrom",
  "xtwoheadleftarrow xtwoheadrightarrow yields yieldsLeft yieldsLeftRight ~",
].flatMap((line) => line.split(" "));

const neutralised = Object.entries(macros())
  .filter(([, body]) => body === "")
  .map(([name]) => name.slice(1));

// The environments, which are not commands: all of them are drawn.
const ENVIRONMENTS = [
  "array darray matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix matrix* pmatrix*",
  "bmatrix* Bmatrix* vmatrix* Vmatrix* bordermatrix smallmatrix subarray cases",
  "dcases rcases drcases align align* aligned split alignat alignat* alignedat",
  "gathered gather gather* equation equation* multline multline* CD",
].flatMap((line) => line.split(" "));

test("every environment of Temml is one that was looked at", () => {
  const source = readFileSync(SOURCE, "utf8");
  const lists = /defineEnvironment\(\{[\s\S]*?names:\s*(\[[\s\S]*?\])\s*,/g;
  const known = [...source.matchAll(lists)]
    .flatMap(([, list]) => strings(list))
    // What starts with a backslash is inside a diagram, and cannot be written.
    .filter((name) => !name.startsWith("\\"));

  assert.deepEqual(known.sort(), [...ENVIRONMENTS].sort());
});

test("every command of Temml is sorted, and in one list only", () => {
  const known = commands();
  const lists = [...DRAWN, ...neutralised, ...REFUSED.keys()];

  assert.ok(known.size > 500, `${known.size} commands were found`);
  const unsorted = [...known].filter((name) => !lists.includes(name)).sort();
  assert.deepEqual(unsorted, []);
  const twice = lists.filter((name, at) => lists.indexOf(name) !== at);
  assert.deepEqual(twice, []);
  // And the drawn list names nothing that is not there.
  assert.deepEqual(
    DRAWN.filter((name) => !known.has(name)),
    [],
  );
});
