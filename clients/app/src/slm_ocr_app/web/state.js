// What the page knows, and what the app says for it. Nothing here touches the page,
// so that it can be tested by itself.

import { needing, summary } from "./marks/model.js";

/**
 * `GET /api/state`, as `slm_ocr_app.shapes.State` writes it. A field that does not
 * apply is absent.
 *
 * @typedef {object} Engine
 * @property {"ready" | "not_answering" | "none"} state
 * @property {string} host
 * @property {boolean} on_this_computer
 * @property {string} [command] What starts an engine that the app would find.
 *
 * @typedef {object} ServerState
 * @property {string} version
 * @property {{ document_bytes: number, pages: number, result_bytes: number }} limits
 * @property {Engine} engine
 *
 * @typedef {{ kind: "asking" } | { kind: "no_key" } | { kind: "gone" }
 *   | { kind: "state", state: ServerState }} Known
 *
 * @typedef {object} Cover The page when no document is open.
 * @property {string[][]} title The headline: its lines, each in the parts that come
 *   into focus one after another.
 * @property {string} lead
 * @property {string} [command]
 * @property {string} [note]
 *
 * @typedef {object} Screen
 * @property {{ sign: "here" | "none", words: string } | null} status
 * @property {string | null} remote Said all the time where the engine is elsewhere.
 * @property {Cover | null} cover
 */

/**
 * A headline as one line of words, as a screen reader is given it.
 *
 * @param {string[][]} title
 */
export function headline(title) {
  return title.map((parts) => parts.join("").trim()).join(" ");
}

/** How long it waits before it asks again for an engine that is not ready. */
const AGAIN = 2000;

/** @param {Engine} engine @returns {Cover} */
function noEngine(engine) {
  const title = [
    ["No ", "engine"],
    ["y", "et."],
  ];
  const reading = "Reading is done by an engine, a program that runs on this computer.";
  if (!engine.command) {
    return {
      title,
      lead: `${reading} Start one at ${engine.host}, and this page will notice; or start the app again with the engine's address in --engine-url.`,
    };
  }
  return {
    title,
    lead: `${reading} Start one in a terminal, and this page will notice.`,
    command: engine.command,
    note: "The first start downloads about 2.3 GB. The samples need none.",
  };
}

/** @param {Engine} engine @returns {Cover} */
function notAnswering(engine) {
  const next = engine.on_this_computer
    ? "An engine that is still starting does not answer yet; this page will notice when it does."
    : "An engine that is still starting does not answer yet; load this page again to ask once more.";
  return {
    title: [["No "], ["ans", "wer."]],
    lead: `Nothing that can read answers at ${engine.host}. ${next}`,
    command: engine.command,
  };
}

/** @param {Engine} engine @returns {Screen} */
function withEngine(engine) {
  const elsewhere = engine.on_this_computer
    ? null
    : `Pictures of the regions of a document go to ${engine.host}.`;
  if (engine.state === "none") {
    return {
      status: { sign: "none", words: "No engine is running." },
      remote: elsewhere,
      cover: noEngine(engine),
    };
  }
  if (engine.state === "not_answering") {
    return {
      status: { sign: "none", words: "The engine does not answer." },
      remote: elsewhere,
      cover: notAnswering(engine),
    };
  }
  return {
    status: elsewhere
      ? null
      : {
          sign: "here",
          words: "Everything is read on this computer, and nothing leaves it.",
        },
    remote: elsewhere,
    cover: {
      title: [
        ["Eng", "ine "],
        ["rea", "dy."],
      ],
      lead: "To see a document beside its text, open a sample below, or start the app with a document and its result.",
      command: "slm-ocr app DOCUMENT --result RESULT.json",
    },
  };
}

/** @param {Known} known @returns {Screen} */
export function screen(known) {
  switch (known.kind) {
    case "state":
      return withEngine(known.state.engine);
    case "no_key":
      return {
        status: null,
        remote: null,
        cover: {
          title: [
            ["No ", "key"],
            ["h", "ere."],
          ],
          lead: "Each start of the app has a key of its own, and this page has none, or an old one. Open the address that the app printed in the terminal.",
        },
      };
    case "gone":
      return {
        status: null,
        remote: null,
        cover: {
          title: [["Stop", "ped."]],
          lead: "The app does not answer. Run slm-ocr app again, and open the address it prints.",
        },
      };
    default:
      return { status: null, remote: null, cover: null };
  }
}

/**
 * In how many milliseconds to ask again, or null to leave it. Only for an engine on
 * this computer: asking one elsewhere can start a machine that costs money.
 *
 * @param {Known} known
 * @returns {number | null}
 */
export function askAgainIn(known) {
  if (known.kind !== "state") return null;
  const { engine } = known.state;
  return engine.on_this_computer && engine.state !== "ready" ? AGAIN : null;
}

/** @typedef {import("./types.js").Counts} Counts */
/** @typedef {import("./types.js").Check} Check */

const WORDS = "No One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve".split(
  " ",
);

/** A small number as a headline says it. @param {number} count */
export const inWords = (count) => WORDS[count] ?? String(count);

/** The places a person should look at. What could not be judged claims nothing, and
 * is not among them. @param {Counts} counts */
export const places = (counts) =>
  counts.failed + counts.doubtful + counts.does_not_add_up;

/** @param {string} name */
const lower = (name) => name.charAt(0).toLowerCase() + name.slice(1);

/** The checks that could not run, or did not look at all they should have, each
 * with why. @param {Check[]} checks */
export const unchecked = (checks) => checks.filter((check) => check.state !== "done");

/** Each of them as a sentence or two. @param {Check[]} missed */
const notLooked = (missed) =>
  missed.map((check) => `${lower(check.name)}. ${check.why ?? ""}`.trim());

/** What is said instead, with nothing found yet, of one not read to its end.
 * @type {Record<Exclude<import("./types.js").DocumentState, "finished">, string>} */
const UNENDED = {
  waiting: "Not read yet",
  opening: "Not read yet",
  reading: "Still reading",
  stopped: "Reading was stopped",
  failed: "Not read to its end",
};

/**
 * The checks once something was changed: none has run again on what was changed,
 * which is listed as not checked, with those that ran on what was read.
 *
 * @param {Check[]} checks
 * @returns {Check[]}
 */
export function sinceChanged(checks) {
  const ran = checks.filter((check) => check.state === "done");
  const why = ran.length
    ? `Not run again since you changed it: ${ran.map((check) => lower(check.name)).join("; ")}.`
    : "No check has run on it.";
  return [
    ...checks,
    { id: "changed", name: "What you changed", state: "could_not_run", why },
  ];
}

/**
 * What can be said of a document that was read: what needs a look, or else that no
 * problem was found, and with what was checked; a check that could not run first.
 * Never that anything is correct, and that no problem was found only of a document
 * that was read to its end.
 *
 * @param {{ state: import("./types.js").DocumentState, findings: Counts,
 *   checks: Check[], dealt?: { changed: number, left: number } }} document
 *   `findings` counts what still needs a look, and `dealt` what a person has
 *   answered.
 * @returns {{ head: string, text: string, first: boolean }} `first` where there is a
 *   place to show first.
 */
export function verdict({ state, findings, checks, dealt }) {
  const count = places(findings);
  const missed = unchecked(checks);
  const unjudged = findings.could_not_be_judged;
  const judged = unjudged
    ? `${unjudged} ${unjudged === 1 ? "place" : "places"} could not be judged.`
    : "";
  const short =
    state === "finished"
      ? ""
      : state === "waiting" || state === "opening"
        ? "Nothing has been read to its end yet."
        : "The document has not been read to its end.";
  const join = (/** @type {string[]} */ ...said) => said.filter(Boolean).join(" ");
  const done = answered(dealt);
  if (count > 0) {
    const head = needing(count, findings.failed, inWords(count));
    // Where none of them was read, the headline has said so.
    const told = count === findings.failed ? "" : `${summary(findings)}.`;
    const not = missed.length
      ? `Not everything was checked: ${notLooked(missed).join(" ")}`
      : "";
    return { head, text: join(short, not, told, done, judged), first: true };
  }
  const ran = checks.filter((check) => check.state === "done");
  const looked = ran.length
    ? `What was checked: ${ran.map((check) => lower(check.name)).join("; ")}.`
    : "";
  // A check that did not run, on the changes above all, is said first.
  if (missed.length) {
    const not = notLooked(missed).map((said) => `Not checked: ${said}`);
    const all = done && state === "finished" ? "Every mark is dealt with." : "";
    return {
      head: "Not everything was checked",
      text: join(short, ...not, all, done, judged, looked),
      first: false,
    };
  }
  if (done && state === "finished") {
    return {
      head: "Every mark is dealt with",
      text: join(done, judged),
      first: false,
    };
  }
  // A place that could not be judged is as open as a check that did not run.
  if (unjudged) {
    const them = unjudged === 1 ? "it" : "them";
    return {
      head: `${inWords(unjudged)} ${unjudged === 1 ? "place" : "places"} could not be judged`,
      text: join(short, `Nothing is claimed about ${them}.`, looked),
      first: false,
    };
  }
  if (state !== "finished") {
    return {
      head: UNENDED[state],
      text: join(short, done, "What was not read was not checked."),
      first: false,
    };
  }
  return {
    head: "No problem found",
    text: join(looked, "A mistake that these checks cannot see is still possible."),
    first: false,
  };
}

/** What a person has answered, in words.
 * @param {{ changed: number, left: number } | undefined} dealt */
function answered(dealt) {
  const { changed = 0, left = 0 } = dealt ?? {};
  if (!changed && !left) return "";
  const said = [
    changed ? `${changed} changed` : "",
    left ? `${left} left as read` : "",
  ].filter(Boolean);
  return `${said.join(", ")}.`;
}

/**
 * Where a document of the list stands, in a few words.
 *
 * @param {{ state: import("./types.js").DocumentState, findings: Counts,
 *   checks: Check[], corrected?: { changed: number, left: number },
 *   unsaved?: boolean }} listed `corrected` counts what a person has changed and
 *   left as read, and `unsaved` says that this browser holds changes of the
 *   document that are not saved, so that nothing is said of its checks.
 */
export function listedWords(listed) {
  if (listed.state === "failed") return "Not opened";
  if (listed.state === "waiting" || listed.state === "opening") return "Opening";
  const count = places(listed.findings);
  const unjudged = listed.findings.could_not_be_judged;
  const ended = listed.state === "finished";
  const { changed = 0, left = 0 } = listed.corrected ?? {};
  const marked = `${count} ${count === 1 ? "place" : "places"} marked`;
  // What the app keeps is behind what a person has done: it can be told only that
  // something was marked.
  if (listed.unsaved)
    return [
      ended ? "" : UNENDED[/** @type {keyof typeof UNENDED} */ (listed.state)],
      count ? marked : "",
      "Changes not saved yet",
    ]
      .filter(Boolean)
      .join(". ");
  // Everything that is left open, so that "No problem found" stands only alone.
  const open = [
    ended ? "" : UNENDED[/** @type {keyof typeof UNENDED} */ (listed.state)],
    // Which of the marks are answered is not known here.
    !count ? "" : changed || left ? marked : needing(count, listed.findings.failed),
    unchecked(listed.checks).length ? "Not everything was checked" : "",
    unjudged
      ? `${unjudged} ${unjudged === 1 ? "place" : "places"} could not be judged`
      : "",
    left ? `${left} left as read` : "",
    changed ? "Changed by you, not checked since" : "",
  ].filter(Boolean);
  if (!ended) {
    // While it is read, one word of that is enough.
    open[0] = listed.state === "reading" ? "Reading" : open[0];
  }
  return open.join(". ") || "No problem found";
}

/** @type {Record<import("./types.js").DocumentError["code"], (name: string) => string>} */
const REFUSED = {
  document_too_large: (name) => `${name} is too large`,
  unsupported_document_type: (name) => `${name} is not a PDF or a picture`,
  unreadable_document: (name) => `${name} cannot be opened`,
  too_many_pages: (name) => `${name} has too many pages`,
  processing_failed: (name) => `${name} could not be opened`,
  result_too_large: (name) => `The result of ${name} is too large`,
  result_invalid: (name) => `${name} has no result`,
  result_mismatch: (name) => `The result is not of ${name}`,
};

/**
 * @param {string} name
 * @param {import("./types.js").DocumentError} error
 * @returns {{ title: string, lead: string }}
 */
export function refusal(name, { code, message }) {
  return { title: (REFUSED[code] ?? REFUSED.processing_failed)(name), lead: message };
}
