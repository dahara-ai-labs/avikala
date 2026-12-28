"""The budget guard (C53, ADR 0009).

Before an app starts on Modal, the guard adds the **ceiling** of the session,
the most its functions can be billed for while it lasts, to what the month has
already cost, and refuses the session if the sum passes the budget less a
reserve. It fails closed: whatever it cannot find out refuses.

What the month has cost comes from one ``SpendReader``, chosen by
configuration: the guard never turns to the other when the chosen one fails.

The **ledger** is a file outside the repository, so that every clone and
worktree reads the same one. It holds each session's ceiling, written before the
app starts, under a lock that every launcher takes. Nothing but
``create_ledger`` creates it.
"""

import hashlib
import math
import os
import tempfile
import uuid
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Literal, Protocol

import modal
from filelock import FileLock, Timeout
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from avikala.old_settings import OLD_PREFIX, PREFIX, old_settings_line
from avikala_modal import engines
from avikala_modal.apps import target
from avikala_modal.apps import weights as weights_app

# A billing read and a write are all that happens under the lock.
LOCK_TIMEOUT_SECONDS = 120

_CREATE_HINT = "create it with `just modal-spend --create-ledger`"

# The settings, read from the environment. An empty variable is not set.
READER_VARIABLE = "AVIKALA_MODAL_SPEND_READER"
BUDGET_VARIABLE = "AVIKALA_MODAL_BUDGET"
RESERVE_VARIABLE = "AVIKALA_MODAL_RESERVE"
# Modal's own: the section of its configuration to use, which can be another
# workspace.
PROFILE_VARIABLE = "MODAL_PROFILE"
# Modal's own credentials, which its client takes over those of a profile.
TOKEN_VARIABLES = ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")

# The budget has no default, as a default is what would be used by mistake.
BUDGET_NOT_SET = (
    f"{BUDGET_VARIABLE} is not set, and it has no default. Set it to the "
    "budget agreed for this month, in dollars: "
    f"`export {BUDGET_VARIABLE}=<dollars>` (docs/modal.md, Settings)."
)

# Fixed by the billing read of task 4.1, which the workspace's plan allowed.
DEFAULT_READER = "billing"

# How long billing data may take to hold a session that has ended (C53).
BILLING_DELAY = timedelta(hours=24)

# How far the clock may be behind the latest time in the ledger.
CLOCK_TOLERANCE = timedelta(minutes=5)


class RefusedError(Exception):
    """A session that must not start, or a change to the ledger that must not be
    made. The message says why."""


class AlreadyEndedError(RefusedError):
    """The end of a session that the ledger already holds as ended."""


def money(amount: Decimal) -> str:
    """``amount`` in dollars, rounded up to the cent."""
    return f"${amount.quantize(Decimal('0.01'), rounding=ROUND_UP)}"


def _checked(amount: Decimal, what: str) -> Decimal:
    if not (amount.is_finite() and amount >= 0):
        raise RefusedError(f"{what} {amount} is not an amount of dollars")
    return amount


@dataclass(frozen=True)
class Prices:
    """What Modal charges a second, in dollars, for a preemptible function with
    no region pinned (C54). Pinning a region, or asking not to be preempted,
    costs more and is not priced here."""

    source: str
    checked: date
    cpu_core: Decimal
    memory_gib: Decimal
    gpu: dict[str, Decimal]


# The GPU's price is the pricing page's of 2026-12-23. The core's and the
# gibibyte's are Modal's rates of 2026-12-27 (0.04730 and 0.00800 an hour) taken
# up to the next figure a second, as the page's were just under them.
PRICES = Prices(
    source="https://modal.com/pricing and `modal billing rates`",
    checked=date(2026, 12, 27),
    cpu_core=Decimal("0.00001314"),
    memory_gib=Decimal("0.000002223"),
    gpu={"L4": Decimal("0.000206")},
)

# The names Modal gives the rates of what the table prices, in dollars an hour.
CPU_RATE = "cpu_hour_cost"
MEMORY_RATE = "mem_gib_hour_cost"
GPU_RATE = "gpu_hour_cost_"
"""Followed by the GPU's name in lower case."""

_SECONDS_AN_HOUR = 3600


@dataclass(frozen=True)
class FunctionResources:
    """What one function of an app may use, as the app sets it on Modal. A
    ``None`` is a limit the app does not set."""

    name: str
    gpu: str | None
    cpu_limit: float | None
    """In physical cores."""
    memory_limit_mib: int | None
    max_containers: int | None
    scaledown_window: int = 60
    """In seconds."""


def modal_rate_table() -> Mapping[str, Decimal]:
    """Modal's rates for the workspace of the active Modal profile, by their
    names. It starts nothing."""
    return modal.Workspace.from_context().billing.rates()


def compare_rates(
    functions: Sequence[FunctionResources],
    rates: Mapping[str, Decimal],
    prices: Prices = PRICES,
) -> None:
    """Refuse a session of ``functions`` if Modal's rate for a resource that its
    ceiling prices is above the table's, or cannot be read (C53). A rate the
    ceiling does not use is not looked at."""
    priced = {CPU_RATE: prices.cpu_core, MEMORY_RATE: prices.memory_gib}
    for function in functions:
        if function.gpu in prices.gpu:
            priced[f"{GPU_RATE}{function.gpu.lower()}"] = prices.gpu[function.gpu]
    for name, price in priced.items():
        # The client raises for a name it has deprecated, and a mapping for one
        # it does not have.
        try:
            rate = Decimal(rates[name])
        except Exception as error:
            raise RefusedError(
                f"refused: Modal's rate {name} cannot be read "
                f"({type(error).__name__}), so the table cannot be compared with it"
            ) from None
        if not (rate.is_finite() and rate > 0):
            raise RefusedError(
                f"refused: Modal's rate {name} is {rate}, which is no price to "
                "compare the table with"
            )
        if rate > price * _SECONDS_AN_HOUR:
            raise RefusedError(
                f"refused: Modal's rate {name} is ${rate} an hour, above the "
                f"${price * _SECONDS_AN_HOUR} of the price table of {prices.checked}; "
                "a ceiling would not hold. Correct the table in budget.py."
            )


def container_resources(name: str, container: engines.Container) -> FunctionResources:
    """What the function ``name``, built from ``container``, may use: each limit
    of what it is built from, so that none is copied by hand."""
    return FunctionResources(
        name=name,
        gpu=container.gpu,
        cpu_limit=container.cpu[1],
        memory_limit_mib=container.memory_mib[1],
        max_containers=container.max_containers,
        scaledown_window=container.scaledown_window,
    )


def engine_resources(spec: engines.EngineSpec) -> FunctionResources:
    """What the function that serves ``spec`` may use."""
    return container_resources(engines.FUNCTION_NAME, spec.container)


def target_resources(engine: str) -> list[FunctionResources]:
    """What each function of the Modal target's app, built with ``engine``, may
    use."""
    return [
        container_resources(name, container)
        for name, container in target.containers(engine).items()
    ]


def weights_resources() -> FunctionResources:
    """What the function that downloads the weights may use."""
    return container_resources(weights_app.FUNCTION_NAME, weights_app.CONTAINER)


def session_ceiling(
    functions: Sequence[FunctionResources], limit: timedelta, prices: Prices = PRICES
) -> Decimal:
    """The most that ``functions`` can cost in ``limit``: each resource at its
    limit, in every container the function may have, for the whole time."""
    if not functions:
        raise RefusedError("the app has no function, so it has no ceiling")
    seconds = Decimal(limit // timedelta(microseconds=1)) / 1_000_000
    return sum(
        (_price_a_second(function, prices) * seconds for function in functions),
        Decimal(0),
    )


def _price_a_second(function: FunctionResources, prices: Prices) -> Decimal:
    name = function.name
    cores = function.cpu_limit
    if cores is None or not (math.isfinite(cores) and cores > 0):
        raise RefusedError(f"function {name!r} sets no CPU limit above 0")
    memory = function.memory_limit_mib
    if memory is None or memory <= 0:
        raise RefusedError(f"function {name!r} sets no memory limit above 0")
    containers = function.max_containers
    if containers is None or containers < 1:
        raise RefusedError(f"function {name!r} sets no max_containers of at least 1")
    price = Decimal(str(cores)) * prices.cpu_core
    price += Decimal(memory) / 1024 * prices.memory_gib
    if function.gpu is not None:
        if function.gpu not in prices.gpu:
            raise RefusedError(
                f"function {name!r} asks for the GPU {function.gpu!r}, which has no "
                f"price in the table of {prices.checked}"
            )
        price += prices.gpu[function.gpu]
    return price * containers


_Amount = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
_Month = Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")]


class Session(BaseModel):
    """One session, as the ledger holds it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    app: str
    started: AwareDatetime
    limit_seconds: int = Field(gt=0)
    ceiling: _Amount
    ended: AwareDatetime | None
    """``None`` while the app may be running: a killed launcher leaves it so."""


class LedgerData(BaseModel):
    """The ledger's content. Every field is required, so that a file that has
    lost part of itself is unreadable rather than empty."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    sessions: list[Session]
    outside_spend: dict[_Month, _Amount]
    """By month, as ``2026-12``: what was spent outside the ledger's sessions, as
    the owner gave it. Only the ledger reader uses it."""


def default_ledger_path(environment: Mapping[str, str] | None = None) -> Path:
    """Where the ledger is kept. A profile that ``MODAL_PROFILE`` names has one of
    its own, as it can be another workspace, whose spend and budget are its own.
    The file is named by a digest of the name, so that no output names the
    workspace."""
    environment = os.environ if environment is None else environment
    profile = environment.get(PROFILE_VARIABLE)
    suffix = f"-{hashlib.sha256(profile.encode()).hexdigest()[:8]}" if profile else ""
    return Path.home() / ".config" / "avikala" / f"modal-ledger{suffix}.json"


def month_of(moment: datetime) -> str:
    """The billing month of ``moment``: a calendar month in UTC, as Modal's."""
    return moment.astimezone(UTC).strftime("%Y-%m")


def read_ledger(ledger: Path) -> LedgerData:
    try:
        return LedgerData.model_validate_json(ledger.read_bytes())
    except FileNotFoundError:
        raise RefusedError(f"the ledger {ledger} is missing; {_CREATE_HINT}") from None
    except (OSError, ValueError) as error:
        raise RefusedError(f"the ledger {ledger} cannot be read: {error}") from error


def _write(ledger: Path, data: LedgerData) -> None:
    """Replace the ledger in one step, so that a launcher killed while writing
    leaves the old one or the new one."""
    descriptor, name = tempfile.mkstemp(
        dir=ledger.parent, prefix=f"{ledger.name}.", suffix=".partial"
    )
    partial = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(data.model_dump_json(indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        partial.replace(ledger)
    finally:
        with suppress(FileNotFoundError):
            partial.unlink()


@contextmanager
def _locked(ledger: Path) -> Generator[None]:
    """Hold the lock that every writer of the ledger takes. The system releases
    it when the process ends, however it ends."""
    # Before the lock file is made, which would create the directory.
    if not ledger.is_file():
        raise RefusedError(f"the ledger {ledger} is missing; {_CREATE_HINT}")
    lock = FileLock(f"{ledger}.lock", timeout=LOCK_TIMEOUT_SECONDS)
    try:
        lock.acquire()
    except (OSError, Timeout) as error:
        raise RefusedError(f"the ledger {ledger} cannot be locked: {error}") from error
    try:
        yield
    finally:
        lock.release()


def create_ledger(ledger: Path) -> None:
    """An empty ledger at ``ledger``. An existing one is left as it is."""
    ledger.parent.mkdir(parents=True, exist_ok=True)
    empty = LedgerData(version=1, sessions=[], outside_spend={})
    try:
        # Fails if the file is there, so two cannot both create it.
        with ledger.open("x", encoding="utf-8") as stream:
            stream.write(empty.model_dump_json(indent=2) + "\n")
    except FileExistsError:
        raise RefusedError(f"there is already a ledger at {ledger}") from None


def record_outside_spend(ledger: Path, amount: Decimal, now: datetime) -> None:
    """``amount`` as what this month has cost outside the ledger's sessions,
    in place of what was recorded for the month before."""
    _checked(amount, "the outside spend")
    with _locked(ledger):
        data = read_ledger(ledger)
        outside = {**data.outside_spend, month_of(now): amount}
        _write(ledger, data.model_copy(update={"outside_spend": outside}))


def end_session(
    ledger: Path, session_id: str, ended: Callable[[Session], datetime]
) -> None:
    """Record that a session has ended, at the time ``ended`` gives for it."""
    with _locked(ledger):
        data = read_ledger(ledger)
        sessions = list(data.sessions)
        for index, session in enumerate(sessions):
            if session.id == session_id:
                if session.ended is not None:
                    raise AlreadyEndedError(f"session {session_id} has already ended")
                sessions[index] = session.model_copy(update={"ended": ended(session)})
                _write(ledger, data.model_copy(update={"sessions": sessions}))
                return
        raise RefusedError(f"there is no session {session_id} in the ledger")


class SpendReader(Protocol):
    """Where the month's spend comes from."""

    def month_spend(self, ledger: LedgerData, now: datetime) -> Decimal:
        """What the month of ``now`` has cost, as the guard counts it. Raises if
        it cannot be known."""
        ...


class CostSummary(Protocol):
    """What is used of Modal's billing summary."""

    @property
    def metered_cost(self) -> Decimal:
        """Before credits and discounts: what Modal's workspace budget limits."""
        ...

    @property
    def billed_cost(self) -> Decimal: ...


def modal_summary(cycle: datetime) -> CostSummary:
    """Modal's summary of the billing month that starts at ``cycle``. It reads
    the workspace of the active Modal profile and starts nothing."""
    return modal.Workspace.from_context().billing.summary(cycle=cycle)


def month_start(now: datetime) -> datetime:
    now = now.astimezone(UTC)
    return datetime(now.year, now.month, 1, tzinfo=UTC)


def check_clock(ledger: LedgerData, now: datetime) -> None:
    """Refuse a ``now`` that is behind the ledger. It could pick an earlier month,
    whose spend says nothing of this one."""
    times = [
        moment
        for session in ledger.sessions
        for moment in (session.started, session.ended)
        if moment is not None
    ]
    if times and (latest := max(times)) - now > CLOCK_TOLERANCE:
        raise RefusedError(
            f"the clock says {_utc(now)}, and the ledger holds a time of "
            f"{_utc(latest)}; set the clock right"
        )


def _utc(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%d %H:%MZ}"


def recent_sessions(ledger: LedgerData, now: datetime) -> list[Session]:
    """The sessions the billing data may not hold yet: those still open, and
    those that ended less than 24 hours ago."""
    return [
        session
        for session in ledger.sessions
        if session.ended is None or now - session.ended < BILLING_DELAY
    ]


@dataclass(frozen=True)
class BillingSpendReader:
    """Modal's metered cost of the month, plus the ceilings of the sessions it
    may not hold yet."""

    summary: Callable[[datetime], CostSummary] = modal_summary

    def month_spend(self, ledger: LedgerData, now: datetime) -> Decimal:
        metered = self.summary(month_start(now)).metered_cost
        _checked(metered, "the metered cost")
        return sum(
            (session.ceiling for session in recent_sessions(ledger, now)), metered
        )


def month_sessions(ledger: LedgerData, month: str) -> list[Session]:
    """The sessions that ran, or may have run, in ``month``. One that is open
    may have run until its limit."""

    def in_month(session: Session) -> bool:
        limit = timedelta(seconds=session.limit_seconds)
        end = session.ended or session.started + limit
        return month in (month_of(session.started), month_of(end))

    return [session for session in ledger.sessions if in_month(session)]


@dataclass(frozen=True)
class LedgerSpendReader:
    """The ceilings of all the month's sessions, plus the owner's figure for the
    spend outside them. For a plan that does not offer the billing read."""

    def month_spend(self, ledger: LedgerData, now: datetime) -> Decimal:
        month = month_of(now)
        outside = ledger.outside_spend.get(month)
        if outside is None:
            raise RefusedError(
                f"there is no outside-spend figure for {month}; record it with "
                "`just modal-spend --outside-spend <dollars>`"
            )
        return sum(
            (session.ceiling for session in month_sessions(ledger, month)), outside
        )


@dataclass(frozen=True)
class Budget:
    """The month's budget, and what is kept back from it (C53, D16)."""

    budget: Decimal
    reserve: Decimal = Decimal(5)

    def __post_init__(self) -> None:
        _checked(self.budget, "the budget")
        _checked(self.reserve, "the reserve")
        if self.budget == 0:
            raise RefusedError("the budget is 0")

    @property
    def spendable(self) -> Decimal:
        return self.budget - self.reserve


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Guard:
    """Decides whether a session may start, and keeps the ledger."""

    ledger: Path
    reader: SpendReader
    budget: Budget | None
    """``None`` where no budget is set: the guard then admits nothing."""

    clock: Callable[[], datetime] = _now

    rates: Callable[[], Mapping[str, Decimal]] | None = None
    """Reads Modal's rates, to compare the price table with before a session;
    ``None`` where the plan offers no billing read."""

    overridden: str | None = None
    """Why a session could run in another workspace than the ledger's, for which
    the guard admits nothing; ``None`` where it could not."""

    def check_rates(self, functions: Sequence[FunctionResources]) -> None:
        """Raise ``RefusedError`` where Modal's rates are above the table's for
        what ``functions`` use, or cannot be read."""
        if self.rates is None:
            return
        try:
            rates = self.rates()
        # The type alone: what a client answers can name the workspace.
        except Exception as error:
            raise RefusedError(
                f"refused: Modal's rates cannot be read ({type(error).__name__}), "
                "so the price table cannot be compared with them"
            ) from None
        compare_rates(functions, rates)

    def require_budget(self) -> Budget:
        """The budget. Raises ``RefusedError`` where none is set, or where the
        ledger may not be the workspace's."""
        if self.overridden is not None:
            raise RefusedError(f"refused: {self.overridden}")
        if self.budget is None:
            raise RefusedError(f"refused: {BUDGET_NOT_SET}")
        return self.budget

    def admit(self, app: str, ceiling: Decimal, limit: timedelta) -> str:
        """Record a session in the ledger and return its ID, if ``ceiling`` fits
        in what is left of the month's budget. Otherwise raise ``RefusedError``."""
        limits = self.require_budget()
        _checked(ceiling, "the ceiling")
        budget = money(limits.budget)
        reserve = money(limits.reserve)
        spent = ""
        try:
            # Reading and writing under one lock, so that two launchers cannot
            # both take the last of the budget.
            with _locked(self.ledger):
                data = read_ledger(self.ledger)
                now = self.clock()
                # Before the reader, which would be asked for the wrong month.
                check_clock(data, now)
                spend = self._month_spend(data, now)
                spent = money(spend)
                if spend + ceiling <= limits.spendable:
                    session = Session(
                        id=uuid.uuid4().hex[:8],
                        app=app,
                        started=now,
                        limit_seconds=math.ceil(limit.total_seconds()),
                        ceiling=ceiling,
                        ended=None,
                    )
                    sessions = [*data.sessions, session]
                    _write(self.ledger, data.model_copy(update={"sessions": sessions}))
                    return session.id
        except RefusedError as error:
            raise RefusedError(
                f"refused: the month's spend is missing ({error}). This session's "
                f"ceiling {money(ceiling)}, budget {budget}, reserve {reserve}."
            ) from error
        # Only the write is left to fail so: the reads refuse by themselves.
        except OSError as error:
            raise RefusedError(
                f"refused: the session could not be written to the ledger "
                f"{self.ledger} ({error}). The month's spend {spent}, this session's "
                f"ceiling {money(ceiling)}, budget {budget}, reserve {reserve}."
            ) from error
        raise RefusedError(
            f"refused: the month's spend {spent} plus this session's ceiling "
            f"{money(ceiling)} would pass the budget {budget} less the reserve "
            f"{reserve}."
        )

    def end(self, session_id: str) -> None:
        """Record that the session has ended now."""
        end_session(self.ledger, session_id, lambda session: self.clock())

    def _month_spend(self, data: LedgerData, now: datetime) -> Decimal:
        try:
            spend = self.reader.month_spend(data, now)
        except RefusedError:
            raise
        # Whatever a reader fails with refuses, and nothing else is read. Its
        # type alone: what a client answers can name the workspace.
        except Exception as error:
            raise RefusedError(type(error).__name__) from error
        return _checked(spend, "the month's spend")


def _overridden(environment: Mapping[str, str]) -> str | None:
    """A token in the environment beside a named profile: the run, the billing
    read and the Volume would be the token's workspace, and the ledger the
    profile's. The names are said, never a value."""
    tokens = [name for name in TOKEN_VARIABLES if environment.get(name)]
    if not (environment.get(PROFILE_VARIABLE) and tokens):
        return None
    them = "it" if len(tokens) == 1 else "them"
    return (
        f"{' and '.join(tokens)} {'is' if len(tokens) == 1 else 'are'} set, which "
        f"Modal's client takes over the profile that {PROFILE_VARIABLE} names, so "
        f"a session could run in one workspace and be recorded in another's "
        f"ledger. Unset {them}."
    )


def guard_from_environment(
    environment: Mapping[str, str],
    *,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    clock: Callable[[], datetime] = _now,
    rates: Callable[[], Mapping[str, Decimal]] = modal_rate_table,
) -> Guard:
    """The guard as configured: ``AVIKALA_MODAL_SPEND_READER`` names the reader,
    ``billing`` (the default) or ``ledger``, and ``AVIKALA_MODAL_BUDGET`` and
    ``AVIKALA_MODAL_RESERVE`` give the dollars. The budget has no default; the
    reserve is $5 unless set. With the billing reader, ``rates`` is what the price
    table is compared with before a session.

    A setting of the guard's that is set under the project's old name alone
    refuses, as the guard would otherwise take the default, which can allow more.
    """
    if line := old_settings_line(
        {
            name: value
            for name, value in environment.items()
            if name.startswith(f"{OLD_PREFIX}MODAL_")
            and not environment.get(f"{PREFIX}{name.removeprefix(OLD_PREFIX)}")
        }
    ):
        raise RefusedError(f"{line}. Set the new names, or unset the old ones.")
    name = environment.get(READER_VARIABLE) or DEFAULT_READER
    reader: SpendReader
    compared: Callable[[], Mapping[str, Decimal]] | None = None
    if name == "billing":
        reader = BillingSpendReader(summary)
        compared = rates
    elif name == "ledger":
        reader = LedgerSpendReader()
    else:
        raise RefusedError(f"{READER_VARIABLE} is {name!r}; it is billing or ledger")

    def dollars(variable: str) -> Decimal | None:
        value = environment.get(variable)
        if not value:
            return None
        try:
            amount = Decimal(value)
        except InvalidOperation:
            raise RefusedError(f"{variable} is {value!r}, not a number") from None
        return _checked(amount, variable)

    budget = dollars(BUDGET_VARIABLE)
    if budget == 0:
        raise RefusedError(f"{BUDGET_VARIABLE} is 0")
    reserve = dollars(RESERVE_VARIABLE)
    # An unset reserve is the default, never 0: that has to be said.
    limits = None
    if budget is not None:
        limits = Budget(budget) if reserve is None else Budget(budget, reserve=reserve)
    return Guard(
        ledger or default_ledger_path(environment),
        reader,
        limits,
        clock,
        rates=compared,
        overridden=_overridden(environment),
    )
