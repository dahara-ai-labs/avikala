"""What the reader of a blind comparison is given, made from made-up pages."""

import json
from pathlib import Path

import pytest
from PIL import Image

from avikala_bench.blind import materials

_PAGES = [f"made_up/page.{n}.pdf" for n in range(6)]


def _pdfs(root: Path) -> None:
    (root / "made_up").mkdir(parents=True)
    for page in _PAGES:
        Image.new("RGB", (200, 300), "white").save(root / page, "PDF")


def _outputs(folder: Path, text: str, pages: list[str] = _PAGES) -> Path:
    (folder / "made_up").mkdir(parents=True)
    for page in pages:
        (folder / page.replace(".pdf", ".md")).write_text(text)
    return folder


def test_placeholders_are_made_the_same() -> None:
    text = (
        "A &amp; B\\_1\n\n<!-- image -->\n\n\n<!-- formula-not-decoded -->\n"
        "<!-- element p1-e2 failed -->"
    )

    assert materials.neutral_markdown(text) == (
        "A & B_1\n\n[formula not read]\n[a part not read]\n"
    )


def test_the_lines_of_a_figure_are_left_out_like_a_picture() -> None:
    text = (
        "Above.\n\n[Figure p1-2 on page 1: content not read]\n\n"
        "[Chart p1-3 on page 1: content not read, the text that follows is its "
        "lettering]\n\nQ1\n\n[Chart p1-3 on page 1: end of its lettering]\n\n"
        "<!-- element p1-4 failed -->\n"
        "[Seal p1-4 on page 1: content not read, reading it failed]\n"
    )

    assert materials.neutral_markdown(text) == ("Above.\n\nQ1\n\n[a part not read]\n")


def test_the_line_of_print_that_was_not_read_is_left_to_its_comment() -> None:
    text = (
        "Above.\n\n<!-- element p1-2 failed -->\n\n"
        "[Print p1-2 on page 1: not read]\n\nBelow.\n"
    )

    assert materials.neutral_markdown(text) == (
        "Above.\n\n[a part not read]\n\nBelow.\n"
    )


def test_the_marker_of_a_note_is_left_out_and_the_note_kept() -> None:
    text = (
        "Above.\n\n[Footnote p1-2 on page 1] 1. Once.\n\n"
        "<!-- element p1-3 failed -->\n[Side text p1-3 on page 1: not read]\n"
    )

    assert materials.neutral_markdown(text) == (
        "Above.\n\n1. Once.\n\n[a part not read]\n"
    )


def test_a_page_of_pictures_with_nothing_read_gives_nothing(tmp_path: Path) -> None:
    pdfs, parsed, run = tmp_path / "pdfs", tmp_path / "parsed", tmp_path / "run"
    _pdfs(pdfs)
    (parsed / "made_up").mkdir(parents=True)
    picture = _element(1, "figure", "")
    markdown = "[Figure p1-1 on page 1: content not read]\n"
    (parsed / "made_up/page.0.result.json").write_text(_result([picture], markdown))

    silent = materials.region_materials(_PAGES[:1], parsed, pdfs, run, seed=1)

    assert silent == [{"page": _PAGES[0], "what": "elements and empty Markdown"}]


def test_each_page_gets_a_hidden_number_and_its_converters_hidden_letters() -> None:
    key = materials.assign_sides(_PAGES, ["first", "second"], seed=3)

    assert key == materials.assign_sides(_PAGES, ["first", "second"], seed=3)
    assert sorted(entry["page"] for entry in key.values()) == _PAGES
    assert list(key) == [f"{n:02}" for n in range(1, 7)]
    assert all(set(e["outputs"]) == {"X", "Y"} for e in key.values())
    assert all(
        sorted(e["outputs"].values()) == ["first", "second"] for e in key.values()
    )
    # The letters do not stand for one converter throughout.
    assert len({entry["outputs"]["X"] for entry in key.values()}) == 2


def test_hiding_gives_the_reader_pictures_and_unnamed_outputs(tmp_path: Path) -> None:
    pdfs, run = tmp_path / "pdfs", tmp_path / "run"
    _pdfs(pdfs)
    outputs = {
        "alpha": _outputs(tmp_path / "alpha", "one <!-- image -->"),
        "beta": _outputs(tmp_path / "beta", "two", _PAGES[1:]),
    }

    missing = materials.hide(_PAGES, outputs, pdfs, run, seed=3)

    assert missing == [("beta", _PAGES[0])]
    given = sorted(path.name for path in (run / "reader").iterdir())
    assert given == [
        f"{n:02}{end}" for n in range(1, 7) for end in (".X.md", ".Y.md", ".png")
    ]
    key = json.loads((run / "key.json").read_text())
    assert key["seed"] == 3
    for number, entry in key["pages"].items():
        for letter, converter in entry["outputs"].items():
            text = (run / "reader" / f"{number}.{letter}.md").read_text()
            if (converter, entry["page"]) == ("beta", _PAGES[0]):
                assert text == "\n"
            else:
                assert text == {"alpha": "one\n", "beta": "two\n"}[converter]


def test_a_key_is_not_drawn_again_over_readings(tmp_path: Path) -> None:
    pdfs, run = tmp_path / "pdfs", tmp_path / "run"
    _pdfs(pdfs)
    outputs = {"alpha": _outputs(tmp_path / "alpha", "one")}
    materials.hide(_PAGES, outputs, pdfs, run, seed=3)

    with pytest.raises(FileExistsError):
        materials.hide(_PAGES, outputs, pdfs, run, seed=4)


def test_each_run_draws_its_own_secret_seed(tmp_path: Path) -> None:
    pdfs = tmp_path / "pdfs"
    _pdfs(pdfs)
    outputs = {
        "alpha": _outputs(tmp_path / "alpha", "one"),
        "beta": _outputs(tmp_path / "beta", "two"),
    }

    materials.hide(_PAGES, outputs, pdfs, tmp_path / "first")
    materials.hide(_PAGES, outputs, pdfs, tmp_path / "second")

    first, second = (
        json.loads((tmp_path / name / "key.json").read_text())
        for name in ("first", "second")
    )
    assert first["seed"] != second["seed"]
    # The key is not among what the reader is handed.
    assert not list((tmp_path / "first" / "reader").glob("*key*"))
    again = materials.assign_sides(_PAGES, ["alpha", "beta"], seed=first["seed"])
    assert again == first["pages"]


def _result(elements: list[dict[str, object]], markdown: str) -> str:
    return json.dumps(
        {
            "schema_version": "1.0.0",
            "pages": [{"number": 1, "width": 200, "height": 300, "unit": "point"}],
            "markdown": markdown,
            "elements": elements,
        }
    )


def _element(n: int, kind: str, text: str | None) -> dict[str, object]:
    element: dict[str, object] = {
        "id": f"e{n}",
        "type": kind,
        "page": 1,
        "bounding_box": [0.1, 0.1 * n, 0.9, 0.1 * n + 0.08],
        "reading_order": n,
        "status": "succeeded" if text is not None else "failed",
    }
    if text is None:
        element["error"] = {"message": "made up"}
    else:
        element["text"] = text
    return element


def test_regions_are_numbered_cut_out_and_listed(tmp_path: Path) -> None:
    pdfs, parsed, run = tmp_path / "pdfs", tmp_path / "parsed", tmp_path / "run"
    _pdfs(pdfs)
    (parsed / "made_up").mkdir(parents=True)
    elements = [
        _element(1, "paragraph", "some words"),
        _element(2, "page_footer", "a footer"),
        _element(3, "paragraph", None),
        _element(4, "paragraph", ""),
        _element(5, "figure", ""),
    ]
    (parsed / "made_up/page.0.result.json").write_text(_result(elements, "x"))
    (parsed / "made_up/page.1.result.json").write_text(_result([], ""))

    silent = materials.region_materials(_PAGES[:3], parsed, pdfs, run, seed=1)

    regions = json.loads((run / "regions.json").read_text())
    assert [(r["type"], r.get("unscorable")) for r in regions] == [
        ("paragraph", None),
        ("page_footer", None),
        ("paragraph", "failed"),
        ("paragraph", "no text"),
    ]
    assert all(Path(r["crop"]).is_file() for r in regions[:2])
    assert not any("crop" in r for r in regions[2:])
    index = json.loads((run / "index.json").read_text())
    numbers = {page: n for n, page in index.items()}
    listing = (run / "boxed" / f"{numbers[_PAGES[0]]}.regions.txt").read_text()
    assert listing.split("\n\n") == [
        "[1] (paragraph) some words",
        "[2] (page_footer) a footer",
        "[3] (paragraph) NOT READ: the tool reports a failure",
        "[4] (paragraph) EMPTY TEXT",
        "[5] (figure) no text written\n",
    ]
    assert (run / "boxed" / f"{numbers[_PAGES[0]]}.png").is_file()
    assert (run / "boxed" / f"{numbers[_PAGES[0]]}_clean.png").is_file()
    assert sorted((s["page"], s["what"]) for s in silent) == [
        (_PAGES[0], "region 4 (paragraph) has empty text"),
        (_PAGES[1], "no element on the page"),
        (_PAGES[2], "no result"),
    ]


def test_the_line_under_a_table_is_left_out() -> None:
    text = (
        "Above.\n\n<table></table>\n\n[Table p1-2 on page 1: may have lost a column]\n"
    )

    assert materials.neutral_markdown(text) == "Above.\n\n<table></table>\n"
