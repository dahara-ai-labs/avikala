"""The blind page comparison: converters' outputs read against the page by a
reader who is not told which converter wrote which.

The method, its rules and its limits are in ``benchmarks/blind/README.md``.
"""

from pathlib import Path

# The rules, instructions, page lists and pins, beside the harness.
METHOD = Path(__file__).resolve().parents[3] / "blind"
