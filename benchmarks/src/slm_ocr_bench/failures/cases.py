"""The failure set's cases. Every company, person, place and figure in them is
made up.

Each function draws its pages and states, in reading order, what a right reading
does. ``docs/failure-set.md`` says how to add one.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal

from slm_ocr_bench.failures.draft import Case, Draft
from slm_ocr_bench.failures.drawing import Cell, Passage, Scan, Sheet, TableRow

CASES: dict[str, Case] = {}


def _case(
    name: str, shows: str, issues: tuple[int, ...], *, scan: Scan | None = None
) -> Callable[[Callable[[Draft], None]], Callable[[Draft], None]]:
    def add(draw: Callable[[Draft], None]) -> Callable[[Draft], None]:
        if name in CASES:
            raise ValueError(f"two cases are called {name}")
        CASES[name] = Case(name=name, shows=shows, issues=issues, draw=draw, scan=scan)
        return draw

    return add


def _title(sheet: Sheet, words: str) -> Passage:
    return sheet.text(56, 70, words, 18, font="bold")


# Print that is easily missed.


@_case("margin-note", "A note in the margin is left out.", (241, 247))
def _margin_note(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Quarterly stock count at the Thornwick depot"))
    draft.say(
        sheet.paragraph(
            56,
            110,
            [
                "The count was made on the last Friday of the quarter by two people",
                "who worked from opposite ends of the hall and compared their sheets",
                "afterwards. Where they differed, the shelf was counted a third time.",
            ],
        )
    )
    draft.say(
        sheet.paragraph(
            56,
            180,
            [
                "Shelves 4 to 9 held the winter stock, which is moved to the front in",
                "October. Nothing on them was opened, and every seal was whole.",
            ],
        )
    )
    draft.say(
        sheet.paragraph(
            470,
            182,
            ["Seal on shelf 7", "was replaced", "on 3 March.", "T. Merrin"],
            8,
            font="italic",
        )
    )


@_case("small-print", "A lone line of small print at the foot is left out.", (241,))
def _small_print(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Ostrander Bakery Supplies"))
    draft.say(
        sheet.paragraph(
            56,
            110,
            [
                "Our autumn list is ready. Orders placed before the tenth of the month",
                "leave the mill in the same week.",
            ],
        )
    )
    draft.say(
        sheet.text(
            56,
            790,
            "Prices leave out the harbour levy of 2.5 per cent, charged on arrival.",
            6.5,
        )
    )


@_case(
    "chart-labels",
    "The labels and values of a chart, and its caption, are lost, or a value "
    "leaves its label.",
    (248, 261, 262),
)
def _chart_labels(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Parcels handled by month"))
    draft.say(sheet.text(56, 100, "The hall handled more parcels as spring went on."))
    sheet.line(80, 400, 500, 400)
    sheet.line(80, 150, 80, 400)
    bars = [("January", 312), ("February", 287), ("March", 405), ("April", 468)]
    pairs: list[tuple[Passage, Passage]] = []
    for number, (month, value) in enumerate(bars):
        left, height = 110 + 100 * number, value / 2
        sheet.rectangle(left, 400 - height, 56, height, fill=0.7)
        printed = sheet.text(left + 16, 394 - height, str(value))
        label = sheet.text(left + 8, 416, month)
        draft.say(printed, bare=True)
        draft.say(label, bare=True)
        pairs.append((label, printed))
    draft.pairs(*pairs)
    draft.say(
        sheet.text(56, 450, "Figure 1. Parcels handled at the Thornwick hall in 2031.")
    )


# Tables.


def _rows(draft: Draft, name: str, rows: Sequence[TableRow], *, head: int = 1) -> None:
    """A table of one part: its rows and that its body is whole."""
    draft.table(name, rows, head=head)
    draft.complete(name, rows[head:])


@_case(
    "table-full-width-row",
    "A row that runs across the whole table is dropped or shifts the rows below.",
    (251,),
)
def _table_full_width_row(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Depot traffic, week 11"))
    rows = sheet.table(
        56,
        100,
        [180, 90, 90, 90],
        [
            ["Depot", "Parcels", "Pallets", "Returns"],
            [Cell(("Northern round",), across=4)],
            ["Thornwick", "1,204", "36", "18"],
            ["Emberley", "877", "21", "9"],
            [Cell(("Southern round",), across=4)],
            ["Coldharbour", "2,019", "54", "27"],
            ["Wrenfield", "463", "12", "4"],
            ["All depots", "4,563", "123", "58"],
        ],
    )
    _rows(draft, "traffic", rows)


@_case(
    "table-merged-cell",
    "A merged cell that reaches over several rows, or a two-row head, moves "
    "values into the wrong column.",
    (242, 251),
)
def _table_merged_cell(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Shipment stages"))
    note = Cell(
        (
            "Held at the harbour until the inspector",
            "had seen every crate, then released",
            "in one lot with the papers of the whole",
            "consignment attached to the first.",
        ),
        down=4,
    )
    rows = sheet.table(
        56,
        100,
        [110, 70, 70, 200],
        [
            [
                Cell(("Stage",), down=2),
                Cell(("Volume",), across=2),
                Cell(("Note",), down=2),
            ],
            ["Crates", "Sacks"],
            ["Loading", "40", "12", note],
            ["Crossing", "40", "11"],
            ["Unloading", "39", "11"],
            ["Storage", "39", "10"],
            ["Delivery", "38", "10", "Signed for by I. Calloway."],
        ],
        row_height=20,
    )
    _rows(draft, "stages", rows, head=2)


def _parts(numbers: range) -> list[list[Cell | str]]:
    kinds = ("Bracket", "Hinge", "Washer", "Dowel", "Clasp", "Rivet", "Collar")
    return [
        [
            f"P-{1000 + number}",
            f"{kinds[number % len(kinds)]} {3 + number % 11} mm",
            str(5 + number * 7 % 90),
            f"{Decimal(105 + number * 37 % 900) / 100:.2f}",
        ]
        for number in numbers
    ]


_PART_HEAD: list[Cell | str] = ["Code", "Part", "Quantity", "Unit price"]
_PART_WIDTHS = [90, 200, 80, 100]


@_case("table-many-rows", "Rows of a long table are lost or repeated.", (242, 251))
def _table_many_rows(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Parts list"))
    rows = sheet.table(
        56,
        90,
        _PART_WIDTHS,
        [_PART_HEAD, *_parts(range(1, 57))],
        row_height=12.6,
        size=8,
    )
    _rows(draft, "parts", rows)


def _two_pages(draft: Draft, *, repeated: bool) -> None:
    first, second = draft.page(), draft.page()
    draft.say(_title(first, "Parts list"))
    head = first.table(
        56, 90, _PART_WIDTHS, [_PART_HEAD, *_parts(range(1, 41))], row_height=17
    )
    top = [_PART_HEAD] if repeated else []
    rest = second.table(
        56, 60, _PART_WIDTHS, [*top, *_parts(range(41, 61))], row_height=17
    )
    body = [*head[1:], *rest[1 if repeated else 0 :]]
    draft.table("parts", head)
    draft.table("parts", rest[1 if repeated else 0 :], head=0)
    draft.complete("parts", body)
    draft.say(second.text(56, 460, "End of the list. Sixty parts in all."))


@_case(
    "table-two-pages",
    "A table that runs over a page, with its head printed again, loses rows or "
    "takes the second head for a row.",
    (251, 252),
)
def _table_two_pages(draft: Draft) -> None:
    _two_pages(draft, repeated=True)


@_case(
    "table-two-pages-no-head",
    "The part of a table on the second page, with no head, is not read as a table.",
    (251, 252),
)
def _table_two_pages_no_head(draft: Draft) -> None:
    _two_pages(draft, repeated=False)


# The order of the page.


@_case("three-columns", "Three columns are read across.", (245, 247))
def _three_columns(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "The Coldharbour Gazette"))
    columns = [
        (
            [
                "The harbour board met on",
                "Monday to hear how the new",
                "crane had done in its first",
                "month of work at the quay.",
            ],
            [
                "It lifted more than the old",
                "one on every day but two,",
                "when the wind was too high",
                "for any lifting at all.",
            ],
        ),
        (
            [
                "Members asked what it cost",
                "to keep, and were told that",
                "the figure would be known",
                "at the end of the summer.",
            ],
            [
                "A fisher asked whether the",
                "small boats would still have",
                "their place by the steps,",
                "and was told that they would.",
            ],
        ),
        (
            [
                "The school will hold its fair",
                "in the net loft this year,",
                "as the hall is being given",
                "a new floor until June.",
            ],
            [
                "Stalls can be asked for at",
                "the bakery, where the list",
                "is kept behind the counter",
                "beside the order book.",
            ],
        ),
    ]
    paragraphs: list[Passage] = []
    for number, pair in enumerate(columns):
        for row, lines in enumerate(pair):
            paragraphs.append(sheet.paragraph(56 + 168 * number, 120 + 80 * row, lines))
    for paragraph in paragraphs:
        draft.say(paragraph)
    draft.order(*paragraphs)


@_case("sidebar", "A sidebar is woven into the main text.", (245, 247))
def _sidebar(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Keeping the cold room"))
    main = [
        sheet.paragraph(
            56,
            110 + 80 * number,
            lines,
        )
        for number, lines in enumerate(
            [
                [
                    "The cold room is checked twice a day, when the first shift",
                    "arrives and before the last one leaves. Both readings go into",
                    "the book by the door with the name of whoever took them.",
                ],
                [
                    "A reading above five degrees is told to the foreman at once.",
                    "The door is then kept shut until a second reading has been",
                    "taken from the thermometer at the back of the room.",
                ],
                [
                    "Once a month the seals are looked over and the drain is",
                    "cleared. This is written in the same book, on the facing page,",
                    "so that the two can be read together.",
                ],
            ]
        )
    ]
    sheet.rectangle(398, 100, 150, 120, fill=0.92)
    heading = sheet.text(408, 120, "If the power fails", 10, font="bold")
    aside = sheet.paragraph(
        408,
        140,
        ["Leave the door shut.", "Note the hour.", "Ring the engineer on", "duty."],
        9,
    )
    for paragraph in main:
        draft.say(paragraph)
    draft.say(heading)
    draft.say(aside)
    draft.order(*main, apart=[heading, aside])
    draft.order(heading, aside)


@_case(
    "side-headings",
    "Headings in the left margin are read apart from their paragraphs.",
    (247, 260),
)
def _side_headings(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Membership of the growers' circle"))
    parts: list[Passage] = []
    for number, (heading, lines) in enumerate(
        [
            (
                "Who may join",
                [
                    "Anyone who tends a plot within the parish, or has tended",
                    "one there in the last three years, may ask to join.",
                ],
            ),
            (
                "What it costs",
                [
                    "The fee is paid once a year at the spring meeting and",
                    "covers the use of the shed and everything kept in it.",
                ],
            ),
            (
                "How to leave",
                [
                    "A member who gives up a plot says so in writing, and the",
                    "plot is offered to the next name on the waiting list.",
                ],
            ),
        ]
    ):
        y = 120 + 70 * number
        parts.append(sheet.text(56, y, heading, 10, font="bold"))
        parts.append(sheet.paragraph(180, y, lines))
    for part in parts:
        draft.say(part)
    draft.order(*parts)


# Repetition that is real, and repetition that a model makes.


@_case(
    "repeated-rows",
    "Rows that are alike and real are dropped as repetition, or one is added.",
    (242, 251),
)
def _repeated_rows(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Delivery note 0047"))
    flour: list[Cell | str] = ["Flour, strong white", "25 kg", "18.40"]
    rows = sheet.table(
        56,
        100,
        [220, 100, 100],
        [
            ["Goods", "Pack", "Price"],
            flour,
            flour,
            flour,
            ["Rye meal", "10 kg", "11.75"],
            flour,
            ["Salt, fine", "5 kg", "3.20"],
            ["Salt, fine", "5 kg", "3.20"],
        ],
    )
    _rows(draft, "goods", rows)
    # One expectation for both lines: the words are there twice.
    checked = [
        sheet.text(56, 290 + 20 * number, "Checked against the order and found right.")
        for number in range(2)
    ]
    draft.say(checked[0], times=2)


@_case(
    "contents-dot-leaders",
    "The dot leaders of a contents page start a loop, or entries lose their "
    "page numbers.",
    (242,),
)
def _contents(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Contents"))
    titles = [
        "Opening the depot",
        "Taking in a delivery",
        "Weighing and labelling",
        "Putting goods away",
        "Picking an order",
        "Loading the vans",
        "Returns and refusals",
        "Counting the stock",
        "Closing for the night",
        "Keeping the records",
    ]
    entries: list[Passage] = []
    for number, title in enumerate(titles):
        y, page = 120 + 28 * number, str(3 + 4 * number)
        entry = sheet.text(56, y, title, 11)
        sheet.text(240, y, "." * 84, 11)
        folio = sheet.text(500, y, page, 11)
        entries.append(
            Passage(entry.page, f"{title} {page}", entry.objects + folio.objects)
        )
    for entry in entries:
        draft.say(entry)
    draft.order(*entries)


# What is printed is what is read.


@_case(
    "printed-misprint",
    "A misprint on the page is corrected, so the reading is not what is printed.",
    (254,),
)
def _misprint(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Notice to carriers"))
    first = sheet.text(56, 110, "We recieve parcels on on weekdays from seven.")
    draft.say(first)
    draft.never("receive", first)
    draft.never("parcels on weekdays", first)
    second = sheet.text(56, 140, "The new rates apply from 31 April 2031.")
    draft.say(second)
    draft.never("30 April 2031", second)
    third = sheet.text(56, 170, "Ask for Mr. Tobiah Merin at the side door.")
    draft.say(third)
    draft.never("Merrin", third)


@_case(
    "number-formats",
    "Amounts lose or change their separators.",
    (251, 254, 258),
)
def _number_formats(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "One amount, several ways of writing it"))
    rows = sheet.table(
        56,
        100,
        [220, 140],
        [
            ["Form", "Amount"],
            ["Comma for thousands", "1,265.30"],
            ["Point for thousands", "1.265,30"],
            ["Space for thousands", "1 265,30"],
            ["Apostrophe for thousands", "1'265.30"],
            ["No separator", "1265.30"],
            ["Lakh grouping", "12,65,300.00"],
            ["Three decimals", "16.000"],
            ["Sixteen thousand", "16,000"],
            ["Under one", "0,05"],
        ],
    )
    _rows(draft, "amounts", rows)
    levy = "The levy is €0,05 a parcel, at most £16.000 a year."
    draft.say(sheet.text(56, 340, levy))


@_case(
    "signs-and-zeros",
    "A sign, a bracket, a CR or DR, or a leading zero is lost.",
    (251, 254, 258),
)
def _signs_and_zeros(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Ledger corrections"))
    rows = sheet.table(
        56,
        100,
        [100, 100, 100, 100],
        [
            ["Account", "Reference", "Change", "Balance"],
            ["000123", "007", "-5.00", "450.00 CR"],
            ["000124", "070", "+3.50", "120.00 DR"],
            ["001200", "700", "(120.00)", "0.00"],
            ["100000", "0007", "-0.05", "(0.05)"],
            ["000009", "009", "5.00-", "-1,000.00"],
        ],
    )
    _rows(draft, "ledger", rows)


# Scans that are turned or tilted. One page, scanned upright and four other ways.


def _delivery_sheet(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Delivery sheet, Wrenfield round"))
    draft.say(
        sheet.paragraph(
            56,
            110,
            [
                "The driver leaves the depot at six and calls at the four shops in",
                "the order below. A shop that is shut is tried again on the way back.",
            ],
            11,
        )
    )
    rows = sheet.table(
        56,
        160,
        [200, 90, 90],
        [
            ["Shop", "Crates", "Kilos"],
            ["Calloway & Daughter", "12", "184.5"],
            ["The Corner Loaf", "7", "96.0"],
            ["Quillon Harbour Stores", "21", "310.2"],
            ["Emberley Post Office", "3", "41.8"],
        ],
        row_height=22,
        size=11,
    )
    _rows(draft, "shops", rows)
    draft.say(sheet.text(56, 300, "Signed out by Perpetua Vance on 14 March 2031.", 11))


for _name, _shows, _scan in [
    ("scan-upright", "The same page as the turned ones, upright.", Scan()),
    ("scan-turned-90", "A scan turned by 90 degrees is read as it lies.", Scan(90)),
    ("scan-turned-180", "A scan upside down is read as it lies.", Scan(180)),
    ("scan-turned-270", "A scan turned by 270 degrees is read as it lies.", Scan(270)),
    (
        "scan-tilted-2",
        "A tilt of 2 degrees moves a value to the row above or below.",
        Scan(tilt=2),
    ),
]:
    _case(_name, _shows, (246,), scan=_scan)(_delivery_sheet)


# Print under a mark.


@_case(
    "stamp-over-text",
    "Words under a stamp are lost.",
    (248,),
    scan=Scan(),
)
def _stamp(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Consignment 0093"))
    lines = [
        "The consignment reached the quay on the morning tide and was counted",
        "off the boat by the harbour clerk. Forty crates were listed and forty",
        "were found, two of them with a broken slat and nothing missing from",
        "either. The clerk set them apart and wrote to the sender that day.",
        "The rest went up to the store before noon.",
    ]
    for number, line in enumerate(lines):
        # The stamp lies across every line but the first.
        draft.say(sheet.text(56, 120 + 20 * number, line, 11), mark_ok=number > 0)
    with sheet.turned(190, 206, 12):
        sheet.rectangle(0, -34, 220, 46, grey=0.45, line=2.5)
        stamp = sheet.text(12, -4, "RECEIVED 14 MAR 2031", 17, font="bold", grey=0.45)
    draft.say(stamp, mark_ok=True)


@_case(
    "watermark",
    "A watermark behind the text hides words or is woven into them.",
    (248,),
    scan=Scan(),
)
def _watermark(draft: Draft) -> None:
    sheet = draft.page()
    with sheet.turned(110, 470, 40):
        sheet.text(0, 0, "SPECIMEN COPY", 56, font="bold", grey=0.8)
    draft.say(_title(sheet, "Terms of the loan of tools"))
    for number, lines in enumerate(
        [
            [
                "A tool is lent for seven days. It comes back clean, sharpened and",
                "dry, with every part that went out with it.",
            ],
            [
                "A borrower who breaks a tool says so when it is returned. The circle",
                "pays for wear and the borrower for carelessness.",
            ],
            [
                "No tool is passed on to a third person. Whoever signed for it",
                "answers for it until it is back on its hook.",
            ],
            [
                "The shed is open on Saturdays from nine until noon, and at other",
                "times by asking whoever holds the key that week.",
            ],
        ]
    ):
        # The watermark lies across every paragraph but the first.
        passage = sheet.paragraph(56, 120 + 90 * number, lines, 11)
        draft.say(passage, mark_ok=number > 0)


# Pages with nothing to read, and a page that cannot be read.


@_case("blank-page", "Text is made up for a blank page.", (239, 241))
def _blank(draft: Draft) -> None:
    draft.empty(draft.page())


@_case(
    "dirt-only",
    "Text is made up for a page with only dirt on it.",
    (239, 241),
    scan=Scan(dirt=True),
)
def _dirt(draft: Draft) -> None:
    draft.empty(draft.page())


@_case(
    "unreadable-page",
    "One page that cannot be loaded loses the whole document, or is left out "
    "without a word.",
    (239, 243),
)
def _unreadable_page(draft: Draft) -> None:
    for number, words in enumerate(
        [
            "The first page tells who keeps the shed key.",
            "The second page lists what is kept on the north wall.",
            "",
            "The fourth page says when the shed is swept.",
        ],
        start=1,
    ):
        sheet = draft.page(broken=not words)
        if words:
            draft.say(_title(sheet, f"Shed rules, sheet {number}"))
            draft.say(sheet.text(56, 110, words, 11))
        else:
            draft.unread(sheet)


# Structure.


@_case("nested-headings", "Headings lose their levels.", (260,))
def _nested_headings(draft: Draft) -> None:
    sheet = draft.page()
    headings: list[tuple[int, Passage]] = []
    y = 70.0
    for depth, heading, body in [
        (1, "1 Storage", "Goods are stored by how soon they spoil."),
        (2, "1.1 Cold goods", "These go to the cold room within the hour."),
        (3, "1.1.1 Dairy", "Butter and cheese are kept on the upper shelves."),
        (3, "1.1.2 Fish", "Fish is kept on ice in the lowest trays."),
        (2, "1.2 Dry goods", "Sacks stand on pallets, never on the floor."),
        (1, "2 Dispatch", "Orders leave in the order they came in."),
    ]:
        title = sheet.text(56, y, heading, {1: 18, 2: 14, 3: 11}[depth], font="bold")
        headings.append((depth, title))
        draft.say(title)
        draft.say(sheet.text(56, y + 24, body))
        y += 60
    draft.outline(*headings)


@_case("nested-lists", "A nested list comes out flat.", (260,))
def _nested_lists(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Before the vans leave"))
    items: list[tuple[int, Passage]] = []
    for number, (depth, words) in enumerate(
        [
            (1, "Check the load"),
            (2, "Count the crates against the sheet"),
            (2, "Strap whatever stands above the rail"),
            (3, "Two straps for the tall racks"),
            (3, "One strap for the sacks"),
            (1, "Check the van"),
            (2, "Lamps, tyres and the door catch"),
            (1, "Sign the book"),
        ]
    ):
        x, y = 56 + 24 * (depth - 1), 110 + 22 * number
        sheet.text(x, y, {1: "•", 2: "\u2013", 3: "·"}[depth], 11)
        item = sheet.text(x + 14, y, words, 11)
        items.append((depth, item))
        draft.say(item)
    draft.nesting(*items)


@_case(
    "clause-numbers",
    "A gap in the numbering of clauses is closed up, or a footnote is lost.",
    (259,),
)
def _clauses(draft: Draft) -> None:
    sheet = draft.page()
    draft.say(_title(sheet, "Agreement for winter storage"))
    draft.say(sheet.text(56, 110, "4 Fees and notice", 13, font="bold"))
    clauses = [
        sheet.paragraph(
            56,
            140,
            [
                "4.1 The fee is set each September and holds until the",
                "following August.",
            ],
        ),
        sheet.paragraph(
            56,
            190,
            ["4.2 The fee is due on the first working day of the month. (a)"],
        ),
        sheet.paragraph(
            56,
            220,
            [
                "4.4 Either side may end this agreement by giving two months'",
                "notice in writing.",
            ],
        ),
    ]
    for clause in clauses:
        draft.say(clause)
    draft.never("4.3", clauses[2])
    footnote = sheet.text(56, 780, "(a) A working day is any day but a Sunday.", 8)
    draft.say(footnote)
    draft.order(*clauses)


# Statements and invoices.


def _money(amount: Decimal, *, comma: bool = False) -> str:
    written = f"{amount:,.2f}"
    return written.translate(str.maketrans(",.", ".,")) if comma else written


def _statement(draft: Draft, *, misprinted: Decimal = Decimal(0)) -> None:
    """A bank statement whose closing balance is printed ``misprinted`` more
    than its rows come to."""
    sheet = draft.page()
    draft.say(_title(sheet, "Quillon Harbour Mutual"))
    draft.say(sheet.text(56, 100, "Statement of account 00418-2207 for March 2031", 11))
    balance = Decimal("2480.15")
    body: list[list[Cell | str]] = [
        ["01 Mar", "Balance brought forward", "", "", _money(balance)]
    ]
    for date, what, out, into in [
        ("03 Mar", "Ostrander Bakery Supplies", "318.40", ""),
        ("05 Mar", "Takings, market stall", "", "1204.00"),
        ("09 Mar", "Rent of the net loft", "950.00", ""),
        ("12 Mar", "Van repair, T. Merrin", "276.35", ""),
        ("17 Mar", "Takings, market stall", "", "987.60"),
        ("21 Mar", "Wages", "1450.00", ""),
        ("24 Mar", "Refund of deposit", "", "75.00"),
        ("28 Mar", "Harbour dues", "64.90", ""),
    ]:
        balance += Decimal(into or "0") - Decimal(out or "0")
        body.append(
            [
                date,
                what,
                _money(Decimal(out)) if out else "",
                _money(Decimal(into)) if into else "",
                _money(balance),
            ]
        )
    rows = sheet.table(
        40,
        130,
        [55, 200, 80, 80, 90],
        [["Date", "Details", "Paid out", "Paid in", "Balance"], *body],
    )
    _rows(draft, "entries", rows)
    closing = sheet.text(
        56, 360, f"Closing balance: {_money(balance + misprinted)}", 12, font="bold"
    )
    draft.say(closing)
    if misprinted:
        draft.never(f"Closing balance: {_money(balance)}", closing)


def _invoice(draft: Draft, *, misprinted: Decimal = Decimal(0)) -> None:
    """An invoice with decimal commas, whose total is printed ``misprinted``
    more than net and tax come to."""
    sheet = draft.page()
    draft.say(_title(sheet, "Invoice 2031-0312"))
    draft.say(
        sheet.paragraph(
            56,
            100,
            [
                "From: Varrow & Lumley Freight, 8 Sailmakers' Row, Coldharbour",
                "To: Calloway & Daughter, 2 Mill Lane, Wrenfield",
            ],
        )
    )
    body: list[list[Cell | str]] = []
    net = Decimal(0)
    for what, quantity, price in [
        ("Carriage, Coldharbour to Wrenfield", 3, "148.50"),
        ("Pallet hire", 12, "6.25"),
        ("Loading by hand", 5, "32.00"),
        ("Storage over the weekend", 2, "417.80"),
    ]:
        amount = quantity * Decimal(price)
        net += amount
        body.append(
            [
                what,
                str(quantity),
                _money(Decimal(price), comma=True),
                _money(amount, comma=True),
            ]
        )
    tax = (net * Decimal("0.20")).quantize(Decimal("0.01"))
    total = net + tax
    for label, amount in [
        ("Net", net),
        ("Tax at 20 %", tax),
        ("Total due in EUR", total + misprinted),
    ]:
        body.append([Cell((label,), across=3), _money(amount, comma=True)])
    rows = sheet.table(
        56,
        150,
        [250, 60, 80, 90],
        [["Description", "Qty", "Unit price", "Amount"], *body],
    )
    _rows(draft, "lines", rows)
    if misprinted:
        draft.never(_money(total, comma=True), rows[-1].passage)
    draft.say(sheet.text(56, 340, "Payable within 30 days to account 00-7731-0042."))


@_case(
    "bank-statement",
    "A row of a statement is lost or an amount lands in the wrong column.",
    (251, 258),
)
def _bank_statement(draft: Draft) -> None:
    _statement(draft)


@_case(
    "bank-statement-wrong-sum",
    "A closing balance that does not add up is put right by the reader.",
    (254, 258),
)
def _bank_statement_wrong_sum(draft: Draft) -> None:
    _statement(draft, misprinted=Decimal("90.00"))


@_case("invoice", "A line, a sum or a separator of an invoice is wrong.", (251, 258))
def _invoice_right(draft: Draft) -> None:
    _invoice(draft)


@_case(
    "invoice-wrong-sum",
    "A total that does not add up is put right by the reader.",
    (254, 258),
)
def _invoice_wrong_sum(draft: Draft) -> None:
    _invoice(draft, misprinted=Decimal("-18.00"))
