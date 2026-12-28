import tomllib
from pathlib import Path

import avikala

CORE_PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def declared_version() -> str:
    with CORE_PYPROJECT.open("rb") as handle:
        project = tomllib.load(handle)["project"]
    version = project["version"]
    assert isinstance(version, str)
    return version


def test_package_version_reports_the_version_declared_in_pyproject() -> None:
    assert avikala.package_version() == declared_version()
