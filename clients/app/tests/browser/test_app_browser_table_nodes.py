"""A long document of many small tables with raised and struck figures stays
within the page's budget of nodes (C321)."""

from pathlib import Path

from browser.conftest import Open
from browser.viewer_support import NODES, open_document
from opened_support import element, files, plain_pages
from webapp_support import running


def _table() -> str:
    head = "<tr><th>Name</th><th>Plan</th><th>Real</th><th>Note</th></tr>"
    rows = "".join(
        f"<tr><td>Item {row}</td><td>{row * 3}.00</td>"
        f"<td>{row * 5}<sup>{row}</sup></td><td><s>9.00</s> 8.00</td></tr>"
        for row in range(1, 7)
    )
    return f"<table>{head}{rows}</table>"


def test_four_tables_a_page_of_five_hundred_pages(
    open_tab: Open, tmp_path: Path
) -> None:
    elements = [
        element(
            number,
            page,
            type="table",
            id=f"t{page}-{number}",
            text=_table(),
            text_format="html",
            bounding_box=[0.05, 0.02 + 0.2 * number, 0.95, 0.18 + 0.2 * number],
        )
        for page in range(1, 501)
        for number in range(1, 5)
    ]
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(500), elements)) as app:
        # Two thousand tables take a slower machine long to open; what is held
        # to a bound here is the nodes of the page.
        page = open_document(tab, app, "opened", timeout=60_000)
        found: list[int] = []
        for number in (1, 250, 400):
            page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
            text = page.locator(f".texts [data-page='{number}'] table").first
            text.wait_for()
            # And scrolled through, a screen at a time.
            for _ in range(6):
                page.evaluate("document.querySelector('.texts').scrollTop += 500")
                page.wait_for_timeout(120)
                found.append(page.evaluate(NODES))
    assert max(found) <= 8000, found
    assert tab.errors == []
