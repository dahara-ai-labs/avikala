"""Whether the numbers of a financial document add up: bank and card statements.

It works on the tables and the text of a finished result, changes neither, and
uses no model. ``check_statement_result`` takes a result; ``check_statement``
takes its content (``content_of``), so that a caller can put what a person
corrected in place of what was read. ``summary_lines`` says a report in words.

A document that is not certainly a statement is not judged.
"""

from slm_ocr.pipeline.financial.content import (
    Content,
    Place,
    TableBlock,
    TextBlock,
    content_of,
)
from slm_ocr.pipeline.financial.report import (
    AccountFigures,
    Answer,
    Fits,
    Rule,
    StatementCheck,
    StatementFinding,
    StatementReport,
    Why,
    summary_lines,
)
from slm_ocr.pipeline.financial.statement_check import (
    check_statement,
    check_statement_result,
)

__all__ = [
    "AccountFigures",
    "Answer",
    "Content",
    "Fits",
    "Place",
    "Rule",
    "StatementCheck",
    "StatementFinding",
    "StatementReport",
    "TableBlock",
    "TextBlock",
    "Why",
    "check_statement",
    "check_statement_result",
    "content_of",
    "summary_lines",
]
