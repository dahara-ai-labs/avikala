"""The pipeline: the portable core that turns a document into elements."""

from importlib.metadata import version

__all__ = ["package_version"]

_DISTRIBUTION = "avikala"


def package_version() -> str:
    """Return the installed version of the ``avikala`` distribution."""
    return version(_DISTRIBUTION)
