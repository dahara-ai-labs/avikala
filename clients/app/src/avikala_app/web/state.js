// What the page knows, and what the app says for it. Nothing here touches the page,
// so that it can be tested by itself.

import { needing, summary } from "./marks/model.js";

/**
 * `GET /api/engine`: where the engine is, said without asking it.
 *
 * @typedef {object} EngineAt
 * @property {string} host
 * @property {boolean} on_this_computer
 */

/**
 * `GET /api/state`, as `avikala_app.shapes.State` writes it. A field that does not
 * apply is absent.
 *
 * @typedef {object} Engine
 * @property {"ready" | "starting" | "not_answering" | "none" | "other"} state
 * @property {string} host
 * @property {boolean} on_this_computer
 * @property {string} [command] What sets up an engine that the app can start.
 * @property {number} [command_download_bytes] What that downloads.
 * @property {boolean} [starts_itself] No engine listens, and the app starts the one
 *   set up here for the first document.
 *
 * @typedef {object} ServerState
 * @property {string} version
 * @property {{ document_bytes: number, pages: number, result_bytes: number }} limits
 * @property {Engine} engine
 * @property {"until_deleted" | "until_stopped"} [keeps]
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
 * @property {boolean} [choose] A file can be chosen here.
 *
 * @typedef {object} Screen
 * @property {{ sign: "here" | "none", words: string } | null} status
 * @property {string | null} remote Said all the time where the engine is elsewhere.
 * @property {Cover | null} cover
 * @property {"until_deleted" | "until_stopped"} [keeps] How long what is taken in
 *   is kept.
 */

// In a headline, where a phone breaks its line.
export const BREAK = "|";

/**
 * A headline as one line of words, as a screen reader is given it.
 *
 * @param {string[][]} title
 */
export function headline(title) {
  const line = (/** @type {string[]} */ parts) =>
    parts.filter((part) => part !== BREAK).join("");
  return title.map((parts) => line(parts).trim()).join(" ");
}

/** How long it waits before it asks again for an engine that is not ready. */
const AGAIN = 2000;

// A limit is said as the round number it was chosen as, "100 MB", and is that many
// MiB, a little more.
const MIB = 1024 ** 2;

/** A limit on a file's size, as it is said. @param {number} limit */
export const limitWords = (limit) => `${Math.floor(limit / MIB)} MB`;

/** A download's size, as a person reads it. @param {number} bytes */
export const sized = (bytes) =>
  bytes < 1e9 ? `${Math.round(bytes / 1e6)} MB` : `${(bytes / 1e9).toFixed(1)} GB`;

/** @param {Engine} engine @returns {Cover} */
function noEngine(engine) {
  const title = [
    ["No ", "engine"],
    ["y", "et."],
  ];
  const reading = "Reading is done by an engine, a program that runs on this computer.";
  // Where no engine was named, and what listens there is not one to read with.
  const other = `Something else listens at ${engine.host}, and nothing is sent to it: it does not say that it serves the model that documents are read with.`;
  const taken = engine.state === "other";
  if (!engine.command) {
    const lead = taken
      ? `${other} Stop it, or start the app again with the engine's address in --engine-url.`
      : `${reading} Start one at ${engine.host}, and this page will notice; or start the app again with the engine's address in --engine-url.`;
    return { title, lead };
  }
  return {
    title,
    lead: `${taken ? other : reading} Set one up once in a terminal, and this page will notice.`,
    command: engine.command,
    note: engine.command_download_bytes
      ? `It downloads about ${sized(engine.command_download_bytes)}. The samples need none.`
      : undefined,
  };
}

/** @param {Engine} engine @returns {Cover} */
function starting(engine) {
  const next = engine.on_this_computer
    ? "This page goes on by itself once it is ready."
    : "Load this page again to ask once more.";
  return {
    title: [
      ["The en", "gine ", BREAK, "is"],
      ["start", "ing."],
    ],
    lead: `An engine loads its model before it can read. ${next}`,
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

/** @param {ServerState["limits"]} limits @returns {Cover} */
function dropHere(limits) {
  return {
    title: [
      ["Dr", "op a"],
      ["docu", "ment ", BREAK, "here."],
    ],
    lead: "",
    choose: true,
    note: `PDF, PNG or JPEG, up to ${limitWords(limits.document_bytes)} and ${limits.pages.toLocaleString("en-US")} pages.`,
  };
}

/** @param {ServerState} state @returns {Screen} */
function withEngine({ engine, limits, keeps }) {
  const elsewhere = engine.on_this_computer
    ? null
    : `Pictures of the regions of a document go to ${engine.host}.`;
  if (engine.state === "none" && engine.starts_itself) {
    return {
      status: {
        sign: "here",
        words:
          "Everything is read on this computer. The engine starts with your first document.",
      },
      remote: null,
      cover: dropHere(limits),
      keeps,
    };
  }
  if (engine.state === "none" || engine.state === "other") {
    return {
      status: { sign: "none", words: "No engine is running." },
      remote: elsewhere,
      cover: noEngine(engine),
      keeps,
    };
  }
  if (engine.state === "starting") {
    return {
      status: { sign: "none", words: "The engine is starting." },
      remote: elsewhere,
      cover: starting(engine),
      keeps,
    };
  }
  if (engine.state === "not_answering") {
    return {
      status: { sign: "none", words: "The engine does not answer." },
      remote: elsewhere,
      cover: notAnswering(engine),
      keeps,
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
    cover: dropHere(limits),
    keeps,
  };
}

/**
 * @param {Known} known
 * @param {string} [app] How the app is started where the page came from.
 * @returns {Screen}
 */
export function screen(known, app = "avikala app") {
  switch (known.kind) {
    case "state":
      return withEngine(known.state);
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
          lead: `The app does not answer. Run ${app} again, and open the address it prints.`,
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
  if (engine.starts_itself) return null; // A document can be given now.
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

const NONE_IN_CHECKED = "No problem found in what was checked";

/** @param {string} name */
const lower = (name) => name.charAt(0).toLowerCase() + name.slice(1);

/** The checks that could not run, or did not look at all they should have, each
 * with why; but for the quiet ones. @param {Check[]} checks */
export const unchecked = (checks) =>
  checks.filter((check) => check.state !== "done" && !check.quiet);

/** What is said of a quiet one, as of a reading made before the app could tell how
 * sure the reader was. @param {Check} check */
export const quietLine = (check) =>
  check.again
    ? "Whether the reader was sure was not checked: read before this was possible. Read it again to have it."
    : `Not checked: ${lower(check.name)}.`;

// What is said of a check that ran, but not on everything, where plainer words than
// its name can say it.
/** @type {Record<string, string>} */
const IN_PART = {
  lost_column: "Not every table could be checked for a lost column.",
  unsure_reading: "Not every part could be judged for how sure the reader was.",
  tables: "Not every table could be checked.",
};

/** That a check did not look at all it should have, and at how much of it: not at
 * all, or in part. @param {Check} check */
export function missedHead(check) {
  // What did not run again is said in full where its reason stands.
  // So is that no sums were checked.
  if (check.id === "changed" || check.id === "totals") return "";
  if (check.state !== "incomplete") return `Not checked: ${lower(named(check))}.`;
  return Object.hasOwn(IN_PART, check.id)
    ? IN_PART[check.id]
    : `Checked only in part: ${lower(named(check))}.`;
}

/** A check's name where it is said not to have run: that of the check of what was
 * read says what is so, and would then read as the opposite.
 * @param {Check} check */
const named = (check) =>
  check.id === "reading" ? "Whether every part found was read" : check.name;

/** The same, with why. @param {Check} check */
const missedWords = (check) => `${missedHead(check)} ${check.why ?? ""}`.trim();

/** Of checks beside what needs a look: those that did not run in one sentence or
 * two, and each that ran in part. @param {Check[]} missed */
function notAll(missed) {
  const not = missed
    .filter(
      (check) =>
        check.state === "could_not_run" && !["changed", "totals"].includes(check.id),
    )
    .map((check, at) =>
      `${at ? named(check) : lower(named(check))}. ${check.why ?? ""}`.trim(),
    );
  const changed = missed.find((check) => check.id === "changed");
  const totals = missed.find((check) => check.id === "totals");
  return [
    totals?.why ?? "",
    not.length ? `Not everything was checked: ${not.join(" ")}` : "",
    changed?.why ?? "",
    ...missed
      .filter((check) => check.state === "incomplete" && check.id !== "totals")
      .map(missedWords),
  ]
    .filter(Boolean)
    .join(" ");
}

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
 * What is said of the places that a check could not judge and that are not
 * marked: one line for the whole document, or nothing.
 *
 * @param {Check} check
 */
export function unjudgedWords({ unjudged = [] }) {
  if (!unjudged.length) return "";
  // One part may be named under more than one rule.
  const parts = new Set(unjudged.map((place) => `${place.page} ${place.element}`)).size;
  const count = parts.toLocaleString("en-US");
  // Of a part that holds several tables, how many were not looked at is not known.
  if (unjudged.some((place) => place.several)) {
    const many = parts === 1 ? "part" : "parts";
    return `Tables in ${count} ${many} were not checked for a lost column.`;
  }
  const small = unjudged.every((place) => place.rule === "small_table") ? "small " : "";
  const were = parts === 1 ? "table was" : "tables were";
  return `${count} ${small}${were} not checked for a lost column.`;
}

// How a check is named where it did not run again on what was changed; another is
// named by what it is called.
/** @type {Record<string, string>} */
const NOT_AGAIN = {
  reading: "the check that every part found was read",
  tables: "the check of tables’ shape and totals",
  lost_column: "the check for a lost column",
  language_script: "the check of the text’s script",
  unsure_reading: "the check of the reader’s certainty",
};

/** @param {Check} check */
const againName = ({ id, name }) => {
  // Of one that found no stated total, the shape alone was looked at.
  if (id === "tables" && name === SHAPE) return "the check of tables’ shape";
  return Object.hasOwn(NOT_AGAIN, id) ? NOT_AGAIN[id] : `the check “${name}”`;
};

// The check of tables where it found no stated total, and, after it, where it did
// with how many: of the reading, and not of what was changed since.
const SHAPE = "Shape of tables";
const COUNTED = `${SHAPE} and their stated totals (`;

/** @param {Check} check */
const uncounted = (check) => {
  if (check.id === "totals") return { ...check, why: noTotalAsRead(check) };
  return check.id === "tables" && check.name.startsWith(COUNTED)
    ? { ...check, name: "Shape and stated totals of tables" }
    : check;
};

// After a change a total may be recognised that was not before.
/** @param {Check} check */
const noTotalAsRead = ({ state }) =>
  state === "incomplete"
    ? "In some of its tables no stated total was recognised as they were read."
    : "No stated total was recognised in its tables as they were read.";

/** @param {string} text */
const sentence = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/** Which of the checks that ran have not run again on what was changed, as
 * sentences. @param {Check[]} ran @param {boolean} partly Whether the check of
 * tables ran again on a part of it. */
function notAgain(ran, partly) {
  const inPart = partly ? ran.filter((check) => check.id === "tables") : [];
  const names = ran.filter((check) => !inPart.includes(check)).map(againName);
  const all =
    names.length > 1
      ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`
      : names[0];
  return [
    all ? `${sentence(all)} did not run again on what you changed.` : "",
    ...inPart.map(
      (check) =>
        `${sentence(againName(check))} did not run on all of what you changed.`,
    ),
  ]
    .filter(Boolean)
    .join(" ");
}

/**
 * The checks once something was changed: what has not run again on what was
 * changed is listed as not checked, with those that ran on what was read. Where
 * every change is of a table that was checked again, the check of tables has run,
 * and no part that was read can have become unread by it.
 *
 * @param {Check[]} checks
 * @param {boolean} [again] Whether every change was checked again.
 * @param {boolean} [partly] Whether some of them were.
 * @returns {Check[]}
 */
export function sinceChanged(checks, again = false, partly = false) {
  const said = checks.map(uncounted);
  const ran = said.filter(
    (check) =>
      check.state !== "could_not_run" &&
      // What it says of the sums is of the check of tables, not a check by itself.
      check.id !== "totals" &&
      !(again && ["tables", "reading"].includes(check.id)),
  );
  if (again && !ran.length) return said;
  const why = ran.length
    ? notAgain(ran, partly)
    : "What you changed was not checked. No check has run on it.";
  return [
    ...said,
    { id: "changed", name: "What you changed", state: "could_not_run", why },
  ];
}

/** @typedef {{ changed: number, left: number, lost?: number, edited?: boolean }} Dealt
 * What a person has answered, how many sums their changes left without an answer,
 * and whether they changed anything. */

/**
 * What can be said of a document that was read: what needs a look, or else that no
 * problem was found, and with what was checked; a check that could not run first.
 * Never that anything is correct, and that no problem was found only of a document
 * that was read to its end, and whose words a check or a person here can be
 * thought to read: of another the app sends its `caution` instead.
 *

 * @typedef {{ state: import("./types.js").DocumentState, findings: Counts,
 *   checks: Check[], dealt?: Dealt, caution?: import("./types.js").Caution,
 *   unsure?: import("./types.js").MuchUnsure[],
 *   pages?: number | object[]  }} Said `findings` counts what still needs a look, and `dealt`
 *   what a person has answered.
 *
 * @param {Said} document
 * @returns {{ head: string, text: string, first: boolean }} `first` where there is a
 *   place to show first.
 */
export function verdict(document) {
  const found = concluded(document);
  // What a new reading would add is said beside the headline too.
  const again = document.checks.filter((check) => check.again).map(quietLine);
  return again.length
    ? { ...found, text: [found.text, ...again].filter(Boolean).join(" ") }
    : found;
}

/**
 * What stands as the headline while the reader was not sure of much, of those
 * marks that say so and are still open.
 *
 * @param {import("./types.js").MuchUnsure[] | undefined} marks
 * @param {number | object[]} [pages] Of the document.
 */
function muchUnsure(marks, pages = 0) {
  if (!marks?.length) return undefined;
  const all = typeof pages === "number" ? pages : pages.length;
  const numbers = [...new Set(marks.map((mark) => mark.page))];
  let what = `${numbers.length} pages`;
  if (numbers.includes(undefined)) what = "this document";
  else if (all === 1) what = "this page";
  else if (numbers.length === 1) what = `page ${numbers[0]}`;
  return `The reader was not sure of much of ${what}`;
}

/** @param {Said} document */
function concluded({ state, findings, checks, dealt, caution, unsure, pages }) {
  const count = places(findings);
  const missed = unchecked(checks).filter((check) => !stillCounted(check, caution));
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
  // What a check could not judge and is not marked for: with these, that no
  // problem was found is said only of what was checked.
  const unseen = join(...checks.map(unjudgedWords));
  if (count > 0) {
    const much = muchUnsure(unsure, pages);
    // Where the reader was not sure of much, that is the headline, and the
    // count is said under it.
    const head = much ?? needing(count, findings.failed, inWords(count));
    // Where none of them was read, the headline has said so.
    const told = !much && count === findings.failed ? "" : `${summary(findings)}.`;
    const compare = much ? "Compare it with the page." : "";
    return {
      head,
      text: join(
        compare,
        caution?.counting ? "The letters are still being checked." : "",
        short,
        notAll(missed),
        told,
        done,
        judged,
        unseen,
      ),
      first: true,
    };
  }
  // Until the letters are counted nothing is concluded: more may yet be marked.
  if (caution?.counting && !missed.length)
    return { head: caution.head, text: join(short, done, unseen), first: false };
  const ran = checks.filter((check) => check.state === "done");
  const looked = ran.length
    ? `What was checked: ${ran.map((check) => lower(check.name)).join("; ")}.`
    : "";
  // A check that did not run, on the changes above all, is said first; and then not
  // every mark is said to be dealt with, as there may be more to mark.
  if (missed.length) {
    const not = missed.map(missedWords);
    return {
      head: "Not everything was checked",
      text: join(short, ...not, done, judged, looked, unseen),
      first: false,
    };
  }
  if (done && state === "finished" && !dealt?.lost) {
    return {
      head: "Every mark is dealt with",
      text: join(done, judged, unseen, caution?.text ?? ""),
      first: false,
    };
  }
  // A place that could not be judged is as open as a check that did not run.
  if (unjudged) {
    const them = unjudged === 1 ? "it" : "them";
    return {
      head: `${inWords(unjudged)} ${unjudged === 1 ? "place" : "places"} could not be judged`,
      text: join(done, short, `Nothing is claimed about ${them}.`, looked, unseen),
      first: false,
    };
  }
  if (state !== "finished") {
    return {
      head: UNENDED[state],
      text: join(short, done, "What was not read was not checked.", unseen),
      first: false,
    };
  }
  // The caution says more than this, and in its place.
  const caveat = caution
    ? ""
    : "A mistake that these checks cannot see is still possible.";
  // Of a document that a person has changed, it is never said that no problem
  // was found: the figures are theirs.
  if (dealt?.edited)
    return {
      head: "Checked again",
      text: join(
        "With your changes, these checks found nothing.",
        caution?.text ?? "",
        looked,
        unseen,
        caveat,
      ),
      first: false,
    };
  return {
    head: caution?.head ?? (unseen ? NONE_IN_CHECKED : "No problem found"),
    text: join(caution?.text ?? "", looked, unseen, caveat),
    first: false,
  };
}

/** Whether it is the check of the language, which is only not done yet.
 * @param {Check} check @param {import("./types.js").Caution | undefined} caution */
const stillCounted = (check, caution) =>
  Boolean(caution?.counting) && check.id === "language_script";

/** What a person has answered, in words.
 * @param {Dealt | undefined} dealt */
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
 *   checks: Check[], pages?: number, pages_read?: number, pages_in_part?: number,
 *   corrected?: { changed: number, left: number }, unsaved?: boolean,
 *   earlier?: boolean, caution?: import("./types.js").Caution,
 *   unsure?: import("./types.js").MuchUnsure[] }} listed Its
 *   pages where it is read here; `corrected` counts what a person has changed and
 *   left as read, and `unsaved` says that this browser holds changes of the
 *   document that are not saved, so that nothing is said of its checks.
 */
export function listedWords(listed) {
  const { state, pages = 0, pages_read: read = 0, pages_in_part: part = 0 } = listed;
  if (state === "opening") return "Opening";
  if (state === "waiting") return "Waiting for its turn";
  const noun = pages === 1 ? "page" : "pages";
  let of = `${read} of ${pages} ${noun} read`;
  if (part) {
    of = pages === 1 ? "part of 1 page read" : `${of}, ${part} in part`;
  }
  // How far it came, of one that was not read to its end.
  let came = "";
  if (state === "failed") {
    if (!pages) return "Not opened";
    came = `The reading stopped, ${of}`;
  }
  if (state === "reading")
    came = pages ? `Being read, ${read} of ${pages} ${noun}` : "Reading";
  if (state === "stopped") came = pages ? `Stopped, ${of}` : UNENDED.stopped;
  const count = places(listed.findings);
  const unjudged = listed.findings.could_not_be_judged;
  const { changed = 0, left = 0 } = listed.corrected ?? {};
  const marked = `${count} ${count === 1 ? "place" : "places"} marked`;
  // What the app keeps is behind what a person has done: it can be told only that
  // something was marked.
  if (listed.unsaved)
    return [came, count ? marked : "", "Changes not saved yet"]
      .filter(Boolean)
      .join(". ");
  const before = listed.earlier
    ? "Changes of an earlier reading are not on this one"
    : "";
  // Everything that is left open, so that "No problem found" stands only alone.
  const open = [
    came,
    count ? (muchUnsure(listed.unsure, pages) ?? "") : "",
    // Which of the marks are answered is not known here.
    !count ? "" : changed || left ? marked : needing(count, listed.findings.failed),
    unchecked(listed.checks).some((check) => !stillCounted(check, listed.caution))
      ? "Not everything was checked"
      : "",
    unjudged
      ? `${unjudged} ${unjudged === 1 ? "place" : "places"} could not be judged`
      : "",
    left ? `${left} left as read` : "",
    changed ? "Changed by you" : "",
    before,
  ].filter(Boolean);
  const clear =
    listed.caution?.head ??
    (listed.findings.gathered ? NONE_IN_CHECKED : "No problem found");
  return open.join(". ") || clear;
}

/** @param {string} name */
const notOpened = (name) => `${name} could not be opened`;

// The headlines of the ways a document is not opened; one that could not be read
// is said in the panel of its own (reading/words.js).
/** @type {Partial<Record<import("./types.js").DocumentError["code"], (name: string) => string>>} */
const REFUSED = {
  document_too_large: (name) => `${name} is too large`,
  unsupported_document_type: (name) => `${name} is not a PDF or a picture`,
  unreadable_document: (name) => `${name} cannot be opened`,
  too_many_pages: (name) => `${name} has too many pages`,
  processing_failed: notOpened,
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
  return { title: (REFUSED[code] ?? notOpened)(name), lead: message };
}
