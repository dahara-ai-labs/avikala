// The languages that can be named (#388): the order they are listed in, and what
// is found by what a person types. Nothing here touches the page, so that it can
// be tested by itself.

/**
 * @typedef {object} Entry One language of `GET /api/languages`.
 * @property {string} code
 * @property {string[]} codes
 * @property {string} name In English.
 * @property {string[]} own What it calls itself.
 * @property {string[]} also Other English names.
 * @property {string} [note] Where it cannot be read well yet.
 *
 * @typedef {{ language?: string, several?: true }} Chosen Empty: none is named.
 */

// Ahead of the others, which are listed by their English names.
const FIRST = ["en", "hi", "bn"];

/**
 * In the order of the list: those offered for this document, the one chosen last,
 * English, Hindi, Bengali, then the rest by name.
 *
 * @param {Entry[]} languages
 * @param {string} [last]
 * @param {string[]} [offered]
 */
export function ordered(languages, last, offered = []) {
  const first = [...offered, ...(last ? [last] : []), ...FIRST];
  const rank = (/** @type {Entry} */ one) => {
    const at = first.indexOf(one.code);
    return at < 0 ? first.length : at;
  };
  return [...languages].sort(
    (a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, "en"),
  );
}

/** A name as it is looked for: letter case, the way a letter with a mark is
 * written and the joiners make no difference. @param {string} name */
export const key = (name) =>
  name
    .replace(/[\u200c\u200d]/g, "")
    .trim()
    .normalize("NFC")
    .toLowerCase();

/**
 * Those that what is typed names, or begins to: the ones with a name or a code
 * that begins so before those that hold it further in.
 *
 * @param {Entry[]} languages
 * @param {string} typed
 */
export function found(languages, typed) {
  const sought = key(typed);
  if (!sought) return languages;
  const begins = [];
  const holds = [];
  for (const one of languages) {
    const names = [one.name, ...one.own, ...one.also].map(key);
    if ([...names, ...one.codes].some((name) => name.startsWith(sought)))
      begins.push(one);
    else if (names.some((name) => name.includes(sought))) holds.push(one);
  }
  return [...begins, ...holds];
}

/**
 * What the line of a choice says, as the app says it of a document's.
 *
 * @param {Chosen | undefined} chosen
 * @param {Entry[]} languages
 * @returns {import("../types.js").NamedLanguage}
 */
export function lineOf(chosen, languages) {
  if (chosen?.several) return { several: true };
  const one = languages.find((each) => each.code === chosen?.language);
  if (!one) return {};
  const [own] = one.own;
  return {
    code: one.code,
    name: one.name,
    ...(own ? { own } : {}),
    ...(one.note ? { note: one.note } : {}),
  };
}

/** What the app is told of a choice as a document is given: a code, `several` or
 * `none`. @param {Chosen | undefined} chosen */
export const given = (chosen) =>
  chosen?.several ? "several" : (chosen?.language ?? "none");
