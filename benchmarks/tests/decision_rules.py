"""Plain rules made up for the tests of the decisions bench."""

from slm_ocr_bench.decisions.interface import Evidence, Question


def by_length(question: Question, evidence: Evidence) -> str:
    """A short line is a title. Often wrong."""
    return "title" if len(str(evidence.fields()["text"])) < 20 else "running header"


def always_a_title(question: Question, evidence: Evidence) -> tuple[str, float]:
    """States a score of its own, and always the same one."""
    return "title", 0.75
