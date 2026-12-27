"""What the method's documents say, held to the rules and to the pins."""

import re

from mac_engine import PINS
from slm_ocr_bench.blind import METHOD


def _text(name: str) -> str:
    return (METHOD / name).read_text("utf-8")


def test_only_an_unread_formula_is_set_apart() -> None:
    reader = " ".join(_text("instructions/reader.md").split())

    assert "`announced` only if it stands for a formula" in reader
    assert "any other part is an ordinary loss" in reader


def test_the_rules_say_which_pages_are_scored_and_what_gives_the_verdict() -> None:
    rules = _text("rules.md")

    assert "pages/new25.txt" in rules.partition("## Question 2")[2]
    assert "adjusted" in rules


def test_the_scorer_s_engine_is_the_project_s_pinned_build() -> None:
    readme = _text("README.md")

    assert PINS.engine.url in readme
    assert PINS.engine.sha256 in readme
    assert not re.search(r"Homebrew|brew install", readme)
