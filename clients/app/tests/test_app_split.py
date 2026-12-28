"""A text cut into its parts: nothing of it is lost, and the cuts take time that
grows with its length, whatever it holds."""

import random
import time

import pytest

from avikala_app.split import split

# Pieces that a cut depends on, to be put together in any order.
_PIECES = (
    "<table>",
    "</table>",
    "<tr><td>a</td></tr>",
    "```",
    "~~~~",
    "```py",
    "$$",
    "\\[",
    "\\]",
    "# ",
    "## Head",
    "| a | b |",
    "|---|---|",
    "words",
    " ",
    "\n",
    "\n",
    "\n",
    "\\",
    "$",
    "\r\n",
)


def _letters(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("seed", range(300))
def test_every_part_of_a_text_is_in_one_part_in_order(seed: int) -> None:
    made = random.Random(seed)  # noqa: S311
    text = "".join(made.choice(_PIECES) for _ in range(made.randrange(1, 60)))

    assert _letters("".join(part.source for part in split(text))) == _letters(text)


@pytest.mark.parametrize(
    "text",
    [
        "```a\n" * 100_000,
        "```x\n~~~\n" * 50_000,
        "`````\n" + "```\n" * 100_000,
        "$$a\n" * 100_000,
        "\\[\n" * 100_000,
        "<table>\n" * 100_000,
        "</table>\n" * 100_000,
        "<table " * 100_000,
        "|\n" * 100_000,
        "| " * 200_000 + "\n" + "|-" * 200_000,
        "# " * 200_000,
        " " * 1_000_000,
        "<table><tr><td>x</td></tr></table>" * 20_000,
        "<table></table>" * 200_000,
        "<table></table> " * 100_000 + "and words",
    ],
    ids=lambda text: f"{text[:8]!r}",
)
def test_a_text_made_to_be_slow_is_cut_in_time(text: str) -> None:
    start = time.perf_counter()

    split(text)

    assert time.perf_counter() - start < 3
