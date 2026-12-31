"""What ``find_details`` and ``summarise_dates`` say of a whole document."""

import random
import time
from pathlib import Path

import pytest

from avikala.pipeline.details import DateSummary, find_details, summarise_dates
from avikala.result import Result
from details_support import FAILED, details_of, result_of, stated

GOLDEN = sorted(Path(__file__).parent.glob("golden/*/expected.json"))
CONTRACT = sorted(
    (Path(__file__).parents[2] / "contracts/examples/valid").glob("*.json")
)


# Birth dates.


@pytest.mark.parametrize(
    "blocks",
    [
        ("Date of Birth: 25/03/1990",),
        ("DOB 25/03/1990",),
        ("D.O.B. : 25/03/1990",),
        ("Born on 25 March 1990 in a village",),
        ("25 March 1990 (date of birth)",),
        ("जन्म तिथि: 25/03/1990",),
        ("জন্ম তারিখঃ ২৫/০৩/১৯৯০",),
        ("২৫/০৩/১৯৯০ তারিখে জন্মগ্রহণ করেন",),
        ("Date of Birth\n25/03/1990",),
        (["Date of Birth", "25/03/1990"],),
        (
            (
                "table",
                "<table><tr><td>Date of Birth</td><td>25/03/1990</td></tr></table>",
            ),
        ),
        (
            (
                "table",
                "<table><tr><th>DOB</th></tr><tr><td>25/03/1990</td></tr></table>",
            ),
        ),
    ],
)
def test_a_birth_date_is_left_out_and_counted(blocks: tuple[object, ...]) -> None:
    found = find_details(result_of(*blocks))  # pyright: ignore[reportArgumentType]

    assert stated(found) == []
    assert [(left.kind, left.count) for left in found.left_out] == [("birth_date", 1)]
    assert "1990" not in found.model_dump_json()


@pytest.mark.parametrize(
    "blocks",
    [
        ("3. Date of Birth\n25/03/1990",),
        (
            (
                "table",
                "<table><tr><td>3. Date of Birth</td><td>25/03/1990</td></tr></table>",
            ),
        ),
        (
            (
                "table",
                "<table><tr><td>Date of Birth (Age 18+)</td><td>:</td>"
                "<td>25/03/1990</td></tr></table>",
            ),
        ),
        (
            (
                "table",
                "<table><tr><th>1.2 जन्म तिथि</th></tr>"
                "<tr><td>२५/०३/१९९०</td></tr></table>",
            ),
        ),
    ],
)
def test_a_numbered_field_of_a_form_still_labels_its_birth_date(
    blocks: tuple[object, ...],
) -> None:
    found = find_details(result_of(*blocks))  # pyright: ignore[reportArgumentType]

    assert stated(found) == []
    assert [left.kind for left in found.left_out] == ["birth_date"]


@pytest.mark.parametrize(
    "blocks",
    [
        "DOB: 3-5 March 1990",
        "DOB: 12 March 1990 and 14 May 1992",
        "Born 3/5 March 1990",
        "Dates of birth: 12/03/1990, 14/05/1992",
        "DOB: 12/03/1990 / 13/03/1992",
        (
            "table",
            "<table><tr><th>DOB</th></tr>"
            "<tr><td>12/03/1990, 14/05/1992</td></tr></table>",
        ),
        ["Date of Birth", ":", "12/03/1990"],
        "D.O.B.12/03/1990",
        "Date of birth: Age 34. 12/03/1990",
    ],
)
def test_every_date_under_a_birth_label_is_left_out(blocks: object) -> None:
    found = find_details(result_of(blocks))  # pyright: ignore[reportArgumentType]

    written = found.model_dump_json()
    assert "1990" not in written
    assert "1992" not in written
    assert {left.kind for left in found.left_out} == {"birth_date"}


@pytest.mark.parametrize(
    "blocks",
    [
        "DOB: 12/03/1990 | 13/03/1992",
        "DOB: 12/03/1990\n13/03/1992",
        "DOB: 12/03/1990 or 13/03/1992",
        "DOB: 12/03/1990 corrected to 13/03/1992",
        "\u091c\u0928\u094d\u092e 12/03/1990 \u0905\u0925\u0935\u093e 13/03/1992",
        "\u099c\u09a8\u09cd\u09ae 12/03/1990 \u09ac\u09be 13/03/1992",
        ["DOB: 12/03/1990", "or 13/03/1992"],
        ["Date of Birth", "Name", "12/03/1990"],
        ["Date of Birth :", "Father's name", "Ram Das", "12/03/1990"],
        "Date of Birth\nName\nVillage\n12/03/1990",
        (
            "table",
            "<table><tr><td>Date of birth</td><td>Sex</td></tr>"
            "<tr><td>F</td><td>12/03/1990</td></tr></table>",
        ),
        ["Date of birth:", "Date of issue: 25/03/2026", "12/03/1990"],
    ],
)
def test_a_birth_label_reaches_the_dates_that_follow_it(blocks: object) -> None:
    found = find_details(result_of(blocks))  # pyright: ignore[reportArgumentType]

    written = found.model_dump_json()
    assert "1990" not in written
    assert "1992" not in written
    assert {left.kind for left in found.left_out} == {"birth_date"}


@pytest.mark.parametrize(
    "blocks",
    [
        ["Date of Birth:", "Name", "Village", "District", "25/03/2026"],
        ["Date of birth:", "Date of issue: 25/03/2026"],
        ["She was born in a small village.", "Name", "25/03/2026"],
        ["DOB: 12/03/1990", "25/03/2026"],
    ],
)
def test_a_birth_label_does_not_reach_every_date(blocks: list[str]) -> None:
    found = find_details(result_of(blocks))

    assert [one.value for one in stated(found) if one.kind == "date"] == ["2026-03-25"]


def test_a_birth_date_is_given_when_named() -> None:
    found = find_details(result_of("DOB: 25/03/1990"), personal=("birth_date",))

    [one] = stated(found)
    assert (one.kind, one.value, one.personal) == ("birth_date", "1990-03-25", True)


def test_a_birth_date_is_personal_wherever_it_stands_again() -> None:
    found = find_details(
        result_of("DOB: 25/03/1990", "Signed (25 March 1990)", "12/04/1990")
    )

    assert [left.page for left in found.left_out] == [1, 2]
    assert "1990-03-25" not in found.model_dump_json()


def test_a_date_that_may_be_the_birth_date_is_left_out_too() -> None:
    found = find_details(result_of("Born on 12 March 1990.", "Ref 12/03/1990"))

    assert stated(found) == []
    assert [left.count for left in found.left_out] == [1, 1]


def test_a_birth_date_is_not_quoted_as_what_shows_an_order() -> None:
    [one] = details_of("DOB: 25/03/1990", "Issued 03/04/2026")

    assert one.value == "2026-04-03"
    assert one.why == "order shown by another date on page 1"


@pytest.mark.parametrize(
    "text",
    [
        "Birth Certificate, issued 25/03/2026",
        "जन्म प्रमाण पत्र जारी करने की तिथि: 25/03/2026",
        "জন্ম নিবন্ধন সনদ\nপ্রদানের তারিখ: ২৫/০৩/২০২৬",
        "Date of Birth: -   Date of issue: 25/03/2026. He was born here.",
    ],
)
def test_the_date_of_a_birth_certificate_is_no_birth_date(text: str) -> None:
    dates = [one for one in details_of(text) if one.kind == "date"]

    assert [one.value for one in dates] == ["2026-03-25"]


# What was looked for.


def test_what_was_looked_for_is_done_where_all_was_read() -> None:
    found = find_details(result_of("nothing here"))

    assert {one.kind for one in found.looked_for} >= {"date", "gstin", "email"}
    assert {(one.state, one.why) for one in found.looked_for} == {("done", None)}


@pytest.mark.parametrize(
    ("blocks", "why"),
    [
        ([FAILED], "1 part was not read"),
        ([FAILED, FAILED], "2 parts were not read"),
        ([("figure", "")], "1 picture was not read"),
        ([("paragraph", "x " * 150_000)], "1 part was not searched in full"),
    ],
)
def test_a_kind_is_incomplete_where_something_was_not_looked_at(
    blocks: list[tuple[str, str]], why: str
) -> None:
    looked = {one.kind: one for one in find_details(result_of(blocks)).looked_for}

    assert (looked["date"].state, looked["date"].why) == ("incomplete", why)
    assert looked["gstin"].state == "incomplete"


@pytest.mark.parametrize(
    ("blocks", "why"),
    [
        ([("paragraph", "")], "1 part was read as empty"),
        ([("table", "  "), ("page_header", "")], "2 parts were read as empty"),
    ],
)
def test_what_succeeded_without_text_and_is_no_picture_leaves_the_range_open(
    blocks: list[tuple[str, str]], why: str
) -> None:
    result = result_of([("paragraph", "On 25/03/2026."), *blocks])
    found = find_details(result)

    looked = {one.kind: one for one in found.looked_for}
    assert (looked["date"].state, looked["date"].why) == ("incomplete", why)
    assert summarise_dates(result, found).dates_open == 1
    assert summarise_dates(result, found, result.elements[:1]).dates_open == 0


@pytest.mark.parametrize("picture", ["figure", "header_image"])
def test_a_picture_that_was_not_read_does_not_open_the_range(picture: str) -> None:
    result = result_of([("paragraph", "On 25/03/2026."), (picture, "")])
    found = find_details(result)

    assert summarise_dates(result, found).dates_open == 0
    looked = {one.kind: one for one in found.looked_for}
    assert looked["date"].why == "1 picture was not read"


# A number that may be a short date and was not taken for one.

_PASSED_OVER = "something that may be a date was not taken for one"


@pytest.mark.parametrize(
    "block",
    [
        "Upgrade from 9.11.26 to the next version.",
        "Paid on 25.12.26.",
        ("table", "<table><tr><th>Item</th></tr><tr><td>9.11.26</td></tr></table>"),
        "৯.১১.২৬ থেকে পরের সংস্করণ",
        "Upgrade from 9.11.26 to 10.1.30, then 3.10.38; skip from 29.2.28.",
        "Lot 12-05-19 of the store",
    ],
)
def test_a_number_that_may_be_a_short_date_leaves_the_range_open(
    block: str | tuple[str, str],
) -> None:
    result = result_of([block, "and no more"])
    found = find_details(result)

    assert [one for one in stated(found) if one.kind == "date"] == []
    assert summarise_dates(result, found).dates_open == 1
    assert summarise_dates(result, found, result.elements[:1]).dates_open == 1
    assert summarise_dates(result, found, result.elements[1:]).dates_open == 0
    looked = {one.kind: one for one in found.looked_for}
    assert (looked["date"].state, looked["date"].why) == ("incomplete", _PASSED_OVER)
    assert (looked["gstin"].state, looked["gstin"].why) == ("done", None)


@pytest.mark.parametrize(
    "text",
    [
        "Version 3.4.2 and 10.0.19045 run on 192.168.1.10.",
        "See section 3.4.26 and version 9.11.26.",
        "Part No. 12-05-19 and 45.13.99",
        "Open from 10.45 to 18:30:00.",
        "31.31.26 and 0.0.26",
        "3.4.26 Termination of this agreement",
        "see https://example.com/9.11.26",
    ],
)
def test_what_cannot_be_a_short_date_leaves_the_range_closed(text: str) -> None:
    result = result_of(text)
    found = find_details(result)

    assert summarise_dates(result, found).dates_open == 0
    assert {one.state for one in found.looked_for} == {"done"}


# Script.


def test_the_script_of_the_document_and_of_each_part_is_said() -> None:
    found = find_details(
        result_of(["এই নথিটি বাংলা ভাষায় লেখা হয়েছে এবং বেশ কয়েকটি বাক্য", "ok"])
    )

    scripts = [(d.element, d.value) for d in found.details if d.kind == "script"]
    assert scripts == [(None, "Bengali"), ("p1-1", "Bengali")]


# The flat facts.


def test_the_facts_of_the_document_and_of_a_page() -> None:
    result = result_of(
        "Dated 25 March 2026 and 25/03/2026, then 03/04/2027 and a@example.com",
        "nothing with a date, only words that say very little",
    )
    found = find_details(result, date_order=None)

    whole = summarise_dates(result, found)
    second = summarise_dates(result, found, [e for e in result.elements if e.page == 2])

    assert whole == DateSummary(
        dates=2,
        dates_unsure=0,
        date_first=20260325,
        date_last=20270403,
        dates_open=0,
    )
    assert (second.dates, second.date_first, second.dates_open) == (0, None, 0)


def test_an_unsure_date_widens_the_range() -> None:
    result = result_of("On 03/04/2026.")

    facts = summarise_dates(result, find_details(result))

    assert (facts.dates, facts.dates_unsure) == (1, 1)
    assert (facts.date_first, facts.date_last) == (20260304, 20260403)
    assert facts.dates_open == 0


@pytest.mark.parametrize(
    "blocks",
    [
        ["On 25/03/2026.", FAILED],
        ["On 31/02/2026."],
        ["On ১৫ ফাল্গুন ১৪৩২"],
        ["On 12 March."],
        ["On 25/03/26."],
        ["DOB 25/03/1990"],
    ],
)
def test_the_range_is_open_where_a_date_may_be_missing(blocks: list[str]) -> None:
    result = result_of(blocks)

    assert summarise_dates(result, find_details(result)).dates_open == 1


@pytest.mark.parametrize("check", ["lost_column", "language_script", "unsure_reading"])
def test_a_doubted_part_leaves_the_range_open(check: str) -> None:
    result = result_of(["On 25/03/2026.", "and"])
    doubted = Result.model_validate(
        result.model_dump(mode="json")
        | {
            "findings": [
                {
                    "check": check,
                    "rule": "x",
                    "kind": "doubtful",
                    "page": 1,
                    "element": "p1-2",
                    "reason": "doubted",
                }
            ]
        },
        strict=False,
    )
    found = find_details(doubted)

    assert summarise_dates(doubted, found).dates_open == 1
    assert summarise_dates(doubted, found, doubted.elements[:1]).dates_open == 0


def test_a_chart_that_was_not_read_is_counted_and_leaves_the_range_closed() -> None:
    result = result_of(["On 25/03/2026.", ("chart", "")])
    found = find_details(result)

    facts = summarise_dates(result, found)

    assert facts.dates_open == 0
    looked = {one.kind: one for one in found.looked_for}
    assert (looked["date"].state, looked["date"].why) == (
        "incomplete",
        "1 chart was not read",
    )


@pytest.mark.parametrize("check", ["lost_column", "language_script", "unsure_reading"])
def test_a_doubt_about_a_page_with_no_part_opens_the_whole_range(check: str) -> None:
    result = result_of("On 25/03/2026.", [])
    doubted = Result.model_validate(
        result.model_dump(mode="json")
        | {
            "findings": [
                {
                    "check": check,
                    "rule": "x",
                    "kind": "doubtful",
                    "page": 2,
                    "reason": "doubted",
                }
            ]
        },
        strict=False,
    )
    found = find_details(doubted)

    assert summarise_dates(doubted, found).dates_open == 1
    assert summarise_dates(doubted, found, doubted.elements).dates_open == 0


@pytest.mark.parametrize(
    "of",
    [
        {"rule": "unsure_part", "page": 1, "element": "p1-1"},
        {"rule": "several_unsure", "page": 1},
        {"rule": "mostly_unsure", "page": 1},
        {"rule": "mostly_unsure"},
    ],
    ids=["a-part", "several-parts", "a-page", "the-document"],
)
def test_an_unsure_reading_opens_the_range(of: dict[str, object]) -> None:
    result = result_of(["On 25/03/2026.", "and"])
    doubted = Result.model_validate(
        result.model_dump(mode="json")
        | {
            "findings": [
                {
                    "check": "unsure_reading",
                    "kind": "doubtful",
                    "reason": "doubted",
                    **of,
                }
            ]
        },
        strict=False,
    )
    found = find_details(doubted)

    assert summarise_dates(doubted, found).dates_open == 1
    looked = {one.kind: one for one in found.looked_for}
    assert looked["date"].state == "incomplete"
    assert looked["date"].why == "a check doubts the reading of 1 place"


def test_a_birth_date_that_was_asked_for_stays_out_of_the_facts() -> None:
    result = result_of("DOB 25/03/1990")
    found = find_details(result, personal=("birth_date",))

    facts = summarise_dates(result, found)

    assert (facts.dates, facts.date_first, facts.dates_open) == (0, None, 1)


# Any result, and any text.


@pytest.mark.parametrize("path", [*GOLDEN, *CONTRACT], ids=lambda p: p.parent.name)
def test_every_golden_and_contract_result_has_details(path: Path) -> None:
    result = Result.model_validate_json(path.read_bytes())

    found = find_details(result)

    summarise_dates(result, found)
    ids = {element.id for element in result.elements}
    assert all(one.element in ids for one in found.details if one.element)


def test_a_result_of_1_0_0_works() -> None:
    found = find_details(result_of("25/03/2026", version="1.0.0"))

    assert [one.value for one in stated(found)] == ["2026-03-25"]


def test_the_same_result_gives_the_same_bytes() -> None:
    result = result_of("25/03/2026 a@example.com", "GSTIN 27AAPFU0939F1ZV")

    first, second = find_details(result), find_details(result)

    assert first.model_dump_json() == second.model_dump_json()


def test_control_and_direction_characters_are_taken_out_and_texts_cut() -> None:
    text = "https://example.com/\x1b\u202e\x00" + "a" * 1500

    [one] = details_of(text)

    assert one.value is not None
    assert str(one.value).startswith("https://example.com/aaa")
    assert len(str(one.value)) == len(one.text or "") == 1000


_PIECES = [
    *"0123456789" * 6,
    *"   \n\n//--..,,::@|<>~^$*_{}()'\"",
    "१", "২", "௩", "۴", "March", "Mar", "मार्च", "মার্চ", "ফাল্গুন", "th", "of",
    "GSTIN", "IBAN", "ISBN", "ISSN", "PAN", "Aadhaar", "card", "DOB", "born",
    "date", "version", "GB82", "ZZ", "http://", "www.", "<table>", "<tr>", "<td>",
    "</td>", "<s>", "</s>", "<sup>", "\u200b", "\u202e", "\ud800", "\u09c7",
    "\u09be", "a", "Z", "क", "ক",
]  # fmt: skip


def test_no_text_makes_it_raise_and_every_value_has_its_place() -> None:
    seeded = random.Random(373)  # noqa: S311
    for _ in range(600):
        text = "".join(seeded.choices(_PIECES, k=seeded.randrange(1, 120)))
        kind = seeded.choice(["paragraph", "table", "section_heading"])
        result = Result.model_validate(
            result_of([("paragraph", "x")]).model_dump(mode="json")
            | {
                "elements": [
                    result_of([(kind, "x")]).model_dump(mode="json")["elements"][0]
                    | {"text": text.replace("\ud800", "")}
                ]
            },
            strict=False,
        )

        found = find_details(result, personal=("email", "pan", "card"))
        summarise_dates(result, found)

        found.model_dump_json().encode()
        for one in stated(found):
            assert (one.page, one.element) == (1, "p1-1"), text
            assert one.mark in ("proved", "as_read", "unsure")
            assert one.value is None or not one.readings, text
            assert not one.readings or one.mark == "unsure", text


_SLOW = [
    "1", "1.", "1/", "12-", "12 ", "12/12/", "1.1.1", "March ", "12 March ", "मार्च ",
    "@", "a@", "a.", "a@a.", "www.", "http://", "<", "<a", "<s>", "~~", "^{", "**",
    "GSTIN ", "IBAN GB82 ", "GB82 ", "ISBN 9", "978-", "Aadhaar ", "4111 ", " ",
    "- ", "born ", "date ", "12 of ", "of ", "Section ", "(", "|",
]  # fmt: skip


@pytest.mark.parametrize("piece", _SLOW)
def test_text_made_to_be_slow_is_searched_in_time(piece: str) -> None:
    text = (piece * 200_000)[:200_000]
    result = result_of([("paragraph", text), ("table", text)])

    started = time.perf_counter()
    find_details(result)

    # Some tenths of a second at most; wide for a busy machine.
    assert time.perf_counter() - started < 10


def _spent(result: Result) -> float:
    """The processor time of one search, which a busy machine inflates less than
    the time on the clock."""
    started = time.process_time()
    find_details(result)
    return time.process_time() - started


_PAGE = [
    "Invoice date: 25/03/2026, due 24 April 2026. GSTIN 27AAPFU0939F1ZV.",
    "Words that state nothing at all, with a 12 and a 45.50 among them. " * 20,
    (
        "table",
        "<table>"
        + "<tr><td>01/04/2026</td><td>rent</td><td>1,200.00</td></tr>" * 20
        + "</table>",
    ),
]


def test_500_pages_are_searched_in_time() -> None:
    result = result_of(*[_PAGE] * 500)
    quarter = result_of(*[_PAGE] * 125)

    small, large = _spent(quarter), _spent(result)

    # About a second on a developer's machine; wide for a slower or a traced one.
    assert large < 30
    # Four times the pages take about four times as long.
    assert large < 8 * small + 0.5

    found = find_details(result)
    started = time.process_time()
    for number in range(500):
        summarise_dates(result, found, result.elements[3 * number : 3 * number + 3])
    assert time.process_time() - started < 30


@pytest.mark.parametrize(
    "unit",
    [
        "2345 6789 0124 ",
        "4111-1111-1111-1111 ",
        "GSTIN 234123412346 ",
        "ABCPE1234F ",
        "1. 12/03/2026 ",
        "12/03 ",
        "12 - ",
        "12\n",
        "12-14/07/2026 ",
        "March 2026 ",
        "March\n1\n",
        "DOB 12/03/1990\n",
        "1-2345-6789-",
        "ISSN 12345678 ",
        "https://a.example/%2525252541 ",
        "அ 2026 12/03/2026 ",
        "5 March 2026, ",
        "5, 6 and ",
        "Aadhaar: 234567890124, ",
        "Card No 9 9 9 9 ",
        "1234-5678-9012-3456- ",
        "10\\n11\\n",
    ],
)
def test_a_line_of_many_numbers_is_searched_in_time(unit: str) -> None:
    def line(times: int) -> Result:
        return result_of([(unit * times)] * 4)

    small, large = _spent(line(200)), _spent(line(800))

    assert large < 8 * small + 0.5


@pytest.mark.parametrize("cell", ["th", "td"])
def test_a_long_table_of_headings_takes_no_longer_for_each_row(cell: str) -> None:
    def table(rows: int) -> Result:
        row = "<tr>" + f"<{cell}>12 March 2026</{cell}>" * 9 + "</tr>"
        return result_of(("table", f"<table>{row * rows}</table>"))

    small, large = _spent(table(250)), _spent(table(1000))

    assert large < 8 * small + 0.5


@pytest.mark.parametrize(
    "label",
    [
        "D/O/B:",
        "D.O.B",
        "D-O-B:",
        "D O B",
        "D. O. B.",
        "D/O/B.",
        "DOB",
        "Birth date",
        "Born on",
        "जन्म दि.",
        "জন্মতাং",
    ],
)
def test_a_birth_label_is_known_with_any_divider(label: str) -> None:
    found = find_details(result_of(f"{label} 12/03/1990"))

    assert stated(found) == []
    assert [left.kind for left in found.left_out] == ["birth_date"]


# ``dates`` counts what stands in the range.


@pytest.mark.parametrize(
    ("blocks", "dates", "unsure", "first", "last", "is_open"),
    [
        (["Signed 12/03/26."], 0, 0, None, None, 1),
        (["Signed 12/03/26.", "Held 5 May 2025."], 1, 0, 20250505, 20250505, 1),
        (["Signed 12/03/26.", "Paid 03/04/2025."], 1, 1, 20250304, 20250403, 1),
        (["DOB 25/03/1990"], 0, 0, None, None, 1),
        (["No date at all."], 0, 0, None, None, 0),
    ],
)
def test_dates_counts_those_that_stand_in_the_range(
    blocks: list[str],
    dates: int,
    unsure: int,
    first: int | None,
    last: int | None,
    is_open: int,
) -> None:
    result = result_of(blocks)

    facts = summarise_dates(result, find_details(result))

    assert (facts.dates, facts.dates_unsure) == (dates, unsure)
    assert (facts.date_first, facts.date_last) == (first, last)
    assert facts.dates_open == is_open


def test_no_dates_and_no_edges_are_the_same_thing() -> None:
    pieces = [
        *(
            "12/03/26",
            "03/04/2026",
            "25.03.26",
            "12-Mar-26",
            "5 May 2025",
            "31/02/2026",
        ),
        *("March 2026", "12 March", "2026", "26", "DOB ", "born ", "dated ", "or "),
        *("-", "/", ".", " ", " ", "\n", "|"),
    ]
    seeded = random.Random(374)  # noqa: S311
    seen: set[bool] = set()
    for _ in range(800):
        text = "".join(seeded.choices(pieces, k=seeded.randrange(1, 12)))
        result = result_of(text)

        facts = summarise_dates(result, find_details(result))

        none = facts.dates == 0
        assert none == (facts.date_first is None) == (facts.date_last is None), text
        assert facts.dates_unsure <= facts.dates, text
        seen.add(none)
    assert seen == {True, False}
