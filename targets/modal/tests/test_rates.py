"""The comparison of Modal's rates with the price table, made before a session
(C53): a rate above the table's, or one that cannot be read, refuses."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from rates_support import RATES, rates
from slm_ocr_modal.budget import (
    PRICES,
    FunctionResources,
    RefusedError,
    compare_rates,
    guard_from_environment,
)

ENGINE = FunctionResources(
    name="serve", gpu="L4", cpu_limit=4, memory_limit_mib=24_576, max_containers=1
)


def test_the_table_is_not_below_the_rates_of_2026_12_27() -> None:
    compare_rates([ENGINE], RATES)


def test_a_rate_the_ceiling_does_not_use_is_not_looked_at() -> None:
    unknown = RATES | {"gpu_hour_cost_t4": Decimal(100), "new_key": Decimal(-1)}
    compare_rates([ENGINE], unknown)
    without_gpu = {name: rate for name, rate in RATES.items() if "gpu" not in name}

    compare_rates([replace(ENGINE, gpu=None)], without_gpu)


@pytest.mark.parametrize("name", sorted(RATES))
def test_a_rate_above_the_table_s_is_refused(name: str) -> None:
    dearer = RATES | {name: RATES[name] * Decimal("1.01")}

    with pytest.raises(RefusedError, match=f"rate {name} is .* above"):
        compare_rates([ENGINE], dearer)


@pytest.mark.parametrize("name", sorted(RATES))
@pytest.mark.parametrize("value", [None, "none", "NaN", "0", "-1"])
def test_a_rate_that_cannot_be_read_is_refused(name: str, value: str | None) -> None:
    broken: dict[str, object] = dict(RATES)
    if value is None:
        del broken[name]
    else:
        broken[name] = value

    with pytest.raises(RefusedError, match=name):
        compare_rates([ENGINE], broken)  # type: ignore[arg-type]


def test_the_billing_guard_compares_and_refuses_rates_it_cannot_read(
    tmp_path: Path,
) -> None:
    def lost() -> dict[str, Decimal]:
        raise ConnectionError("someone's workspace")

    guard = guard_from_environment({}, ledger=tmp_path / "ledger.json", rates=lost)

    with pytest.raises(RefusedError, match=r"cannot be read \(ConnectionError\)") as e:
        guard.check_rates([ENGINE])

    assert "workspace" not in str(e.value)
    guard = guard_from_environment({}, ledger=tmp_path / "ledger.json", rates=rates)
    guard.check_rates([ENGINE])


def test_the_ledger_reader_compares_nothing(tmp_path: Path) -> None:
    """It is for a plan that offers no billing read."""
    guard = guard_from_environment(
        {"SLM_OCR_MODAL_SPEND_READER": "ledger"}, ledger=tmp_path / "ledger.json"
    )

    guard.check_rates([ENGINE])


def test_the_engine_s_hour_at_the_table_s_prices() -> None:
    """$1.13 rounded up, so two sessions of an hour are $2.25, a cent above the
    plan's figure at the prices of 2026-12-23."""
    hour = Decimal(timedelta(hours=1).total_seconds())
    second = PRICES.gpu["L4"] + 4 * PRICES.cpu_core + 24 * PRICES.memory_gib

    assert second * hour == Decimal("1.1228832")
