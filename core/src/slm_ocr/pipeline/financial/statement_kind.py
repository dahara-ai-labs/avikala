"""Is this document a bank or card statement?

The one place where that is decided, so that another way of deciding it takes its
place here. It is decided by plain rules over what was read, and a document that
is not certainly one is not judged.
"""

from dataclasses import dataclass

from slm_ocr.pipeline.financial.statement_reading import Kind, Reading


@dataclass(frozen=True)
class Decision:
    statement: bool
    reason: str


def is_statement(reading: Reading) -> Decision:
    """Whether what was read is a statement, and why or why not."""
    if reading.too_large:
        return Decision(False, "the document is too large to be judged")
    if reading.schedule:
        return Decision(
            False,
            "a table of it is a schedule of interest and principal, whose balance "
            "does not move as a statement's does",
        )
    lines = [line for account in reading.accounts for line in account.lines]
    if not lines:
        return Decision(False, "no table of transactions was found")
    # Many statements print a date only on the first line of a day.
    if 4 * sum(bool(line.date) for line in lines) < len(lines):
        return Decision(False, "the lines of its tables are not dated")
    if any(line.balance is not None for line in lines):
        return Decision(True, "a table of dated transactions with a balance")
    # Two balances for one account, stated apart or in its tables.
    ends = any(
        len(account.stated)
        + sum(entry.kind is Kind.BALANCE for entry in account.entries)
        >= 2
        for account in reading.accounts
    )
    if ends:
        return Decision(
            True, "dated transactions between an opening and a closing balance"
        )
    return Decision(False, "no balance was found to check the transactions against")
