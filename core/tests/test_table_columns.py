"""Has a table's text lost a column of the table in the picture (#346)?"""

import random
import time

import numpy as np
import pytest
from PIL import Image, ImageOps

from avikala.pipeline.table_columns import (
    NotSeen,
    SeenColumns,
    columns_seen,
    may_have_lost_a_column,
)
from avikala.pipeline.table_grid import read_table
from avikala.result import TextFormat
from table_pictures import Drawn, picture, table


def marked(image: Image.Image, html: str) -> bool:
    read = read_table(html, TextFormat.HTML)
    assert read is not None
    seen = columns_seen(image)
    return isinstance(seen, SeenColumns) and may_have_lost_a_column(seen, read)


KINDS = {
    "ruled": (table(), True),
    "borderless": (table(), False),
    "ruled, merged heading": (table(merged=True), True),
    "borderless, merged heading": (table(merged=True), False),
    "wide, ruled": (table(columns=11, rows=12), True),
    "wide, borderless": (table(columns=11, rows=12), False),
}


@pytest.mark.parametrize("kind", KINDS)
def test_a_sound_table_is_not_marked(kind: str) -> None:
    drawn, ruled = KINDS[kind]

    assert not marked(picture(drawn, ruled=ruled), drawn.html())


RULED = [kind for kind, (_, ruled) in KINDS.items() if ruled]


@pytest.mark.parametrize("paper", [0, 40])
@pytest.mark.parametrize("kind", RULED)
def test_the_ruled_lines_count_the_columns_and_not_the_frame(
    kind: str, paper: int
) -> None:
    drawn, ruled = KINDS[kind]
    image = ImageOps.expand(picture(drawn, ruled=ruled), paper, "white")

    seen = columns_seen(image)

    assert isinstance(seen, SeenColumns)
    assert seen.ruled == drawn.columns


@pytest.mark.parametrize("paper", [0, 40])
def test_a_sign_apart_from_its_amount_does_not_mark_a_whole_ruled_table(
    paper: int,
) -> None:
    # Rows enough that the heading does not join the sign to its amount.
    whole = table(columns=4, rows=12)
    apart = Drawn(
        [
            [
                f"Rs      {text}" if number and column == 2 else text
                for column, text in enumerate(row)
            ]
            for number, row in enumerate(whole.rows)
        ]
    )
    image = ImageOps.expand(picture(apart, ruled=True), paper, "white")

    assert not marked(image, apart.html())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("where", ["first", "middle", "last"])
def test_a_table_read_without_one_column_is_marked(kind: str, where: str) -> None:
    drawn, ruled = KINDS[kind]
    column = {"first": 0, "middle": drawn.columns // 2, "last": drawn.columns - 1}

    html = drawn.html(without=column[where])

    assert marked(picture(drawn, ruled=ruled), html)


@pytest.mark.parametrize("ruled", [True, False])
def test_light_print_on_dark_paper_is_looked_at_too(ruled: bool) -> None:
    drawn = table()
    image = picture(drawn, ruled=ruled, dark=True)

    assert not marked(image, drawn.html())
    assert marked(image, drawn.html(without=4))


@pytest.mark.parametrize("ruled", [True, False])
def test_empty_cells_do_not_mark_a_sound_table(ruled: bool) -> None:
    whole = table(columns=6)
    holed = Drawn(
        [
            [
                "" if number and column in (2, 3) and number % 3 else text
                for column, text in enumerate(row)
            ]
            for number, row in enumerate(whole.rows)
        ]
    )

    assert not marked(picture(holed, ruled=ruled), holed.html())


@pytest.mark.parametrize(
    "turn", [Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270]
)
@pytest.mark.parametrize("ruled", [True, False])
def test_a_table_on_its_side_is_left_out(ruled: bool, turn: Image.Transpose) -> None:
    drawn = table(columns=5, rows=9)
    image = picture(drawn, ruled=ruled).transpose(turn)

    assert columns_seen(image) is NotSeen.SIDEWAYS


@pytest.mark.parametrize(
    "size", [(1, 1), (3, 40), (40, 3), (2000, 9), (60, 60), (800, 600)]
)
def test_a_picture_with_nothing_to_go_by_says_nothing(size: tuple[int, int]) -> None:
    assert columns_seen(Image.new("RGB", size, "white")) is NotSeen.LITTLE_WRITING


@pytest.mark.parametrize(("columns", "rows"), [(1, 8), (8, 2)])
def test_a_table_of_one_column_or_two_rows_is_not_judged(
    columns: int, rows: int
) -> None:
    drawn = table(columns=columns + 1, rows=rows)

    html = drawn.html(without=columns)

    assert not marked(picture(drawn, ruled=True), html)


def test_a_small_table_in_small_print_is_judged() -> None:
    drawn = table(columns=4, rows=3)
    image = picture(drawn, ruled=True, size=11)

    assert not marked(image, drawn.html())
    assert marked(image, drawn.html(without=3))


def test_a_grainy_picture_is_not_looked_at() -> None:
    grain = random.Random(346).randbytes(3000 * 4000)  # noqa: S311
    levels = np.frombuffer(grain, np.uint8).reshape(4000, 3000)
    image = Image.fromarray(np.where(levels < 80, 0, 255).astype(np.uint8))

    assert columns_seen(image) is NotSeen.GRAINY


def test_a_very_large_table_is_looked_at_in_a_few_seconds() -> None:
    drawn = table(columns=20, rows=110)
    image = picture(drawn, ruled=True, size=28, width=230)
    assert image.width * image.height > 25_000_000

    started = time.perf_counter()
    assert marked(image, drawn.html(without=19))

    assert time.perf_counter() - started < 10
