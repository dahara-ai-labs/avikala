"""The worker's metrics as its tests read them: as a scraper does, from the
exposition, by names and values written out here."""

from collections.abc import Callable

from http_support import samples
from slm_ocr_worker.metrics import Metrics

ENDINGS = [
    "succeeded",
    "partial",
    "failed",
    "dead_lettered",
    "handed_back",
    "left_pending",
    "lost",
    "gone",
]
STAGES = ["open", "triage", "rasterise", "layout", "crop", "recognise", "assemble"]


def _values(metrics: Metrics) -> Callable[..., float]:
    """The value of the sample ``slm_ocr_worker_<name>`` with ``labels``, of the
    exposition as it is now."""
    found = samples(metrics.exposition().decode())

    def value(name: str, **labels: str) -> float:
        return found[(f"slm_ocr_worker_{name}", tuple(sorted(labels.items())))]

    return value


def read(metrics: Metrics, name: str, **labels: str) -> float:
    """The value of the sample ``slm_ocr_worker_<name>`` with ``labels``."""
    return _values(metrics)(name, **labels)


def ended(metrics: Metrics) -> dict[str, float]:
    """How many attempts ended each way, the ways none ended left out."""
    # One exposition for every way: a test asks this over and over on the event
    # loop that the worker runs on, and one for each way held it eight times as
    # long.
    value = _values(metrics)
    counts = {
        ending: value("attempts_ended_total", ending=ending) for ending in ENDINGS
    }
    return {ending: count for ending, count in counts.items() if count}
