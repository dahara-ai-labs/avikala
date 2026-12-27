"""Tests of the adapter for an engine's typed questions, against a stand-in
server on this machine."""

import base64
import json
import time
from pathlib import Path
from typing import Any

import pytest

from decision_support import BUILD, QUESTION, decision_server, props
from engine_server_support import Answer, Asked, closed_port_url, engine_server
from slm_ocr_bench.decisions.engine import SystemOneDecider
from slm_ocr_bench.decisions.interface import DeciderError, Evidence

ORDER = ("running header", "title")
PNG = b"\x89PNG\r\n\x1a\n" + b"made up"
EVIDENCE = Evidence(state={"text": "Results"})


def leaning(request: Any) -> dict[str, object]:
    return {"title": 0.8, "running header": 0.2}


def test_the_request_puts_the_options_in_the_order_given(tmp_path: Path) -> None:
    picture = tmp_path / "line.png"
    picture.write_bytes(PNG)
    evidence = Evidence(state={"text": "Results"}, pictures=(picture,))

    with (
        decision_server(leaning) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
    ):
        found = decider.decide(QUESTION, "plain", ORDER, evidence)

    assert (found.answer, found.decider) == ("title", "made-up")
    assert found.probabilities == {"title": 0.8, "running header": 0.2}
    assert found.seconds > 0
    (asked,) = server.completions
    assert asked.path == "/v1/systemone"
    sent = asked.json()
    assert sent == {
        "state": {"text": "Results"},
        "files": ["data:image/png;base64," + base64.b64encode(PNG).decode()],
        "questions": {
            "title-or-header": {
                "type": "choice",
                "instructions": "What is this line?",
                "criteria": {"running header": None, "title": "A heading of the text"},
            }
        },
    }
    assert list(sent["questions"]["title-or-header"]["criteria"]) == list(ORDER)


def test_a_wording_of_none_and_no_pictures_are_left_out() -> None:
    question = QUESTION.model_copy(update={"wordings": {"bare": None}})

    with (
        decision_server(leaning) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
    ):
        decider.decide(question, "bare", ORDER, EVIDENCE)

    sent = server.completions[0].json()
    assert "files" not in sent
    assert "instructions" not in sent["questions"]["title-or-header"]


def test_the_engine_says_what_build_it_is_and_which_file_it_serves() -> None:
    with (
        decision_server(leaning) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
    ):
        facts = decider.facts()

    # The file's name, without the directory it is in.
    assert (facts.build, facts.model_file) == (BUILD, "made-up-decision.gguf")


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("not JSON", "not JSON"),
        ('{"answers": {}}', "no probability"),
        ('{"answers": {"title-or-header": {}}}', "no probability"),
        ([0.9, None], "no probability for the option 'running header'"),
        ([0.9, 0.05, 0.05], "which is no option"),
        ([1.2, -0.2], "not between 0 and 1"),
        ([float("nan"), 0.5], "not between 0 and 1"),
        ([0.5, 0.48], "sum to 0.9800"),
        ([0.6, 0.45], "sum to 1.0500"),
    ],
)
def test_an_answer_that_is_none_is_an_error(
    body: str | list[float | None], why: str
) -> None:
    if not isinstance(body, str):
        names = ["title", "running header", "caption"]
        given = {n: p for n, p in zip(names, body, strict=False) if p is not None}
        body = json.dumps({"answers": {"title-or-header": {"probabilities": given}}})

    with (
        engine_server(lambda number, asked: (200, {}, body), get=props()) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
        pytest.raises(DeciderError, match=why),
    ):
        decider.decide(QUESTION, "plain", ORDER, EVIDENCE)


def test_a_sum_off_1_by_0_01_is_an_answer() -> None:
    def short(request: Any) -> dict[str, object]:
        return {"title": 0.5, "running header": 0.49}

    with (
        decision_server(short) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
    ):
        assert decider.decide(QUESTION, "plain", ORDER, EVIDENCE).answer == "title"


@pytest.mark.parametrize(
    "answered",
    [
        (500, {}, "the model is not loaded"),
        (501, {}, "not a decision model"),
        (303, {"Location": "http://example.test/"}, ""),
    ],
)
def test_a_wrong_status_is_an_error(answered: Answer) -> None:
    with (
        engine_server(lambda number, asked: answered) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
        pytest.raises(DeciderError, match=f"status {answered[0]}"),
    ):
        decider.decide(QUESTION, "plain", ORDER, EVIDENCE)


def test_no_engine_is_an_error() -> None:
    with (
        SystemOneDecider(closed_port_url(), "made-up") as decider,
        pytest.raises(DeciderError, match="no answer"),
    ):
        decider.decide(QUESTION, "plain", ORDER, EVIDENCE)


def test_an_engine_that_takes_too_long_is_an_error() -> None:
    def late(number: int, asked: Asked) -> Answer:
        time.sleep(0.5)
        return (200, {}, "{}")

    with (
        engine_server(late) as server,
        SystemOneDecider(server.base_url, "made-up", timeout=0.05) as decider,
        pytest.raises(DeciderError, match=r"no answer.*Timeout"),
    ):
        decider.decide(QUESTION, "plain", ORDER, EVIDENCE)


@pytest.mark.parametrize(
    "answered",
    [
        (404, {}, ""),
        (200, {}, "{}"),
        (200, {}, '{"build_info": "/somewhere/build"}'),
    ],
)
def test_an_engine_that_does_not_say_its_build_is_an_error(
    answered: Answer,
) -> None:
    def get(asked: Asked) -> Answer:
        return answered

    with (
        engine_server(lambda number, asked: (200, {}, ""), get=get) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
        pytest.raises(DeciderError, match=r"build|status 404"),
    ):
        decider.facts()


@pytest.mark.parametrize(
    "url",
    [
        "http://example.test:8080",
        "http://127.0.0.1.example.test",
        "http://10.0.0.1:8080",
        "https://127.0.0.1:8080",
        "http://user@127.0.0.1:8080",
        "http://127.0.0.1:8080/elsewhere",
        "127.0.0.1:8080",
        "http://127.0.0.1:port",
    ],
)
def test_only_a_loopback_engine_is_accepted(url: str) -> None:
    with pytest.raises(DeciderError, match="on this machine"):
        SystemOneDecider(url, "made-up")


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:1", "http://localhost:1/", "http://[::1]:1"]
)
def test_loopback_addresses_are_accepted(url: str) -> None:
    with SystemOneDecider(url, "made-up") as decider:
        assert decider.name == "made-up"


def test_a_picture_that_is_neither_png_nor_jpeg_is_an_error(tmp_path: Path) -> None:
    picture = tmp_path / "line.gif"
    picture.write_bytes(b"GIF89a")

    with (
        SystemOneDecider("http://127.0.0.1:1", "made-up") as decider,
        pytest.raises(DeciderError, match=r"line\.gif.*PNG or JPEG"),
    ):
        decider.decide(QUESTION, "plain", ORDER, Evidence({}, (picture,)))


def test_a_jpeg_picture_is_sent_as_one(tmp_path: Path) -> None:
    picture = tmp_path / "line.jpg"
    picture.write_bytes(b"\xff\xd8\xff" + b"made up")

    with (
        decision_server(leaning) as server,
        SystemOneDecider(server.base_url, "made-up") as decider,
    ):
        decider.decide(QUESTION, "plain", ORDER, Evidence({}, (picture,)))

    (sent,) = server.completions[0].json()["files"]
    assert sent.startswith("data:image/jpeg;base64,")
