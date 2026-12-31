// What the parts about marks are given of the document view, to show it and to act
// in it. The view keeps the state; they hold none.

/** @typedef {import("../types.js").DocumentShape} DocumentShape */
/** @typedef {import("../types.js").Finding} Finding */
/** @typedef {import("../types.js").FindingKind} FindingKind */
/** @typedef {import("../types.js").PageShape} PageShape */

/**
 * @typedef {"side" | "one"} View
 *
 * @typedef {object} Desk
 * @property {DocumentShape} document
 * @property {View} view
 * @property {(view: View) => string} href The address of a view of this document.
 * @property {Finding[]} findings All that has arrived, in order.
 * @property {boolean} complete Whether every page's findings have arrived.
 * @property {Finding | null} current The mark at hand.
 * @property {(number: number) => PageShape | undefined} read A page, once here.
 * @property {(finding: Finding) => void} go To a mark, with the focus on it.
 * @property {(by: 1 | -1) => void} step To the mark after, or before.
 * @property {(number: number) => void} goToPage
 * @property {(number: number, element: string | undefined) => void} goToPart To a
 *   part that need not be marked, as one that a check could not judge.
 * @property {{ page: number, element: string | undefined } | null} unreached The
 *   part last asked for that is not drawn.
 * @property {boolean} letters Whether single letters are keys (WCAG 2.1.4).
 * @property {(on: boolean) => void} setLetters
 * @property {boolean} unjudged Whether what could not be judged is stepped through.
 * @property {(on: boolean) => void} setUnjudged
 * @property {boolean} listing Whether what was found is shown as a list.
 * @property {(open: boolean) => void} list
 * @property {FindingKind | null} only The one kind the list is narrowed to.
 * @property {(kind: FindingKind | null) => void} narrow
 * @property {{ judged: number, unjudged: number }} listed Where the part of each
 *   list that is drawn starts.
 * @property {(which: "judged" | "unjudged", from: number) => void} show
 * @property {(key: string, at: number) => boolean} drawn Whether an entry of a list
 *   is drawn in full, near what is in sight, or keeps its place empty.
 * @property {() => void} look Draw the entries that are in sight now.
 * @property {() => void} showKeys
 * @property {(() => void) | undefined} nameLanguage Name the document's language,
 *   where it can be.
 * @property {() => void} download Open the files of the document.
 * @property {boolean} marked Whether there are marks to step through.
 * @property {Correcting} [correcting] What can be done with what is chosen (14.8),
 *   where corrections can be kept.
 *
 * @typedef {object} Correcting
 * @property {import("../corrections/offers.js").Offers} offers
 * @property {boolean} editing Whether something is being typed.
 * @property {boolean} lines Whether that is in a field of several lines.
 * @property {false | keyof typeof import("../corrections/actions.js").DONE} done
 *   After a change, while the person is at its place: how far it has got.
 * @property {() => void} change
 * @property {() => void} addRow
 * @property {() => void} addBelow
 * @property {() => void} right Right as read.
 * @property {() => void} undo
 * @property {() => void} redo
 * @property {() => void} takeOut
 * @property {() => void} putBack
 * @property {() => void} save
 * @property {() => void} leave
 * @property {() => void} next To the next mark.
 */

export {};
