// What the page knows, and what the shell says for it. Nothing here touches the
// page, so that it can be tested by itself.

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
    note: "The first start downloads about 2.3 GB.",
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
      lead: "This version of the app cannot open a document yet.",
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
