"""A launcher in a process of its own, for the tests that kill one, interrupt one
or run two side by side. Not a test module.

    launcher_process.py LEDGER MARKERS NAME LIMIT_SECONDS BUDGET [hold]

With the name ``stuck``, the app is instead an engine's, a real ``modal.App``
that cannot be left or stopped, and nothing contacts Modal.

The app is a stand-in that leaves a file in MARKERS when it starts and when it
stops. With ``hold``, the billing read, which the guard makes under its lock,
waits until MARKERS holds ``go``.
"""

import signal
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple, cast

import modal

from slm_ocr_modal.budget import (
    BillingSpendReader,
    Budget,
    FunctionResources,
    Guard,
    RefusedError,
)
from slm_ocr_modal.session import Admitted, AppRow, ModalApp, launch


class Summary(NamedTuple):
    metered_cost: Decimal
    billed_cost: Decimal


def stuck_engine() -> ModalApp:
    """An engine's app whose run cannot be left, and that nothing can stop."""
    app = modal.App("slm-ocr-test")
    function = cast("object", app.function(serialized=True, name="serve")(serve))

    def app_id(app: modal.App) -> str:
        return "ap-StandInAppStandInApp01"

    @contextmanager
    def run() -> Generator[modal.App]:
        yield app
        raise ConnectionError("lost")

    def stop(app_id: str) -> None:
        raise ConnectionError("lost")

    def listing() -> list[AppRow]:
        return [AppRow("ap-StandInAppStandInApp01", "slm-ocr-test", "ephemeral", "1")]

    # The client's ID is a property that only a run sets.
    setattr(modal.App, "app_id", property(app_id))  # noqa: B010
    setattr(app, "run", run)  # noqa: B010 - set by name, as it is a method
    setattr(function, "get_web_url", lambda: None)  # noqa: B010
    return ModalApp(
        app,
        [
            FunctionResources(
                name="serve",
                gpu="L4",
                cpu_limit=4,
                memory_limit_mib=24_576,
                max_containers=1,
            )
        ],
        listing=listing,
        stop=stop,
        sleep=lambda seconds: None,
    )


def serve() -> None:
    """A function for the stuck app. It is never run."""


def main(
    ledger: str, markers: str, name: str, limit: str, budget: str, *mode: str
) -> int:
    # A shell that runs the tests in the background, or nohup, may have them
    # ignored.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    for each in signal.Signals:
        if each.name in ("SIGTERM", "SIGHUP"):
            signal.signal(each, signal.SIG_DFL)
    directory = Path(markers)

    def mark(event: str) -> None:
        (directory / f"{event}-{name}").touch()

    def summary(cycle: datetime) -> Summary:
        mark("reading")
        while mode and not (directory / "go").exists():
            time.sleep(0.01)
        return Summary(Decimal(0), Decimal(0))

    class StandInApp:
        name = "engine"
        functions = (
            FunctionResources(
                name="serve",
                gpu="L4",
                cpu_limit=4,
                memory_limit_mib=24_576,
                max_containers=1,
            ),
        )

        @contextmanager
        def run(self, session: Admitted) -> Generator[list[str]]:
            mark("started")
            try:
                yield ["https://stand-in.modal.run"]
            finally:
                mark("stopped")

    guard = Guard(
        Path(ledger),
        BillingSpendReader(summary),
        budget=Budget(budget=Decimal(budget), reserve=Decimal(0)),
    )
    mark("asking")
    app = stuck_engine() if name == "stuck" else StandInApp()
    try:
        launch(app, guard, timedelta(seconds=float(limit)))
    except RefusedError as refused:
        print(refused)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
