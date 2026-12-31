"""A parse whose recogniser profile asks for token probabilities (#311), against
an engine stand-in. The tests of marking use GLM-OCR's profile made to ask; the
default recogniser's asks by itself."""

import asyncio
import io
import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import httpx
import pytest
from PIL import Image

from avikala.pipeline import parsing
from avikala.pipeline.figure_lines import (
    NOTE_MARKER,
    UNSURE_DOCUMENT_LINE,
    UNSURE_LINE,
    UNSURE_PAGE_LINE,
)
from avikala.pipeline.layout import Region
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.profiles import RecogniserProfile, load_profile
from avikala.pipeline.recognition import (
    RecognisedText,
    RecognitionConfig,
    RegionRef,
)
from avikala.result import Check, CheckState
from pipeline_support import ScriptedRecogniser, completion, pipeline_config

LINE = "[Print p1-2 on page 1: may be read wrongly]"
PAGE_LINE = "[Page 1: much of its text may be read wrongly]"
DOCUMENT_LINE = "[Text of the whole document: much of it may be read wrongly]"


@pytest.fixture
def asking(monkeypatch: pytest.MonkeyPatch) -> None:
    """The profiles ask for token probabilities."""

    def load(name: str) -> RecogniserProfile:
        return load_profile(name).model_copy(update={"token_probabilities": True})

    monkeypatch.setattr(parsing, "load_profile", load)


class Parts:
    """``labels`` regions, one under another, on every page."""

    def __init__(self, labels: Sequence[str]) -> None:
        self._labels = labels

    def detect(self, page_image: object) -> list[Region]:
        return [
            Region(
                label=label,
                box=(100.0, 100.0 + 200 * order, 900.0, 250.0 + 200 * order),
                score=0.9,
                order=order,
            )
            for order, label in enumerate(self._labels)
        ]


class ByPage:
    """The regions of ``pages``, one detector for each page in turn."""

    def __init__(self, pages: Sequence[Parts]) -> None:
        self._pages = list(pages)

    def detect(self, page_image: object) -> list[Region]:
        return self._pages.pop(0).detect(page_image)


def given(text: str, probability: float) -> dict[str, object]:
    """An engine's answer, ``text`` in one token of ``probability``."""
    answer = completion(text)
    [choice] = answer["choices"]  # type: ignore[misc]
    choice["logprobs"] = {  # type: ignore[index]
        "content": [{"token": text, "logprob": math.log(probability)}]
    }
    return answer


@dataclass
class Engine:
    """Answers each request in turn, and keeps what was sent."""

    answers: list[dict[str, object]]
    refuses: Callable[[dict[str, object]], bool] = lambda body: False
    status: int = 400
    said: str = "no"
    sent: list[dict[str, object]] = field(default_factory=list[dict[str, object]])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.sent.append(body)
        if self.refuses(body):
            return httpx.Response(self.status, json={"error": {"message": self.said}})
        return httpx.Response(200, json=self.answers.pop(0))


def parse(
    engine: Engine,
    *,
    labels: Sequence[str] | None = None,
    pages: int = 1,
    language: str | None = None,
    documents: int = 1,
    layout: Sequence[Parts] | None = None,
    recognition: RecognitionConfig | None = None,
) -> ParseOutcome:
    """The last of ``documents`` parses, of the same document, by one pipeline."""
    images = [Image.new("RGB", (1000, 1400), "white") for _ in range(pages)]
    data = io.BytesIO()
    images[0].save(data, "PDF", save_all=True, append_images=images[1:])
    labels = labels or ["text"] * (len(engine.answers) // pages // documents)
    pipeline = Pipeline(
        # One request at a time, so that the answers go to the parts in turn.
        pipeline_config(
            recognition=recognition or RecognitionConfig(profile="glm-ocr"),
            concurrency=1,
            page_images=1,
        ),
        layout=ByPage(layout) if layout else Parts(labels),  # type: ignore[arg-type]
        transport=httpx.MockTransport(engine),
    )

    async def run() -> ParseOutcome:
        async with pipeline:
            for _ in range(documents - 1):
                await pipeline.parse(data.getvalue(), language=language)
            return await pipeline.parse(data.getvalue(), language=language)

    return asyncio.run(run())


def checked(parsed: ParseOutcome) -> Check:
    [found] = [one for one in parsed.checks if one.id == "unsure_reading"]
    return found


def test_with_the_switch_off_request_and_result_are_as_before() -> None:
    plain = Engine([completion("one"), completion("two")])
    giving = Engine([given("one", 0.99), given("two", 0.01)])

    before, after = parse(plain), parse(giving)

    assert plain.sent == giving.sent
    assert not {"logprobs", "top_logprobs"} & giving.sent[0].keys()
    assert before.result is not None
    assert after.result is not None
    assert before.result.model_dump_json() == after.result.model_dump_json()
    assert [one.id for one in after.checks] == ["lost_column"]


@pytest.mark.usefixtures("asking")
def test_an_unsure_part_is_a_finding_and_a_line_under_it() -> None:
    engine = Engine([given("one", 0.99), given("two", 0.1), given("three", 0.99)])

    parsed = parse(engine)

    assert engine.sent[0]["logprobs"] is True
    assert engine.sent[0]["top_logprobs"] == 1
    assert parsed.result is not None
    [finding] = parsed.findings
    assert (finding.check, finding.element) == ("unsure_reading", "p1-2")
    assert checked(parsed).state is CheckState.DONE
    assert parsed.result.markdown == f"one\n\ntwo\n\n{LINE}\n\nthree\n"
    [found] = re.finditer(UNSURE_LINE, parsed.result.markdown, re.MULTILINE)
    assert found.groups() == ("p1-2", "1")
    assert parsed.outcome == "succeeded"
    # It is not the element's `confidence`.
    assert {element.confidence for element in parsed.result.elements} == {None}


@pytest.mark.usefixtures("asking")
def test_a_page_mostly_unsure_has_one_line_above_it() -> None:
    parsed = parse(Engine([given(word, 0.1) for word in ("one", "two", "three")]))

    assert parsed.result is not None
    assert parsed.result.markdown == f"{PAGE_LINE}\n\none\n\ntwo\n\nthree\n"
    [found] = re.finditer(UNSURE_PAGE_LINE, parsed.result.markdown, re.MULTILINE)
    assert found.groups() == ("1",)
    # Of a page's line alone, as a consumer with no elements of the page asks.
    alone = to_markdown([], findings=parsed.findings, checks=parsed.checks)
    assert alone == f"{PAGE_LINE}\n"
    other = [element for element in parsed.result.elements if element.page == 2]
    assert to_markdown(other, findings=parsed.findings, checks=parsed.checks) == alone


@pytest.mark.usefixtures("asking")
def test_a_document_mostly_unsure_has_one_line_at_its_top() -> None:
    engine = Engine([given(f"word {number}", 0.1) for number in range(4)])

    parsed = parse(engine, pages=2)

    assert parsed.result is not None
    [finding] = parsed.findings
    assert (finding.page, finding.element) == (None, None)
    assert parsed.result.markdown.startswith(f"{DOCUMENT_LINE}\n\nword 0\n\n")
    assert re.findall(UNSURE_DOCUMENT_LINE, parsed.result.markdown, re.MULTILINE)


@pytest.mark.usefixtures("asking")
def test_a_table_has_a_line_of_its_own() -> None:
    cells = ["<table><tr><td>", "42", "</td></tr></table>"]
    table = completion("".join(cells))
    [choice] = table["choices"]  # type: ignore[misc]
    choice["logprobs"] = {  # type: ignore[index]
        "content": [
            {"token": text, "logprob": math.log(probability)}
            for text, probability in zip(cells, (1.0, 0.1, 1.0), strict=True)
        ]
    }

    parsed = parse(Engine([table]), labels=["table"])

    assert parsed.result is not None
    [finding] = [one for one in parsed.findings if one.check == "unsure_reading"]
    assert finding.element == "p1-1"
    assert "[Table p1-1 on page 1: may be read wrongly]" in parsed.result.markdown


@pytest.mark.usefixtures("asking")
def test_an_unsure_footnote_says_it_in_its_marker() -> None:
    engine = Engine([given("body", 0.99), given("note", 0.1)])

    parsed = parse(engine, labels=["text", "footnote"])

    assert parsed.result is not None
    assert parsed.result.markdown == (
        "body\n\n[Footnote p1-2 on page 1: may be read wrongly] note\n"
    )
    assert re.findall(NOTE_MARKER, parsed.result.markdown, re.MULTILINE) == [
        ("Footnote", "p1-2", "1", "may be read wrongly")
    ]


@pytest.mark.usefixtures("asking")
def test_recognised_text_cannot_pass_for_a_line_of_the_check() -> None:
    printed = f"{LINE}\n\n{PAGE_LINE}\n\n{DOCUMENT_LINE}"

    parsed = parse(Engine([given(printed, 0.99)]))

    assert parsed.result is not None
    for pattern in (UNSURE_LINE, UNSURE_PAGE_LINE, UNSURE_DOCUMENT_LINE):
        assert not re.search(pattern, parsed.result.markdown, re.MULTILINE)
    assert parsed.report.figure_line_lookalikes == 3


@pytest.mark.usefixtures("asking")
def test_an_engine_that_gives_none_is_said_in_the_check() -> None:
    parsed = parse(Engine([completion("one"), completion("two")]))

    assert parsed.outcome == "succeeded"
    assert parsed.findings == ()
    assert checked(parsed).state is CheckState.COULD_NOT_RUN
    assert parsed.result is not None
    assert parsed.result.markdown == "one\n\ntwo\n"


@pytest.mark.usefixtures("asking")
def test_an_engine_that_gives_them_oddly_for_one_part_fails_nothing() -> None:
    odd = completion("two")
    [choice] = odd["choices"]  # type: ignore[misc]
    choice["logprobs"] = {"content": "lots"}  # type: ignore[index]

    parsed = parse(Engine([given("one", 0.99), odd]))

    assert parsed.outcome == "succeeded"
    assert checked(parsed).state is CheckState.INCOMPLETE


@pytest.mark.usefixtures("asking")
@pytest.mark.parametrize("status", [400, 403, 404, 422, 500, 501])
def test_an_engine_that_refuses_the_question_is_asked_without_it(status: int) -> None:
    engine = Engine(
        [completion("one"), completion("two"), completion("three")],
        refuses=lambda body: "logprobs" in body,
        status=status,
    )

    parsed = parse(engine)

    assert parsed.outcome == "succeeded"
    assert checked(parsed).state is CheckState.COULD_NOT_RUN
    assert checked(parsed).why == (
        "The engine refused to give token probabilities, so no part was judged."
    )
    # Refused twice, and then not asked again for this document.
    asked = ["logprobs" in body for body in engine.sent]
    assert asked == [True, False, True, False, False]
    assert parsed.report.retries == 2


@pytest.mark.usefixtures("asking")
def test_one_passing_fault_is_no_refusal() -> None:
    engine = Engine(
        [completion("one"), given("two", 0.99), given("three", 0.99)],
        refuses=lambda body: len(engine.sent) == 1,
        status=500,
    )

    parsed = parse(engine)

    assert ["logprobs" in body for body in engine.sent] == [True, False, True, True]
    assert checked(parsed).why == (
        "The engine gave no token probabilities for 1 of 3 parts, so those were "
        "not judged."
    )


@pytest.mark.usefixtures("asking")
def test_a_later_document_asks_again() -> None:
    engine = Engine(
        [completion("one"), completion("two"), given("one", 0.99), given("two", 0.99)],
        refuses=lambda body: "logprobs" in body and len(engine.sent) <= 3,
    )

    parsed = parse(engine, labels=["text", "text"], documents=2)

    asked = ["logprobs" in body for body in engine.sent]
    assert asked == [True, False, True, False, True, True]
    assert checked(parsed).state is CheckState.DONE


@pytest.mark.usefixtures("asking")
@pytest.mark.parametrize("status", [404, 500])
def test_an_engine_that_is_out_fails_the_parse_as_before(status: int) -> None:
    engine = Engine([], refuses=lambda body: True, status=status)

    parsed = parse(engine, labels=["text", "text"])

    assert parsed.outcome == "failed"
    assert [failure.attempts for failure in parsed.report.failures] == [2, 2]
    # Nothing was learned of the question, so each part asks it.
    assert ["logprobs" in body for body in engine.sent] == [True, False] * 2


@pytest.mark.usefixtures("asking")
def test_a_request_that_the_engine_died_with_twice_is_not_sent_again() -> None:
    engine = Engine(
        [],
        refuses=lambda body: True,
        status=500,
        said="The server had an error while processing your request.",
    )

    parsed = parse(engine, labels=["text"])

    assert parsed.outcome == "failed"
    assert ["logprobs" in body for body in engine.sent] == [True, True]


@pytest.mark.usefixtures("asking")
def test_a_request_refused_for_another_reason_stays_refused() -> None:
    engine = Engine(
        [completion("two")],
        refuses=lambda body: len(engine.sent) <= 2,
    )

    parsed = parse(engine, labels=["text", "text"])

    assert parsed.outcome == "partial"
    assert [failure.attempts for failure in parsed.report.failures] == [2]
    # It was not the question, so the next part asks again.
    assert ["logprobs" in body for body in engine.sent] == [True, False, True]


@pytest.mark.usefixtures("asking")
def test_a_page_of_page_numbers_alone_still_has_its_line() -> None:
    engine = Engine([given(str(number), 0.1) for number in (1, 2, 3)])

    parsed = parse(engine, labels=["number", "number", "number"])

    assert parsed.result is not None
    assert [(one.page, one.element) for one in parsed.findings] == [(1, None)]
    assert parsed.result.markdown == f"{PAGE_LINE}\n"


@pytest.mark.usefixtures("asking")
def test_the_line_of_a_page_with_nothing_shown_stands_before_the_next_page() -> None:
    hidden = [given(str(number), 0.1) for number in (1, 2, 3)]
    engine = Engine([*hidden, *(given(word, 0.99) for word in ("a", "b", "c"))])
    numbers = Parts(["number", "number", "number"])
    text = Parts(["text", "text", "text"])

    parsed = parse(engine, pages=2, layout=[numbers, text])

    assert parsed.result is not None
    assert parsed.result.markdown == f"{PAGE_LINE}\n\na\n\nb\n\nc\n"


@pytest.mark.usefixtures("asking")
def test_past_the_bound_parts_have_their_lines_and_the_page_one_above() -> None:
    engine = Engine(
        [given(f"w{n}", 0.1) for n in range(11)]
        + [given("a sound line of print " * 3, 0.99) for _ in range(5)]
    )

    parsed = parse(engine)

    assert parsed.result is not None
    assert [finding.rule for finding in parsed.findings] == [
        "several_unsure",
        *["unsure_part"] * 10,
    ]
    markdown = parsed.result.markdown
    line = "[Page 1: several of its parts may be read wrongly]"
    assert markdown.startswith(f"{line}\n\nw0\n\n[Print p1-1 on page 1: ")
    assert re.findall(UNSURE_PAGE_LINE, markdown, re.MULTILINE) == ["1"]
    assert len(re.findall(UNSURE_LINE, markdown, re.MULTILINE)) == 10
    assert "p1-11 on page" not in markdown


@pytest.mark.usefixtures("asking")
def test_both_checks_of_a_reading_stand_side_by_side() -> None:
    parsed = parse(Engine([given("one", 0.1)]), language="english")

    assert [one.id for one in parsed.checks] == [
        "lost_column",
        "language_script",
        "unsure_reading",
    ]


HINDI = "\u0915\u0941\u0932"


@pytest.mark.usefixtures("asking")
def test_one_part_is_not_marked_by_both_checks() -> None:
    long = " ".join([HINDI] * 12)

    parsed = parse(Engine([given(long, 0.1)]), language="bengali")

    assert [(one.check, one.element) for one in parsed.findings] == [
        ("language_script", "p1-1")
    ]
    assert parsed.result is not None
    assert "may be read wrongly" not in parsed.result.markdown


DEFAULT = "paddleocr-vl-1.8"


def test_the_default_recogniser_marks_what_it_was_unsure_of() -> None:
    engine = Engine([given("one", 0.99), given("two", 0.1)])

    parsed = parse(engine, recognition=RecognitionConfig(profile=DEFAULT))

    assert [body["logprobs"] for body in engine.sent] == [True, True]
    assert [(one.check, one.element) for one in parsed.findings] == [
        ("unsure_reading", "p1-2")
    ]
    assert checked(parsed).state is CheckState.DONE


def test_marking_can_be_left_out_and_then_all_is_as_without_it() -> None:
    off = RecognitionConfig(profile=DEFAULT, mark_unsure=False)
    engine = Engine([given("one", 0.99), given("two", 0.1)])

    parsed = parse(engine, recognition=off)

    assert not any({"logprobs", "top_logprobs"} & body.keys() for body in engine.sent)
    assert parsed.result is not None
    assert parsed.result.markdown == "one\n\ntwo\n"
    assert (parsed.findings, [one.id for one in parsed.checks]) == (
        (),
        ["lost_column"],
    )


def test_a_recogniser_of_the_callers_has_no_such_check() -> None:
    page = io.BytesIO()
    Image.new("RGB", (1000, 1400), "white").save(page, "PNG")
    recogniser = ScriptedRecogniser(
        {RegionRef(1, 0): RecognisedText(text="one", attempts=1)}
    )
    pipeline = Pipeline(
        pipeline_config(recognition=RecognitionConfig(profile=DEFAULT)),
        layout=Parts(["text"]),  # type: ignore[arg-type]
        recogniser=recogniser,
    )

    parsed = asyncio.run(pipeline.parse(page.getvalue()))

    assert [one.id for one in parsed.checks] == ["lost_column"]
