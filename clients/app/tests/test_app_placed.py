"""Where a mark is, in words, in the files that a person is sent: the page, what
it is, and in a table the row by its own words. No identifier of the result."""

from pathlib import Path
from typing import Any

from avikala.result import Element
from avikala_app.placed import Places
from avikala_app.shapes import Finding
from findings_support import opened_document
from opened_support import element, files, plain_pages
from test_app_downloads import download
from test_app_word_and_web import words_of_both
from webapp_support import running

_TABLE = (
    "<table><tr><th>Date</th><th>Details</th><th>Paid out</th></tr>"
    "<tr><td>9 Mar</td><td>Water, Eastmere Supply</td><td>12.00</td></tr>"
    "<tr><td>Carried</td><td>Fee</td><td>2.00</td></tr>"
    "<tr><td>Carried</td><td>Fee</td><td>3.00</td></tr>"
    "<tr><td></td><td></td><td>17.00</td></tr></table>"
)


def _elements(*made: dict[str, Any]) -> list[Element]:
    return [
        Element.model_validate(one | {"reading_order": at})
        for at, one in enumerate(made)
    ]


def _finding(**place: Any) -> Finding:
    given: dict[str, Any] = {
        "id": "f1",
        "check": "tables",
        "kind": "doubtful",
        "page": 1,
        "reason": "Something about this place.",
    }
    return Finding.model_validate(given | place)


def _table(number: int = 1) -> dict[str, Any]:
    return element(number, type="table", text=_TABLE, text_format="html")


def test_a_row_is_named_by_its_first_words_and_a_column_by_its_heading() -> None:
    places = Places(_elements(_table()))

    said = places.of(_finding(element="p1-1", block=1, rows=[2], columns=[3]))

    assert said == "page 1, table, 9 Mar, Water, Eastmere Supply, under “Paid out”"


def test_rows_with_the_same_words_are_told_apart_and_one_with_none_by_number() -> None:
    places = Places(_elements(_table()))

    twice = places.of(_finding(element="p1-1", block=1, rows=[3, 4]))
    bare = places.of(_finding(element="p1-1", block=1, rows=[5]))
    column = places.of(_finding(element="p1-1", block=1, columns=[3]))

    assert twice == "page 1, table, Carried, Fee, row 3 and 1 more row"
    assert bare == "page 1, table, row 5"
    assert column == "page 1, table, the column “Paid out”"


def test_one_of_several_tables_is_said_which_and_a_text_by_its_beginning() -> None:
    long = "The goods were taken in at the back door on the morning of the ninth."
    places = Places(
        _elements(_table(), _table(2), element(3, type="paragraph", text=long))
    )

    second = places.of(_finding(element="p1-2", block=1, rows=[2]))
    text = places.of(_finding(element="p1-3", block=1))

    assert second == "page 1, table 2, 9 Mar, Water, Eastmere Supply"
    assert (
        text
        == "page 1, paragraph beginning “The goods were taken in at the back door…”"
    )
    assert places.of(_finding(element="p9-9")) == "page 1"
    assert places.of(_finding(whole_document=True)) == "the whole document"


def test_parts_of_a_page_that_were_not_read_are_told_apart() -> None:
    places = Places(
        _elements(
            element(1, type="paragraph", text="A line."),
            element(2, status="failed"),
            element(3, status="failed"),
            element(1, 2, status="failed"),
        )
    )

    said = [places.of(_finding(element=one)) for one in ("p1-2", "p1-3")]

    assert said == [
        "page 1, the first paragraph not read",
        "page 1, the second paragraph not read",
    ]
    # One alone is not counted.
    assert places.of(_finding(page=2, element="p2-1")) == "page 2, paragraph"


def test_word_and_the_web_page_name_no_part_of_the_result(tmp_path: Path) -> None:
    table = (
        "<table><tr><th>Item</th><th>Sum</th></tr><tr><td>Tea</td><td>4</td></tr>"
        "<tr><td>Coffee</td><td>3</td></tr><tr><td>Total</td><td>9</td></tr></table>"
    )
    elements = [element(1, type="table", text=table, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        markdown = download(app, "opened", "markdown").body.decode()
        made = words_of_both(app)

    assert "table p1-1" in markdown
    for kind, said in made.items():
        assert "p1-1" not in said, kind
        assert "page 1, table, Total" in said, kind
