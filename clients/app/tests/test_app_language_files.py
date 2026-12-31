"""The language of a document in the files that are taken away (#388): the lines
are core's own, and the JSON is the result as read."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from avikala.pipeline.figure_lines import LATIN_LINE
from avikala.result import Result
from avikala_app.files import Asked, file_of, taken
from avikala_app.language import facts_of
from avikala_app.shapes import Gaps, UnreadPart

_DOCUMENT = f"sha256:{'d' * 64}"
BENGALI = "আমাদের দেশের প্রতিটি গ্রামে একটি করে পাঠাগার থাকা দরকার বলে মনে করি"
HINDI = "हमारे देश के हर गाँव में एक पुस्तकालय होना चाहिए ऐसा हम मानते हैं"
_LINE = "[Print p1-2 on page 1: in another script, may be misread]"
_MARKED = "This part is in Devanagari, though the document was said to be in Bengali"


def result(*texts: str, **more: object) -> dict[str, Any]:
    """A result of one page with a paragraph for each of ``texts``."""
    return {
        "schema_version": "1.1.0",
        "pages": [{"number": 1, "width": 600, "height": 800, "unit": "point"}],
        "markdown": "\n\n".join(texts),
        "elements": [
            {
                "id": f"p1-{at}",
                "type": "paragraph",
                "page": 1,
                "bounding_box": [0.1, 0.1 * at, 0.9, 0.1 * at + 0.05],
                "reading_order": at - 1,
                "status": "succeeded",
                "text": text,
            }
            for at, text in enumerate(texts, 1)
        ],
        **more,
    }


def held(folder: Path, content: dict[str, Any], **more: Any) -> Any:
    data = json.dumps(content, ensure_ascii=False).encode()
    read = Result.model_validate_json(data)
    if code := more.get("language"):
        # As the app gives them: the marks and the check that the screen shows.
        said = facts_of(read, code, "0")
        assert said.check is not None
        more |= {"findings": said.findings, "checks": [said.check]}
    path = folder / "result.json"
    path.write_bytes(data)
    given: dict[str, Any] = {
        "do": "file",
        "result": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "document": _DOCUMENT,
        "name": "scan.pdf",
    }
    found = taken(Asked(**(given | more)))
    assert found is not None
    return found, data


def markdown(found: Any, *, as_read: bool = False) -> str:
    return file_of(found, "markdown", as_read=as_read).decode()


@pytest.mark.parametrize("as_read", [False, True])
def test_the_markdown_has_core_s_line_by_the_part(
    tmp_path: Path, as_read: bool
) -> None:
    found, _ = held(tmp_path, result(BENGALI, HINDI), language="bn")

    said = markdown(found, as_read=as_read)

    assert f"{HINDI}\n\n{_LINE}" in said
    assert said.count("in another script") == 1


def test_no_language_no_line(tmp_path: Path) -> None:
    found, _ = held(tmp_path, result(BENGALI, HINDI))

    assert "in another script" not in markdown(found)


def test_a_document_all_in_latin_letters_is_said_at_the_top(tmp_path: Path) -> None:
    english = "The committee met on Tuesday and agreed the accounts of the year. " * 3
    found, _ = held(tmp_path, result(english), language="bn")

    assert LATIN_LINE in markdown(found)


def test_the_json_is_the_result_as_read_byte_for_byte(tmp_path: Path) -> None:
    found, data = held(tmp_path, result(BENGALI, HINDI), language="bn")

    assert file_of(found, "json", as_read=False) == data


def test_the_json_of_a_reading_that_ended_early_holds_no_named_language(
    tmp_path: Path,
) -> None:
    gaps = Gaps(
        parts=[
            UnreadPart(page=1, id="p1-9", type="paragraph", box=(0.1, 0.8, 0.9, 0.9))
        ]
    )
    found, _ = held(
        tmp_path, result(BENGALI, HINDI), language="bn", gaps=gaps.model_dump()
    )

    written = file_of(found, "json", as_read=False).decode()

    assert "language_script" not in written
    assert "Devanagari, though" not in written


def test_a_result_s_own_findings_of_a_language_give_way_to_the_app_s(
    tmp_path: Path,
) -> None:
    """As of an opened result, read with another language named."""
    own = result(
        BENGALI,
        HINDI,
        findings=[
            {
                "check": "language_script",
                "rule": "other_script",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-1",
                "reason": "This part is in Bengali, though the document was said to "
                "be in Hindi: it may have been misread, compare it with the page.",
            }
        ],
        checks=[{"id": "language_script", "state": "done"}],
    )

    renamed, _ = held(tmp_path, own, language="bn")
    as_it_was, _ = held(tmp_path, own)

    said = markdown(renamed)
    assert f"{HINDI}\n\n{_LINE}" in said
    assert said.count("in another script") == 1
    assert "[Print p1-1 on page 1: in another script" in markdown(as_it_was)
    [finding] = renamed.result.findings
    assert finding.element == "p1-2"
    assert _MARKED in finding.reason
