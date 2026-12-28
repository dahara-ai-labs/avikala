"""``just modal-spend``: what the month has cost and what the guard would allow.

It starts nothing on Modal and, unless asked to, writes nothing. Asked to, it
creates the ledger, records this month's spend outside the ledger's sessions, or
ends a session whose launcher is gone. With no budget set it does all of that,
and says that the guard would refuse every session. It exits with 0; 1 if the
month's spend cannot be counted, a change could not be made, or, with a budget
set, the guard would allow no session, not one with a ceiling of a cent; 2 for a
wrong command line or setting.
"""

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path
from typing import TextIO

import modal

from avikala_modal.budget import (
    BUDGET_NOT_SET,
    PRICES,
    READER_VARIABLE,
    BillingSpendReader,
    CostSummary,
    Guard,
    RefusedError,
    Session,
    check_clock,
    create_ledger,
    default_ledger_path,
    end_session,
    guard_from_environment,
    modal_summary,
    money,
    month_of,
    month_sessions,
    month_start,
    read_ledger,
    recent_sessions,
    record_outside_spend,
)


def modal_rates() -> str:
    """Modal's current rates for the workspace, as Modal lays them out."""
    return str(modal.Workspace.from_context().billing.rates())


def _amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}") from None
    if not (amount.is_finite() and amount >= 0):
        raise argparse.ArgumentTypeError(f"not an amount of dollars: {value!r}")
    return amount


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="just modal-spend",
        description="What this month has cost on Modal, and what the guard "
        "would allow. Spends nothing.",
    )
    parser.add_argument(
        "--create-ledger", action="store_true", help="create an empty ledger"
    )
    parser.add_argument(
        "--outside-spend",
        type=_amount,
        metavar="DOLLARS",
        help="record what this month has cost outside the ledger's sessions "
        "(the ledger reader needs it, 0 included)",
    )
    parser.add_argument(
        "--end-session",
        metavar="ID",
        help="record that an open session has ended, once `modal app list` "
        "shows that its app has stopped",
    )
    return parser


def main(
    arguments: Sequence[str],
    environment: Mapping[str, str],
    out: TextIO,
    *,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    rates: Callable[[], str] = modal_rates,
    clock: Callable[[], datetime] | None = None,
) -> int:
    options = _parser().parse_args(arguments)

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    # Before the settings are read: a session that is over has to be ended
    # however the budget is set.
    if options.end_session is not None:
        now = clock() if clock else datetime.now(UTC)
        try:
            path = ledger or default_ledger_path(environment)
            _end_by_hand(path, options.end_session, now, say)
        except (RefusedError, OSError) as error:
            say(str(error))
            return 1

    try:
        guard = guard_from_environment(environment, ledger=ledger)
    except RefusedError as error:
        say(f"wrong setting: {error}")
        return 2
    now = clock() if clock else guard.clock()

    try:
        if options.create_ledger:
            create_ledger(guard.ledger)
            say(f"created the ledger {guard.ledger}")
        if options.outside_spend is not None:
            record_outside_spend(guard.ledger, options.outside_spend, now)
            say(f"recorded the outside spend of {month_of(now)}")
    except (RefusedError, OSError) as error:
        say(str(error))
        return 1

    return _report(guard, now, say, summary, rates)


def _end_by_hand(
    ledger: Path, session_id: str, now: datetime, say: Callable[[str], None]
) -> None:
    """Record that an open session ended now. Not at its limit: a session is left
    open when its app may have outlived that, and the billing data may not hold
    its last hours yet, so its ceiling is to count for 24 hours more (C53). The
    guard errs on the side of refusing."""
    overran: list[bool] = []

    def end(session: Session) -> datetime:
        overran.append(now - session.started > timedelta(seconds=session.limit_seconds))
        return now

    end_session(ledger, session_id, end)
    say(f"ended session {session_id} as of now: its ceiling counts for 24 hours more")
    if any(overran):
        say(
            "it was open past its limit: check Modal's billing for what its app "
            "cost, and with the ledger reader add what passed the ceiling to "
            "--outside-spend"
        )


def _report(
    guard: Guard,
    now: datetime,
    say: Callable[[str], None],
    summary: Callable[[datetime], CostSummary],
    rates: Callable[[], str],
) -> int:
    month = month_of(now)
    billing = isinstance(guard.reader, BillingSpendReader)
    budget = guard.budget
    limits = (
        "budget not set"
        if budget is None
        else f"budget {money(budget.budget)}, reserve {money(budget.reserve)}"
    )
    say(f"{limits}; reader: {'billing' if billing else 'ledger'} ({READER_VARIABLE})")
    say(f"ledger: {guard.ledger}")

    read: CostSummary | None = None
    failure = ""
    if billing:
        try:
            read = summary(month_start(now))
        # The type alone: what Modal answers can name the workspace.
        except Exception as error:
            failure = type(error).__name__
            say(f"Modal's billing summary could not be read: {failure}")
        else:
            say(
                f"Modal's billing summary for {month}: metered "
                f"{money(read.metered_cost)}, billed {money(read.billed_cost)}"
            )

    allowed = Decimal(0)
    counted = False
    try:
        data = read_ledger(guard.ledger)
        check_clock(data, now)
        if billing:
            say("sessions the billing data may not hold yet, which are added:")
            _list(recent_sessions(data, now), say)
            if read is None:
                raise RefusedError(failure)
            spend = BillingSpendReader(lambda cycle: read).month_spend(data, now)
        else:
            say(f"sessions of {month}:")
            _list(month_sessions(data, month), say)
            outside = data.outside_spend.get(month)
            if outside is not None:
                say(f"outside spend {money(outside)}, as recorded")
            spend = guard.reader.month_spend(data, now)
    except RefusedError as error:
        say(f"the guard would refuse every session: {error}")
    else:
        counted = True
        say(f"the month's spend, as the guard counts it: {money(spend)}")
        if guard.overridden is not None:
            say(f"the guard would refuse every session: {guard.overridden}")
        elif budget is None:
            say(f"the guard would refuse every session: {BUDGET_NOT_SET}")
        else:
            left = max(budget.spendable - spend, Decimal(0))
            # Down, so that a session of the figure shown is not refused.
            allowed = left.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            say(f"the guard would allow a session with a ceiling of up to ${allowed}")

    say(f"prices, checked {PRICES.checked} ({PRICES.source}), a second:")
    gpus = ", ".join(f"{gpu} ${price}" for gpu, price in PRICES.gpu.items())
    say(f"  {gpus}, a CPU core ${PRICES.cpu_core}, a GiB ${PRICES.memory_gib}")
    if billing:
        try:
            say(f"Modal's rates now, to compare the prices with:\n{rates()}")
        except Exception as error:
            say(f"Modal's rates could not be read: {type(error).__name__}")
    # With no budget there is no allowance to be at fault for.
    return 0 if allowed or (counted and budget is None) else 1


def _list(sessions: Sequence[Session], say: Callable[[str], None]) -> None:
    for session in sessions:
        ended = f"ended {session.ended:%Y-%m-%d %H:%MZ}" if session.ended else "open"
        say(
            f"  {session.id} {session.app}, started "
            f"{session.started:%Y-%m-%d %H:%MZ}, ceiling {money(session.ceiling)}, "
            f"{ended}"
        )
    if not sessions:
        say("  none")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, sys.stdout))
