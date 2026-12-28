"""``just modal-spend``, and the settings the guard takes from the environment."""

import io
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

import modal
import pytest

from slm_ocr_modal import spend
from slm_ocr_modal.budget import (
    BillingSpendReader,
    Budget,
    Guard,
    LedgerSpendReader,
    RefusedError,
    create_ledger,
    default_ledger_path,
    guard_from_environment,
    read_ledger,
)

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=30)


class Summary(NamedTuple):
    metered_cost: Decimal
    billed_cost: Decimal


def summary(cycle: datetime) -> Summary:
    return Summary(Decimal("12.34"), Decimal("0.21"))


def no_summary(cycle: datetime) -> Summary:
    raise PermissionError("billing of someone's workspace")


def rates() -> str:
    return "Modal's own table of rates"


class Run(NamedTuple):
    status: int
    output: str


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    return tmp_path / "config" / "ledger.json"


@pytest.fixture
def modal_spend(ledger: Path) -> Callable[..., Run]:
    def run(
        *arguments: str,
        environment: dict[str, str] | None = None,
        billing: Callable[[datetime], Summary] = summary,
        modal_rates: Callable[[], str] = rates,
        now: datetime = NOW,
    ) -> Run:
        out = io.StringIO()
        status = spend.main(
            arguments,
            {"SLM_OCR_MODAL_BUDGET": "50"} | (environment or {}),
            out,
            ledger=ledger,
            summary=billing,
            rates=modal_rates,
            clock=lambda: now,
        )
        return Run(status, out.getvalue())

    return run


def test_it_prints_the_cost_and_what_the_guard_would_allow(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")
    before = ledger.read_bytes()

    run = modal_spend()

    assert run.status == 0
    assert "metered $12.34" in run.output
    assert "billed $0.21" in run.output
    # 50 - 5 - 12.34
    assert "a ceiling of up to $32.66" in run.output
    assert "Modal's own table of rates" in run.output
    assert "L4 $0.000206" in run.output
    assert "2026-12-27" in run.output
    assert ledger.read_bytes() == before


def test_it_lists_the_sessions_it_adds(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")
    guard = Guard(
        ledger,
        BillingSpendReader(summary),
        budget=Budget(Decimal(50)),
        clock=lambda: NOW,
    )
    session = guard.admit("engine", Decimal("2"), LIMIT)

    run = modal_spend()

    assert f"{session} engine" in run.output
    assert "open" in run.output
    # 50 - 5 - 12.34 - 2
    assert "a ceiling of up to $30.66" in run.output


def test_without_being_asked_it_creates_no_ledger(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    run = modal_spend()

    assert run.status == 1
    assert "metered $12.34" in run.output
    assert "would refuse" in run.output
    assert "--create-ledger" in run.output
    assert not ledger.parent.exists()


def test_a_failed_billing_read_says_the_guard_would_refuse(
    modal_spend: Callable[..., Run],
) -> None:
    def no_rates() -> str:
        raise ConnectionError("rates of someone's workspace")

    modal_spend("--create-ledger")

    run = modal_spend(billing=no_summary, modal_rates=no_rates)

    assert run.status == 1
    assert "would refuse every session: PermissionError" in run.output
    assert "billing summary could not be read: PermissionError" in run.output
    assert "rates could not be read: ConnectionError" in run.output
    # What the client answers can name the workspace.
    assert "someone" not in run.output


def test_with_the_ledger_reader_it_asks_modal_nothing(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    def never() -> str:
        raise AssertionError("asked Modal")

    def never_summary(cycle: datetime) -> Summary:
        raise AssertionError("asked Modal")

    environment = {"SLM_OCR_MODAL_SPEND_READER": "ledger"}

    def ledger_spend(*arguments: str) -> Run:
        return modal_spend(
            *arguments,
            environment=environment,
            billing=never_summary,
            modal_rates=never,
        )

    run = ledger_spend("--create-ledger")

    assert run.status == 1
    assert "no outside-spend figure for 2026-12" in run.output

    run = ledger_spend("--outside-spend", "3.50")

    assert run.status == 0
    assert "outside spend $3.50" in run.output
    # 50 - 5 - 3.50
    assert "a ceiling of up to $41.50" in run.output
    assert read_ledger(ledger).outside_spend == {"2026-12": Decimal("3.50")}


@pytest.mark.parametrize("budget", ["10", "17.34", "17.349"])
def test_over_the_budget_it_allows_nothing(
    modal_spend: Callable[..., Run], budget: str
) -> None:
    """Spent past, spent to the cent, and less than a cent left."""
    modal_spend("--create-ledger")

    run = modal_spend(environment={"SLM_OCR_MODAL_BUDGET": budget})

    assert run.status == 1
    assert "a ceiling of up to $0.00" in run.output


def test_it_ends_a_session_whose_launcher_is_gone(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")
    guard = Guard(
        ledger,
        BillingSpendReader(summary),
        budget=Budget(Decimal(50)),
        clock=lambda: NOW,
    )
    session = guard.admit("engine", Decimal("2"), LIMIT)

    run = modal_spend("--end-session", session, now=NOW + timedelta(days=2))

    assert run.status == 0
    [ended] = read_ledger(ledger).sessions
    # Its app may have run until now, so that is when it is taken to have ended,
    # and its ceiling counts for 24 hours more: 50 - 5 - 12.34 - 2.
    assert ended.ended == NOW + timedelta(days=2)
    assert "a ceiling of up to $30.66" in run.output
    assert "open past its limit" in run.output


def test_a_session_ended_within_its_limit_says_nothing_of_an_overrun(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")
    guard = Guard(
        ledger,
        BillingSpendReader(summary),
        budget=Budget(Decimal(50)),
        clock=lambda: NOW,
    )
    session = guard.admit("engine", Decimal("2"), LIMIT)

    run = modal_spend("--end-session", session, now=NOW + timedelta(minutes=5))

    [ended] = read_ledger(ledger).sessions
    assert ended.ended == NOW + timedelta(minutes=5)
    assert "past its limit" not in run.output


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("SLM_OCR_MODAL_BUDGET", "0"),
        ("SLM_OCR_MODAL_BUDGET", "thirty"),
        ("SLM_OCR_MODAL_RESERVE", "-1"),
        ("SLM_OCR_MODAL_SPEND_READER", "billing-or-ledger"),
    ],
)
def test_a_session_is_ended_by_hand_whatever_the_settings(
    modal_spend: Callable[..., Run], ledger: Path, variable: str, value: str
) -> None:
    modal_spend("--create-ledger")
    guard = Guard(
        ledger,
        BillingSpendReader(summary),
        budget=Budget(Decimal(50)),
        clock=lambda: NOW,
    )
    session = guard.admit("engine", Decimal("2"), LIMIT)

    run = modal_spend("--end-session", session, environment={variable: value})

    [ended] = read_ledger(ledger).sessions
    assert ended.ended == NOW
    assert f"ended session {session}" in run.output
    # The setting is still wrong, and said so.
    assert run.status == 2
    assert variable in run.output


def test_a_change_that_cannot_be_made_is_an_error(
    modal_spend: Callable[..., Run],
) -> None:
    modal_spend("--create-ledger")

    again = modal_spend("--create-ledger")
    unknown = modal_spend("--end-session", "nothing")

    assert again.status == 1
    assert "already a ledger" in again.output
    assert unknown.status == 1
    assert "no session nothing" in unknown.output


@pytest.mark.parametrize("amount", ["-1", "much", "NaN", "inf"])
def test_an_outside_spend_that_is_no_amount_is_a_usage_error(
    modal_spend: Callable[..., Run], ledger: Path, amount: str
) -> None:
    modal_spend("--create-ledger")

    with pytest.raises(SystemExit) as stopped:
        modal_spend("--outside-spend", amount)

    assert stopped.value.code == 2
    assert read_ledger(ledger).outside_spend == {}


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("SLM_OCR_MODAL_SPEND_READER", "billing-or-ledger"),
        ("SLM_OCR_MODAL_BUDGET", "fifty"),
        ("SLM_OCR_MODAL_BUDGET", "0"),
        ("SLM_OCR_MODAL_RESERVE", "-1"),
    ],
)
def test_a_wrong_setting_is_an_error(
    modal_spend: Callable[..., Run], ledger: Path, variable: str, value: str
) -> None:
    run = modal_spend("--create-ledger", environment={variable: value})

    assert run.status == 2
    assert variable in run.output
    assert not ledger.exists()


def test_the_billing_reader_and_the_reserve_have_defaults() -> None:
    guard = guard_from_environment({"SLM_OCR_MODAL_BUDGET": "30"})

    assert isinstance(guard.reader, BillingSpendReader)
    assert guard.ledger == default_ledger_path()
    assert guard.require_budget() == Budget(Decimal(30), Decimal(5))


def test_the_settings_name_the_reader_the_budget_and_the_reserve() -> None:
    guard = guard_from_environment(
        {
            "SLM_OCR_MODAL_SPEND_READER": "ledger",
            "SLM_OCR_MODAL_BUDGET": "20.50",
            "SLM_OCR_MODAL_RESERVE": "0",
        }
    )

    assert isinstance(guard.reader, LedgerSpendReader)
    assert guard.require_budget() == Budget(Decimal("20.50"), Decimal(0))


def test_a_variable_that_is_empty_counts_as_not_set() -> None:
    guard = guard_from_environment(
        {"SLM_OCR_MODAL_SPEND_READER": "", "SLM_OCR_MODAL_RESERVE": ""}
        | {"SLM_OCR_MODAL_BUDGET": "30"}
    )

    assert isinstance(guard.reader, BillingSpendReader)
    assert guard.require_budget().reserve == Decimal(5)


@pytest.mark.parametrize("environment", [{}, {"SLM_OCR_MODAL_BUDGET": ""}])
def test_the_budget_has_no_default(environment: dict[str, str], tmp_path: Path) -> None:
    """A default is what would be used by mistake."""
    ledger = tmp_path / "ledger.json"
    create_ledger(ledger)
    guard = guard_from_environment(environment, ledger=ledger)

    with pytest.raises(RefusedError) as refused:
        guard.admit("engine", Decimal("0.01"), LIMIT)

    message = str(refused.value)
    assert "SLM_OCR_MODAL_BUDGET is not set" in message
    assert "export SLM_OCR_MODAL_BUDGET=<dollars>" in message
    assert read_ledger(ledger).sessions == []


def test_without_a_budget_it_still_shows_what_was_spent(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")

    run = modal_spend(environment={"SLM_OCR_MODAL_BUDGET": ""})

    assert run.status == 0, run.output
    assert "budget not set" in run.output
    assert "metered $12.34" in run.output
    assert "the month's spend, as the guard counts it: $12.34" in run.output
    assert "would refuse every session" in run.output
    assert "SLM_OCR_MODAL_BUDGET is not set" in run.output
    assert "a ceiling of up to" not in run.output


def test_without_a_budget_it_still_changes_the_ledger(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    run = modal_spend("--create-ledger", environment={"SLM_OCR_MODAL_BUDGET": ""})

    assert run.status == 0, run.output
    assert ledger.is_file()


def test_without_a_budget_a_spend_that_cannot_be_counted_is_still_an_error(
    modal_spend: Callable[..., Run],
) -> None:
    modal_spend("--create-ledger")

    run = modal_spend(environment={"SLM_OCR_MODAL_BUDGET": ""}, billing=no_summary)

    assert run.status == 1


def test_a_wrong_setting_refuses_a_guard() -> None:
    with pytest.raises(RefusedError, match="SLM_OCR_MODAL_SPEND_READER"):
        guard_from_environment({"SLM_OCR_MODAL_SPEND_READER": "auto"})


def test_the_ledger_is_in_the_home_directory(home: Path) -> None:
    assert default_ledger_path() == home / ".config" / "slm-ocr" / "modal-ledger.json"


@pytest.mark.parametrize("empty", [{}, {"MODAL_PROFILE": ""}])
def test_without_a_named_profile_the_ledger_is_the_one_it_was(
    home: Path, empty: dict[str, str]
) -> None:
    assert default_ledger_path(empty).name == "modal-ledger.json"


def test_a_named_profile_has_a_ledger_of_its_own_that_does_not_name_it(
    home: Path,
) -> None:
    """A profile can be another workspace, with a spend and a budget of its own."""
    first = default_ledger_path({"MODAL_PROFILE": "someone-s-workspace"})
    other = default_ledger_path({"MODAL_PROFILE": "another"})

    assert first.parent == home / ".config" / "slm-ocr"
    assert len({first.name, other.name, "modal-ledger.json"}) == 3
    assert first == default_ledger_path({"MODAL_PROFILE": "someone-s-workspace"})
    assert "someone" not in str(first)
    assert (
        guard_from_environment({"MODAL_PROFILE": "someone-s-workspace"}).ledger == first
    )


def test_the_commands_use_the_named_profile_s_ledger(home: Path) -> None:
    environment = {
        "MODAL_PROFILE": "another",
        "SLM_OCR_MODAL_SPEND_READER": "ledger",
    }
    ledger = default_ledger_path(environment)
    out = io.StringIO()

    spend.main(["--create-ledger"], environment, out, clock=lambda: NOW)

    assert ledger.is_file()
    assert not default_ledger_path({}).exists()
    # Ending a session, which is done before the settings are read, too.
    session = guard_from_environment(
        environment | {"SLM_OCR_MODAL_BUDGET": "30"}, clock=lambda: NOW
    )
    spend.main(["--outside-spend", "0"], environment, out, clock=lambda: NOW)
    session_id = session.admit("engine", Decimal("0.01"), LIMIT)

    spend.main(["--end-session", session_id], environment, out, clock=lambda: NOW)

    assert read_ledger(ledger).sessions[0].ended == NOW


@pytest.mark.parametrize(
    ("tokens", "named"),
    [
        (["MODAL_TOKEN_ID"], "MODAL_TOKEN_ID is set"),
        (["MODAL_TOKEN_SECRET"], "MODAL_TOKEN_SECRET is set"),
        (
            ["MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"],
            "MODAL_TOKEN_ID and MODAL_TOKEN_SECRET are set",
        ),
    ],
)
def test_a_token_over_a_named_profile_refuses_a_session(
    home: Path, tokens: list[str], named: str
) -> None:
    """Modal's client takes a token over a profile's, so the session would run in
    the token's workspace and be recorded in the profile's ledger."""
    environment = {"MODAL_PROFILE": "another", "SLM_OCR_MODAL_BUDGET": "30"}
    environment |= dict.fromkeys(tokens, "s3cret")
    create_ledger(default_ledger_path(environment))
    guard = guard_from_environment(environment, clock=lambda: NOW)

    for refused_at in (
        guard.require_budget,
        lambda: guard.admit("engine", Decimal("0.01"), LIMIT),
    ):
        with pytest.raises(RefusedError, match=named) as refused:
            refused_at()
        assert "s3cret" not in str(refused.value)

    assert read_ledger(default_ledger_path(environment)).sessions == []


@pytest.mark.parametrize(
    "environment",
    [
        {"MODAL_TOKEN_ID": "s3cret", "MODAL_TOKEN_SECRET": "s3cret"},
        {"MODAL_PROFILE": "another", "MODAL_TOKEN_ID": ""},
        {"MODAL_PROFILE": "another"},
    ],
    ids=["token-alone", "empty-token", "profile-alone"],
)
def test_a_token_or_a_profile_alone_does_not_refuse(
    environment: dict[str, str],
) -> None:
    guard = guard_from_environment(environment | {"SLM_OCR_MODAL_BUDGET": "30"})

    assert guard.require_budget().budget == Decimal(30)


def test_modal_spend_says_that_a_token_over_a_profile_is_refused(
    modal_spend: Callable[..., Run],
) -> None:
    modal_spend("--create-ledger")

    run = modal_spend(
        environment={"MODAL_PROFILE": "another", "MODAL_TOKEN_ID": "s3cret"}
    )

    assert run.status == 1
    assert "would refuse every session: MODAL_TOKEN_ID is set" in run.output
    assert "a ceiling of up to" not in run.output
    assert "s3cret" not in run.output


def test_a_cent_left_is_something_to_allow(
    modal_spend: Callable[..., Run],
) -> None:
    modal_spend("--create-ledger")

    run = modal_spend(environment={"SLM_OCR_MODAL_BUDGET": "17.35"})

    assert run.status == 0
    assert "a ceiling of up to $0.01" in run.output


def test_the_command_runs(home: Path) -> None:
    """As the recipe runs it, with the ledger reader, so that nothing is asked
    of Modal."""
    result = subprocess.run(
        [sys.executable, "-m", "slm_ocr_modal.spend", "--create-ledger"],
        env={
            "HOME": str(home),
            "USERPROFILE": str(home),
            "SLM_OCR_MODAL_SPEND_READER": "ledger",
            # The guard rails of conftest.py, which `env` would otherwise drop.
            "MODAL_SERVER_URL": os.environ["MODAL_SERVER_URL"],
            "MODAL_CONFIG_PATH": os.environ["MODAL_CONFIG_PATH"],
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert "no outside-spend figure" in result.stdout
    assert (home / ".config" / "slm-ocr" / "modal-ledger.json").is_file()


def test_modals_rates_are_shown_as_modal_lays_them_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = SimpleNamespace(billing=SimpleNamespace(rates=lambda: "the table"))
    monkeypatch.setattr(modal.Workspace, "from_context", lambda: workspace)

    assert spend.modal_rates() == "the table"


def test_what_the_guard_would_allow_is_not_rounded_up(
    modal_spend: Callable[..., Run],
) -> None:
    modal_spend("--create-ledger")

    def fraction(cycle: datetime) -> Summary:
        return Summary(Decimal("12.345"), Decimal(0))

    run = modal_spend(billing=fraction)

    # 32.655 is left: a session of $32.66 would be refused.
    assert "a ceiling of up to $32.65" in run.output
    assert "metered $12.35" in run.output


def test_a_clock_behind_the_ledger_says_the_guard_would_refuse(
    modal_spend: Callable[..., Run], ledger: Path
) -> None:
    modal_spend("--create-ledger")
    guard = Guard(
        ledger,
        BillingSpendReader(summary),
        budget=Budget(Decimal(50)),
        clock=lambda: NOW,
    )
    guard.admit("engine", Decimal("2"), LIMIT)

    run = modal_spend(now=NOW - timedelta(days=30))

    assert run.status == 1
    assert "would refuse every session: the clock" in run.output
    assert "ceiling of up to" not in run.output
