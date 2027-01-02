// What the calls of the app's interface carry, as `avikala_app.shapes` writes it
// ("The shapes" of the milestone 14 breakdown). A field that does not apply is
// absent, and one that is not known here is ignored. The sample recordings are held
// to these types and to the app's own models.

/**
 * @typedef {object} HeldBack Changes that a new reading would start without, for
 *   which the app waits with it until the person says so.
 * @property {number} changed
 * @property {number} left
 * @property {true} [unknown] The file of the changes cannot be read.
 */

/**
 * @typedef {"library" | "opened" | "recording"} SourceName
 * @typedef {"waiting" | "opening" | "reading" | "finished" | "stopped" | "failed"}
 *   DocumentState
 * @typedef {"failed" | "doubtful" | "does_not_add_up" | "could_not_be_judged"}
 *   FindingKind
 *
 * @typedef {object} DocumentError Why a document is failed.
 * @property {"document_too_large" | "unsupported_document_type"
 *   | "unreadable_document" | "too_many_pages" | "processing_failed"
 *   | "result_too_large" | "result_invalid" | "result_mismatch"
 *   | "no_engine" | "engine_not_answering" | "engine_stopped"
 *   | "engine_wrong_model" | "engine_not_started" | "layout_model_missing"} code
 * @property {string} message
 * @property {string} [command] What to run in a terminal to put it right.
 *
 * @typedef {object} ReadBy
 * @property {string} recogniser
 * @property {"two-stage" | "single-stage"} shape
 * @property {string} [engine_at] The host of the engine that read it, where that
 *   is on this computer and the app did not start it.
 *
 * @typedef {object} DocumentPage
 * @property {number} number From 1.
 * @property {number} width
 * @property {number} height
 * @property {"point" | "pixel"} unit
 * @property {"waiting" | "reading" | "done" | "failed"} state
 * @property {true} [in_part] Of a `failed` page: some of it was read.
 *
 * @typedef {Record<FindingKind, number> & { gathered?: number }} Counts `gathered`
 *   counts the places said under their check, which are in no kind.
 *
 * @typedef {object} Unjudged A place that a check could not judge, said under the
 *   check and not marked.
 * @property {number} page
 * @property {string} [element]
 * @property {number} [block]
 * @property {number} [table] Which of the page's tables, from 1.
 * @property {true} [several] The element holds more than one table.
 * @property {string} rule
 * @property {true} [named] Named by its place without being asked for.
 * @property {string} reason
 *
 * @typedef {object} Check
 * @property {string} id
 * @property {string} name
 * @property {"done" | "incomplete" | "could_not_run"} state
 * @property {string} [why]
 * @property {Unjudged[]} [unjudged] In a document, not in the list of them.
 * @property {true} [quiet] Listed among what was not checked, and not said as a
 *   check that failed.
 * @property {true} [again] Of a quiet one: reading the document again would have
 *   it checked.
 *
 * @typedef {object} Caution What stands where "No problem found" would promise
 *   too much.
 * @property {string} head
 * @property {string} text
 * @property {true} [counting] The letters are still being counted: the app is
 *   asked again.
 *
 * @typedef {object} NamedLanguage What the line of a document's language says.
 * @property {string} [code]
 * @property {string} [name] In English.
 * @property {string} [own] What it calls itself, where it is written otherwise.
 * @property {string} [note] What is to be known of one that cannot be read well.
 * @property {true} [several] In more than one language.
 * @property {true} [waiting] Chosen, and not yet the document's: what was typed
 *   is on its way to the disk. The page alone says it.
 * @property {true} [latin] A remembered language was taken not to be this
 *   document's, as nearly all of it is in Latin letters.
 *
 * @typedef {object} Question That the text is in two kinds of letters and no
 *   language is named.
 * @property {string[]} scripts The one with the most letters first.
 * @property {string[]} languages The codes of those to offer.
 * @property {string[]} likely The first of each script.
 *
 * @typedef {object} DocumentShape `GET /api/documents/{id}`.
 * @property {string} id
 * @property {string} name
 * @property {SourceName} source
 * @property {true} [made_up]
 * @property {DocumentState} state
 * @property {DocumentError} [error]
 * @property {"person" | "app"} [stopped_by]
 * @property {string} [sent_to] The host that pictures of its regions go to.
 * @property {number} revision
 * @property {number[]} changed
 * @property {ReadBy} [read_by]
 * @property {boolean} [engine_starting] Being read, and the app's own engine is
 *   not yet there.
 * @property {true} [kept_whole] A new reading did not come to its end, and what is
 *   shown is still the whole result of the one before.
 * @property {string} [reading] Names the reading shown, of one of the app's own: a
 *   call to read it again sends it back.
 * @property {true} [given_again] The file was given again and the kept reading was
 *   opened.
 * @property {number} [parts_not_read] Parts found and not read, as the reading
 *   ended.
 * @property {DocumentPage[]} pages
 * @property {Counts} findings
 * @property {Check[]} checks
 * @property {NamedLanguage} [language] Absent for a sample.
 * @property {Question} [asks]
 * @property {Caution} [caution]
 * @property {MuchUnsure[]} [unsure] The marks that say that the reader was not
 *   sure of much of a page or of the document.
 *
 * @typedef {{ id: string, page?: number }} MuchUnsure Without a page, it is of
 *   the whole document.
 *
 * @typedef {object} Listed One document of `GET /api/documents`.
 * @property {string} id
 * @property {string} name
 * @property {SourceName} source
 * @property {true} [made_up]
 * @property {DocumentState} state
 * @property {DocumentError} [error]
 * @property {"person" | "app"} [stopped_by]
 * @property {ReadBy} [read_by]
 * @property {number} pages
 * @property {number} [pages_read] For a document read here.
 * @property {number} [pages_in_part] Of those not read, the ones read in part.
 * @property {Counts} findings
 * @property {Check[]} checks
 * @property {{ changed: number, left: number }} [corrected] What a person has
 *   changed and left as read.
 * @property {true} [earlier] Changes of an earlier reading are not on this one,
 *   and their list has not been closed.
 * @property {Caution} [caution]
 * @property {MuchUnsure[]} [unsure] The marks that say that the reader was not
 *   sure of much of a page or of the document.
 *
 * @typedef {{ text: string } | { math: string }} Run
 *
 * @typedef {{ kind: "text", heading?: number, runs: Run[], source?: string }} TextBlock
 * @typedef {{ kind: "code", text: string }} CodeBlock
 * @typedef {{ kind: "formula", latex: string }} FormulaBlock
 * @typedef {{ kind: "source", text: string, why: string }} SourceBlock
 *
 * @typedef {object} Cell
 * @property {number} row
 * @property {number} column
 * @property {string} text
 * @property {true} [header]
 * @property {number} [row_span]
 * @property {number} [column_span]
 * @property {CellPart[]} [parts] Where some of it is raised, lowered or struck out,
 *   all of it in pieces; `text` says the same with the marks in plain signs.
 *
 * @typedef {object} CellPart
 * @property {string} text
 * @property {"raised" | "lowered"} [position]
 * @property {true} [struck]
 *
 * @typedef {object} Table
 * @property {number} rows
 * @property {number} columns
 * @property {number} header_rows
 * @property {string} [caption]
 * @property {Cell[]} cells
 *
 * @typedef {{ kind: "table", table: Table }} TableBlock
 *
 * @typedef {TextBlock | CodeBlock | FormulaBlock | TableBlock | SourceBlock} Block
 *
 * @typedef {"title" | "section_heading" | "paragraph" | "list_item" | "table"
 *   | "formula" | "figure" | "caption" | "page_header" | "page_footer"
 *   | "page_number" | "footnote" | "code" | "other"} ElementKind
 *
 * @typedef {object} Element
 * @property {string} id A string of the result: shown, and never an id, class or
 *   address of the web page (C310).
 * @property {ElementKind} type
 * @property {string} [label]
 * @property {[number, number, number, number]} box
 * @property {"waiting" | "succeeded" | "failed"} status
 * @property {string} [error]
 * @property {true} [whole_page]
 * @property {Block[]} blocks
 *
 * @typedef {object} Finding
 * @property {string} id
 * @property {string} check
 * @property {FindingKind} kind
 * @property {number} page
 * @property {string} [element]
 * @property {number} [block]
 * @property {number[]} [rows]
 * @property {number[]} [columns]
 * @property {string[]} [rows_added]
 * @property {string} reason
 * @property {string} [found]
 * @property {string} [expected]
 * @property {true} [missing_above] A row may be missing above the first of `rows`.
 * @property {true} [whole_document] About every page, and listed on the first.
 * @property {true} [much] It says that much of a page, or of the document, is
 *   unsure.
 * @property {number} [missing_after] A column of the table may be missing after this
 *   one, 0 before the first.
 *
 * @typedef {object} PageShape `GET /api/documents/{id}/pages/{n}`.
 * @property {number} number
 * @property {Element[]} elements
 * @property {Finding[]} findings
 *
 * @typedef {{ element: string, block: number, row?: number, column?: number }} Place
 *
 * @typedef {object} Correction
 * @property {Place} place
 * @property {string} read
 * @property {string} now
 * @property {string} at
 *
 * @typedef {object} RowAdded
 * @property {{ id: string, element: string, block: number, before: number }} row_added
 * @property {string[]} now
 * @property {string} at
 *
 * @typedef {{ finding: string, looked_at: true, at: string }} LookedAt
 *
 * @typedef {object} CorrectionsFile
 * @property {"1.0.0"} schema_version
 * @property {string} document
 * @property {string} result
 * @property {number} revision
 * @property {(Correction | RowAdded | LookedAt)[]} corrections
 * @property {string[]} [sends] The IDs of the last saves, the latest last.
 *
 * @typedef {object} EarlierChange One change of an earlier reading.
 * @property {Correction | RowAdded | LookedAt} change
 * @property {number} [page] Where it was, if that is known.
 * @property {true} [whole_document] It answered a finding about every page.
 * @property {string} [part] The type of the element.
 *
 * @typedef {object} EarlierReadings `GET /api/documents/{id}/corrections/earlier`:
 *   the changes that the reading shown does not have, of readings whose list has
 *   not been closed. `POST .../earlier/close` closes it, for the readings named at
 *   the revisions named.
 * @property {{ result: string, revision: number, items: EarlierChange[] }[]} readings
 * @property {{ result: string, path: string }[]} unread Readings whose file of
 *   changes cannot be read.
 *
 * `GET /api/documents/{id}/corrections` answers a `CorrectionsFile`, an empty one
 * where nothing is kept. `PUT` takes one, with the revision last seen, and answers:
 *
 * @typedef {object} Saved It was kept.
 * @property {number} revision Of the file now; the next `PUT` carries it.
 *
 * @typedef {object} NotSaved It was not: 409 for a revision or a reading that is
 *   not the one kept, 422 for what does not fit the document, 413 for too much,
 *   500 and 507 for a file or a folder that cannot be read or written.
 * @property {string} error Why, in words the screen can show.
 * @property {CorrectionsFile} [current] The file as it is kept, with a 409.
 * @property {Refused[]} [refused] Each entry that stands in the way, with a 422
 *   where it is the entries that do: without them the rest can be kept.
 *
 * @typedef {object} Refused One entry of what was sent that is not kept.
 * @property {number} at Its place among the entries that were sent, from 0.
 * @property {string} why In words the screen can show.
 */

/**
 * @typedef {object} CheckedFinding
 * @property {string} [replaces] The ID of a finding of what was read.
 * @property {FindingKind} [was] Its kind.
 * @property {{ element: string, block: number }} [table] The table it is of.
 * @property {"holds" | "gone" | "found" | "not_judged" | "not_checked" | "kept"
 *   | "new"} outcome What became of it: nothing else says that a sum holds.
 * @property {Finding} [finding] Absent where it holds or is gone.
 *
 * @typedef {object} Checked The tables checked again on the corrected figures.
 * @property {number} revision Of the corrections that were checked.
 * @property {{ element: string, block: number }[]} tables
 * @property {CheckedFinding[]} findings
 * @property {string[]} [gone] The IDs of answered marks that a later change took.
 *
 * @typedef {object} Line One thing a file says of itself.
 * @property {"failed" | "doubtful" | "does_not_add_up" | "could_not_be_judged"
 *   | "corrected" | "none"} kind
 * @property {string} text
 *
 * @typedef {object} PaperPlace A mark as the last printed sheet lists it, and
 *   where its number stands.
 * @property {string} words
 * @property {number} [page]
 * @property {string} [element]
 * @property {number} [block]
 * @property {number} [row] As the screen numbers its rows.
 * @property {number} [column]
 * @property {string} [added] The row that a person added, where it is one.
 *
 * @typedef {object} Offer What there is to take away of a document.
 * @property {string} [paper] What a PDF printed of it is called.
 * @property {string} [result] Of which reading this is said.
 * @property {number} [revision] At which revision of the person's changes.
 * @property {string} [language] In which named language its findings of one are.
 * @property {PaperPlace[]} [places] For paper: the marks that the last sheet lists.
 * @property {number} changes
 * @property {number} left
 * @property {Line[]} changed
 * @property {Line[]} read
 * @property {number} tables
 * @property {string} [no_document] Why there is no Word file and no web page.
 * @property {string} [no_excel] Why there is no Excel file of them.
 * @property {string} [no_csv] Why there are no CSV files of them.
 * @property {number} [pictures] How many pictures can be taken away.
 * @property {string} [pictures_note] What is to be known before so many are taken.
 * @property {string} [no_pictures] Why there are none to take.
 */

export {};
