"""``just modal-weights``: one **session** that downloads the recognisers'
weights onto their Volume, checks them, and stops (C57).

It goes through the launcher and the budget guard of every session, with a limit
of 15 minutes, and stops the app as soon as the function has answered. A second
run keeps every file it finds right and downloads nothing.

It exits with 0 once the download has answered and its app is confirmed stopped;
1 if it was refused, failed, ran out of time or cannot tell; 2 for a wrong
command line or setting. Of a call to Modal that fails it prints the type alone,
as what Modal answers can name the workspace.
"""

import argparse
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Protocol, TextIO, cast

from slm_ocr_modal import weights
from slm_ocr_modal.apps import weights as apps
from slm_ocr_modal.budget import (
    PROFILE_VARIABLE,
    CostSummary,
    RefusedError,
    guard_from_environment,
    modal_rate_table,
    modal_summary,
    weights_resources,
)
from slm_ocr_modal.session import (
    LIST_APPS,
    LaunchableApp,
    ModalApp,
    NotStoppedError,
    launch,
    printer,
)

LIMIT = timedelta(minutes=15)


class Call(Protocol):
    """What is used of a spawned call, a ``modal.FunctionCall``."""

    def get(self, timeout: float | None = None) -> list[str]:
        """The result. Raises ``TimeoutError`` if there is none yet."""
        ...


Build = Callable[[], tuple[LaunchableApp, Callable[[], Call]]]


def weights_download() -> tuple[ModalApp, Callable[[], Call]]:
    """The app, checked to hold what the guard prices, and what starts its
    function."""
    app, function = apps.weights_app()
    return ModalApp(app, [weights_resources()]), cast(
        "Callable[[], Call]", function.spawn
    )


class _Download:
    """The function's one call, started on the first wait."""

    def __init__(self, spawn: Callable[[], Call], say: Callable[[str], None]) -> None:
        self._spawn = spawn
        self._say = say
        self._call: Call | None = None

    def wait(self, seconds: float) -> bool:
        """Whether the download answered within ``seconds``; its report is said."""
        if self._call is None:
            self._call = self._spawn()
            self._say("the download has started")
        try:
            report = self._call.get(timeout=seconds)
        # Of the built-in type, which Modal's client raises while the call runs.
        except TimeoutError:
            return False
        for line in report:
            self._say(line)
        return True


def main(
    arguments: Sequence[str],
    environment: Mapping[str, str],
    out: TextIO,
    *,
    build: Build = weights_download,
    ledger: Path | None = None,
    summary: Callable[[datetime], CostSummary] = modal_summary,
    rates: Callable[[], Mapping[str, Decimal]] = modal_rate_table,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> int:
    argparse.ArgumentParser(
        prog="just modal-weights",
        description="Download the recognisers' weights onto their Volume and "
        "check them, in one session on Modal. It spends.",
    ).parse_args(arguments)
    say = printer(out)
    try:
        guard = (
            guard_from_environment(
                environment, ledger=ledger, summary=summary, rates=rates
            )
            if clock is None
            else guard_from_environment(
                environment, ledger=ledger, summary=summary, clock=clock, rates=rates
            )
        )
    except RefusedError as error:
        say(f"wrong setting: {error}")
        return 2
    # Not its name, which can be a workspace's.
    profile = (
        f"the one {PROFILE_VARIABLE} names"
        if environment.get(PROFILE_VARIABLE)
        else "the active profile of the Modal configuration"
    )
    say(f"Modal profile: {profile}")
    try:
        # Before anything is built or asked of Modal.
        guard.require_budget()
        if not guard.ledger.is_file():
            raise RefusedError(
                f"refused: the ledger {guard.ledger} is missing; create it with "
                "`just modal-spend --create-ledger`"
            )
        app, spawn = build()
        ending = launch(
            app,
            guard,
            LIMIT,
            sleep=sleep,
            monotonic=monotonic,
            out=out,
            until=_Download(spawn, say).wait,
        )
    except (RefusedError, weights.WeightsError) as error:
        say(str(error))
        return 1
    # The launcher has said it.
    except NotStoppedError:
        return 1
    except KeyboardInterrupt:
        say(f"interrupted: check `{LIST_APPS}`")
        return 1
    # Not a traceback: what Modal raises can name the workspace.
    except Exception as error:
        say(f"the session failed: {type(error).__name__}")
        return 1
    if ending != "done":
        say(
            "the download did not finish. The files it had checked are kept on the "
            "Volume, so the next run downloads only the rest."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, sys.stdout))
