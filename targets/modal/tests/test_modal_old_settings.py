"""The budget guard does not run with a setting of its own under the project's
old name, as it would take the default in its place."""

from pathlib import Path

import pytest

from avikala_modal.budget import RefusedError, guard_from_environment


@pytest.mark.parametrize(
    "name",
    [
        "SLM_OCR_MODAL_RESERVE",
        "SLM_OCR_MODAL_BUDGET",
        "SLM_OCR_MODAL_SPEND_READER",
    ],
)
def test_an_old_setting_alone_refuses_and_is_named(tmp_path: Path, name: str) -> None:
    environment = {"AVIKALA_MODAL_BUDGET": "30", name: "10"}
    if name == "SLM_OCR_MODAL_BUDGET":
        del environment["AVIKALA_MODAL_BUDGET"]

    with pytest.raises(RefusedError) as refused:
        guard_from_environment(environment, ledger=tmp_path / "ledger.json")

    assert f"{name} (now AVIKALA_{name.removeprefix('SLM_OCR_')})" in str(refused.value)


def test_an_old_setting_beside_its_new_name_changes_nothing(tmp_path: Path) -> None:
    environment = {
        "AVIKALA_MODAL_RESERVE": "10",
        "SLM_OCR_MODAL_RESERVE": "1",
        "AVIKALA_MODAL_BUDGET": "30",
        "SLM_OCR_MODAL_SPEND_READER": "",
    }

    guard = guard_from_environment(environment, ledger=tmp_path / "ledger.json")

    assert guard.budget is not None
    assert guard.budget.reserve == 10
