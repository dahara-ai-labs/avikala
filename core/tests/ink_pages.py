"""Made pages for the tests of ``ink``: A4 at 200 DPI, each kind drawn from a
seed, with the box a region around what is drawn would have.

``BLANK`` holds pages with nothing to read: whatever a scanner, a sheet of paper
or a form leaves on them. ``PRINT`` holds pages with something printed.

Run as a program, it says how each kind is judged over a range of seeds::

    python ink_pages.py 0 40
"""

import math
import random
import sys
from collections.abc import Callable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from avikala.pipeline.ink import PageInk

SIZE = WIDTH, HEIGHT = 1654, 2339
DPI = 200

type Box = tuple[float, float, float, float]
type Page = tuple[Image.Image, Box]
type Kind = Callable[[random.Random], Page]

BLACK, WHITE = (0, 0, 0), (255, 255, 255)


def mm(length: float) -> int:
    return max(1, round(length * DPI / 25.4))


def grey(level: int) -> tuple[int, int, int]:
    return level, level, level


def sheet(paper: tuple[int, int, int] = WHITE) -> Image.Image:
    return Image.new("RGB", SIZE, paper)


def place(rng: random.Random, width: int = 600, height: int = 200) -> tuple[int, int]:
    """Where something of this size can start, well inside the page."""
    return (
        rng.randint(150, WIDTH - 150 - width),
        rng.randint(150, HEIGHT - 150 - height),
    )


def around(*boxes: Box, margin: int = 16) -> Box:
    return (
        max(min(box[0] for box in boxes) - margin, 0),
        max(min(box[1] for box in boxes) - margin, 0),
        min(max(box[2] for box in boxes) + margin, WIDTH),
        min(max(box[3] for box in boxes) + margin, HEIGHT),
    )


def font(points: float) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(max(points * DPI / 72, 1))


def write(
    image: Image.Image,
    at: tuple[int, int],
    string: str,
    points: float,
    fill: tuple[int, int, int] = BLACK,
    stroke: int = 0,
) -> Box:
    """``string`` on ``image``, and the box around it."""
    draw = ImageDraw.Draw(image)
    face = font(points)
    draw.text(at, string, font=face, fill=fill, stroke_width=stroke, stroke_fill=fill)
    return draw.textbbox(at, string, font=face, stroke_width=stroke)


WORDS = [
    "Total",
    "due",
    "Friday",
    "Approved",
    "Payment",
    "received",
    "Invoice",
    "number",
    "Signed",
    "Draft",
    "Page",
    "Summary",
    "Annex",
    "Report",
    "balance",
    "amount",
    "date",
    "of",
    "the",
    "and",
    "for",
    "with",
]


def phrase(rng: random.Random, least: int = 1, most: int = 6) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(least, most)))


# Pages with nothing to read.


def blank(rng: random.Random) -> Page:
    return sheet(), (100, 100, 900, 600)


def coloured_paper(rng: random.Random) -> Page:
    paper = (rng.randint(220, 250), rng.randint(205, 240), rng.randint(180, 235))
    return sheet(paper), (100, 100, 900, 600)


def paper_grain(rng: random.Random) -> Page:
    low, spread = rng.randint(215, 228), rng.randint(15, 27)
    noise = Image.frombytes("L", SIZE, rng.randbytes(WIDTH * HEIGHT))
    paper = noise.point([low + value % spread for value in range(256)])
    return paper.convert("RGB"), (100, 100, 1500, 2200)


def shadow(rng: random.Random) -> Page:
    ramp = Image.linear_gradient("L").rotate(rng.choice((0, 90, 180, 270)))
    depth = rng.randint(3, 5)
    levels = [255 - value // depth for value in range(256)]
    return ramp.resize(SIZE).point(levels).convert("RGB"), (100, 100, 1500, 2200)


def watermark(rng: random.Random) -> Page:
    image = sheet()
    word = rng.choice(("CONFIDENTIAL", "DRAFT", "COPY", "SPECIMEN"))
    level = rng.randint(218, 235)
    at = (rng.randint(150, 300), rng.randint(500, 1500))
    box = write(image, at, word, rng.randint(48, 64), grey(level))
    return image, around(box)


def _specks(rng: random.Random, side: int, count: int) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    boxes: list[Box] = []
    for _ in range(count):
        x, y = place(rng, 20, 20)
        draw.rectangle((x, y, x + side - 1, y + side - 1), fill=BLACK)
        boxes.append((x, y, x + side, y + side))
    return image, around(*boxes, margin=40)


def speck_small(rng: random.Random) -> Page:
    return _specks(rng, mm(0.5), 1)


def speck_1mm(rng: random.Random) -> Page:
    return _specks(rng, mm(rng.uniform(0.8, 1.2)), 1)


def speck_large(rng: random.Random) -> Page:
    return _specks(rng, mm(rng.uniform(1.3, 2.0)), 1)


def specks_many(rng: random.Random) -> Page:
    return _specks(rng, mm(rng.uniform(0.25, 0.45)), 300)


def specks_a_few(rng: random.Random) -> Page:
    return _specks(rng, mm(rng.uniform(0.7, 1.3)), rng.randint(3, 12))


def round_spot(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 60, 60)
    side = mm(rng.uniform(1.5, 5))
    ImageDraw.Draw(image).ellipse((x, y, x + side, y + side), fill=BLACK)
    return image, around((x, y, x + side, y + side), margin=40)


def _blob(
    draw: ImageDraw.ImageDraw, rng: random.Random, x: int, y: int, radius: int
) -> Box:
    corners = rng.randint(6, 11)
    points: list[tuple[float, float]] = []
    for n in range(corners):
        angle = 2 * math.pi * n / corners
        reach = radius * rng.uniform(0.4, 1.3)
        points.append((x + reach * math.cos(angle), y + reach * math.sin(angle)))
    draw.polygon(points, fill=grey(rng.randint(0, 90)))
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def irregular_blot(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 60, 60)
    box = _blob(ImageDraw.Draw(image), rng, x, y, mm(rng.uniform(0.8, 2.5)))
    return image, around(box, margin=40)


def salt_and_pepper(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    for _ in range(3000):
        draw.point((rng.randrange(WIDTH), rng.randrange(HEIGHT)), fill=BLACK)
    return image, (100, 100, 1500, 2200)


def hair(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 400, 300)
    points = [(x, y)]
    for _ in range(12):
        x, y = x + rng.randint(10, 35), y + rng.randint(-25, 35)
        points.append((x, y))
    ImageDraw.Draw(image).line(points, fill=grey(rng.randint(0, 90)), width=2)
    xs, ys = zip(*points, strict=True)
    return image, around((min(xs), min(ys), max(xs), max(ys)))


def scratch(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 700, 500)
    end = (x + rng.randint(200, 700), y + rng.randint(0, 500))
    ImageDraw.Draw(image).line(((x, y), end), fill=BLACK, width=rng.randint(1, 3))
    return image, around((x, y, *end))


def staple(rng: random.Random) -> Page:
    image = sheet()
    x, y = rng.randint(90, 250), rng.randint(90, 250)
    length, leg = mm(rng.uniform(10, 13)), mm(rng.uniform(0.5, 2))
    slope = rng.randint(-length, length)
    draw = ImageDraw.Draw(image)
    width = rng.randint(3, 6)
    end = (x + length, y + slope)
    draw.line(((x, y), end), fill=grey(rng.randint(20, 120)), width=width)
    draw.line(((x, y), (x, y + leg)), fill=BLACK, width=width)
    draw.line((end, (end[0], end[1] + leg)), fill=BLACK, width=width)
    return image, around((x, min(y, end[1]), end[0], max(y, end[1]) + leg))


def staple_holes(rng: random.Random) -> Page:
    """The two short marks a pulled staple leaves."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    x, y = rng.randint(100, 250), rng.randint(100, 250)
    gap = mm(rng.uniform(10, 13))
    boxes: list[Box] = []
    for left in (x, x + gap):
        box = (left, y, left + mm(rng.uniform(0.6, 1.5)), y + mm(rng.uniform(0.6, 1.5)))
        draw.rectangle(box, fill=grey(rng.randint(0, 80)))
        boxes.append(box)
    return image, around(*boxes)


def binder_holes(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    side, x = mm(rng.uniform(3, 7)), rng.randint(70, 130)
    wide = round(side * rng.uniform(1, 1.6))
    count, pitch = rng.randint(2, 8), rng.randint(150, 260)
    boxes: list[Box] = []
    for n in range(count):
        y = 250 + pitch * n
        draw.rectangle((x, y, x + wide, y + side), fill=grey(rng.randint(0, 80)))
        boxes.append((x, y, x + wide, y + side))
    return image, around(*boxes)


def _holes(rng: random.Random, *, ringed: bool) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    side, x = mm(rng.uniform(5, 8)), rng.randint(70, 120)
    boxes: list[Box] = []
    for n in range(rng.choice((2, 3, 4))):
        y = 400 + 450 * n + rng.randint(-20, 20)
        draw.ellipse((x, y, x + side, y + side), fill=grey(rng.randint(0, 90)))
        box = (x, y, x + side, y + side)
        if ringed:
            out = rng.randint(5, 14)
            box = (x - out, y - out, x + side + out, y + side + out)
            draw.ellipse(
                box, outline=grey(rng.randint(40, 140)), width=rng.randint(2, 4)
            )
        boxes.append(box)
    return image, around(*boxes)


def punched_holes(rng: random.Random) -> Page:
    return _holes(rng, ringed=False)


def punched_holes_ringed(rng: random.Random) -> Page:
    return _holes(rng, ringed=True)


def ragged_edge(rng: random.Random) -> Page:
    """The torn or shadowed edge of a sheet, within 8 mm of the glass's."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    side = rng.choice(("left", "right", "top", "bottom"))
    across = side in ("top", "bottom")
    length = WIDTH if across else HEIGHT
    position = 0
    depths = mm(rng.uniform(1, 8))
    while position < length:
        step = rng.randint(4, 30)
        depth = rng.randint(1, depths)
        if rng.random() < 0.7:
            points = [
                (position, 0),
                (position + step, 0),
                (position + rng.randint(0, step), depth),
            ]
            if not across:
                points = [(y, x) for x, y in points]
            if side == "right":
                points = [(WIDTH - x, y) for x, y in points]
            if side == "bottom":
                points = [(x, HEIGHT - y) for x, y in points]
            draw.polygon(points, fill=grey(rng.randint(0, 100)))
        position += step
    boxes = {
        "left": (0, 0, 200, HEIGHT),
        "right": (WIDTH - 200, 0, WIDTH, HEIGHT),
        "top": (0, 0, WIDTH, 200),
        "bottom": (0, HEIGHT - 200, WIDTH, HEIGHT),
    }
    return image, boxes[side]


def scan_band(rng: random.Random) -> Page:
    image = sheet()
    wide = rng.randint(20, 160)
    ImageDraw.Draw(image).rectangle((0, 0, wide, HEIGHT), fill=BLACK)
    return image, (0, 0, wide + 100, HEIGHT)


def scan_wedge(rng: random.Random) -> Page:
    image = sheet()
    deep = rng.randint(20, 120)
    points = [(0, HEIGHT), (WIDTH, HEIGHT), (WIDTH, HEIGHT - deep)]
    ImageDraw.Draw(image).polygon(points, fill=BLACK)
    return image, (0, HEIGHT - 300, WIDTH, HEIGHT)


def broken_scan_edge(rng: random.Random) -> Page:
    """Pieces of a scanner's dark edge, a little way in from the sheet's."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    x, position = rng.randint(0, 25), rng.randint(0, 60)
    wide = rng.randint(6, 22)
    while position < HEIGHT:
        long = rng.randint(10, 160)
        draw.rectangle(
            (
                x + rng.randint(-3, 3),
                position,
                x + wide + rng.randint(-3, 8),
                position + long,
            ),
            fill=grey(rng.randint(0, 80)),
        )
        position += long + rng.randint(5, 80)
    return image, (0, 0, x + wide + 100, HEIGHT)


def _broken_line(rng: random.Random, *, upright: bool) -> Page:
    """A fold that shows as a line in pieces of differing length and width."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    at = rng.randint(600, 1100)
    position, end = rng.randint(0, 100), (HEIGHT if upright else WIDTH)
    while position < end:
        long, thick = rng.randint(6, 90), rng.randint(2, 9)
        jitter = rng.randint(-4, 4)
        box = (at + jitter, position, at + jitter + thick, position + long)
        if not upright:
            box = (box[1], box[0], box[3], box[2])
        draw.rectangle(box, fill=grey(rng.randint(30, 150)))
        position += long + rng.randint(4, 40)
    if upright:
        return image, (at - 60, 0, at + 60, HEIGHT)
    return image, (0, at - 60, WIDTH, at + 60)


def fold_across(rng: random.Random) -> Page:
    return _broken_line(rng, upright=False)


def fold_down(rng: random.Random) -> Page:
    return _broken_line(rng, upright=True)


def dashed_line(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    y = rng.randint(300, 2000)
    dash, gap = mm(rng.uniform(1, 5)), mm(rng.uniform(0.7, 3))
    thick = rng.randint(2, 7)
    for x in range(150, 1500, dash + gap):
        draw.rectangle((x, y, x + dash, y + thick), fill=BLACK)
    return image, (130, y - 30, 1530, y + 40)


def perforated_line(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    y = rng.randint(300, 2000)
    side = mm(rng.uniform(0.5, 1.6))
    pitch = side + mm(rng.uniform(0.8, 3))
    shape = draw.ellipse if rng.random() < 0.5 else draw.rectangle
    for x in range(150, 1500, pitch):
        shape((x, y, x + side, y + side), fill=BLACK)
    return image, (130, y - 30, 1530, y + 40)


def crop_marks(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    inset, arm = rng.randint(90, 200), mm(rng.uniform(3, 8))
    width = rng.randint(1, 3)
    for x, dx in ((inset, 1), (WIDTH - inset, -1)):
        for y, dy in ((inset, 1), (HEIGHT - inset, -1)):
            draw.line(((x, y), (x + dx * arm, y)), fill=BLACK, width=width)
            draw.line(((x, y), (x, y + dy * arm)), fill=BLACK, width=width)
    return image, (inset - 20, inset - 20, inset + 140, inset + 140)


def registration_marks(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    radius, inset = mm(rng.uniform(1.5, 3)), rng.randint(100, 200)
    for x in (inset, WIDTH - inset):
        for y in (inset, HEIGHT - inset):
            draw.ellipse(
                (x - radius, y - radius, x + radius, y + radius), outline=BLACK, width=2
            )
            draw.line((x - 2 * radius, y, x + 2 * radius, y), fill=BLACK, width=2)
            draw.line((x, y - 2 * radius, x, y + 2 * radius), fill=BLACK, width=2)
    reach = 2 * radius
    return image, around((inset - reach, inset - reach, inset + reach, inset + reach))


def corner_ornaments(rng: random.Random) -> Page:
    """A curl and a dot or two in each corner."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    size, inset = mm(rng.uniform(5, 12)), rng.randint(110, 220)
    width = rng.randint(2, 5)
    for x, dx in ((inset, 1), (WIDTH - inset, -1)):
        for y, dy in ((inset, 1), (HEIGHT - inset, -1)):
            box = (min(x, x + dx * size), min(y, y + dy * size))
            start = {(1, 1): 180, (-1, 1): 270, (-1, -1): 0, (1, -1): 90}[dx, dy]
            draw.arc(
                (*box, box[0] + size, box[1] + size),
                start,
                start + 90,
                fill=BLACK,
                width=width,
            )
            dot = max(3, size // 6)
            cx, cy = x + dx * size // 2, y + dy * size // 2
            draw.ellipse((cx, cy, cx + dot, cy + dot), fill=BLACK)
    return image, (inset - 20, inset - 20, inset + size + 40, inset + size + 40)


def _checkbox(draw: ImageDraw.ImageDraw, x: int, y: int, side: int, width: int) -> Box:
    draw.rectangle((x, y, x + side, y + side), outline=BLACK, width=width)
    return x, y, x + side, y + side


def one_checkbox(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 80, 80)
    side, width = mm(rng.uniform(3, 6)), rng.randint(2, 4)
    box = _checkbox(ImageDraw.Draw(image), x, y, side, width)
    return image, around(box)


def checkbox_form(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    side, width = mm(rng.uniform(3, 6)), rng.randint(2, 4)
    x, y = place(rng, 500, 600)
    across, down = rng.randint(1, 4), rng.randint(2, 8)
    boxes = [
        _checkbox(draw, x + 120 * i, y + 70 * j, side, width)
        for i in range(across)
        for j in range(down)
    ]
    return image, around(*boxes)


def comb_field(rng: random.Random) -> Page:
    """A row of boxes, one for each letter to be filled in."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    side, x, y = mm(rng.uniform(4, 7)), rng.randint(150, 300), rng.randint(300, 2000)
    width = rng.randint(2, 3)
    boxes = [
        _checkbox(draw, x + (side + 8) * n, y, side, width)
        for n in range(rng.randint(3, 20))
    ]
    return image, around(*boxes)


def fill_in_lines(rng: random.Random) -> Page:
    """Dotted lines to write on."""
    image = sheet()
    draw = ImageDraw.Draw(image)
    dot, pitch = rng.randint(2, 6), rng.randint(9, 18)
    top = rng.randint(300, 1500)
    boxes: list[Box] = []
    for n in range(rng.randint(1, 6)):
        y = top + 90 * n
        for x in range(200, 1400, max(pitch, dot + 4)):
            draw.ellipse((x, y, x + dot, y + dot), fill=BLACK)
        boxes.append((200, y, 1400, y + dot))
    return image, around(*boxes)


def ruled(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    width = rng.randint(1, 6)
    for y in range(rng.randint(150, 300), 2200, rng.randint(50, 140)):
        draw.line((100, y, 1550, y), fill=grey(rng.randint(0, 130)), width=width)
    draw.line((150, 100, 150, 2250), fill=(200, 30, 30), width=width)
    return image, (80, 80, 1570, 2260)


def crooked_rules(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    lean, width = rng.randint(-45, 45), rng.randint(1, 5)
    for y in range(300, 2000, rng.randint(120, 260)):
        draw.line((100, y, 1550, y + lean), fill=BLACK, width=width)
    return image, (80, 200, 1570, 2100)


def empty_table(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    width = rng.randint(1, 5)
    top, row, rows = rng.randint(200, 900), rng.randint(60, 140), rng.randint(2, 9)
    column, columns = rng.randint(130, 320), rng.randint(2, 5)
    right, bottom = 150 + column * columns, top + row * rows
    for n in range(rows + 1):
        draw.line((150, top + row * n, right, top + row * n), fill=BLACK, width=width)
    for n in range(columns + 1):
        draw.line(
            (150 + column * n, top, 150 + column * n, bottom), fill=BLACK, width=width
        )
    return image, around((150, top, right, bottom))


def border_frame(rng: random.Random) -> Page:
    image = sheet()
    inset, width = rng.randint(60, 180), rng.randint(2, 12)
    box = (inset, inset, WIDTH - inset, HEIGHT - inset)
    ImageDraw.Draw(image).rectangle(box, outline=BLACK, width=width)
    if rng.random() < 0.5:
        inner = (inset + 25, inset + 25, WIDTH - inset - 25, HEIGHT - inset - 25)
        ImageDraw.Draw(image).rectangle(inner, outline=BLACK, width=2)
    return image, around(box)


def thick_separator(rng: random.Random) -> Page:
    image = sheet()
    y, deep = rng.randint(300, 2000), rng.randint(6, 40)
    box = (200, y, rng.randint(900, 1450), y + deep)
    ImageDraw.Draw(image).rectangle(box, fill=BLACK)
    return image, around(box)


def empty_signature_line(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    x, y = place(rng, 500, 80)
    long = rng.randint(300, 500)
    draw.line((x, y, x + long, y), fill=BLACK, width=rng.randint(1, 4))
    for dx in (0, long):
        draw.line((x + dx, y - rng.randint(0, 20), x + dx, y), fill=BLACK, width=2)
    return image, around((x, y - 30, x + long, y + 4))


def _show_through(rng: random.Random, level: int) -> Page:
    """The print of the sheet's other side, mirrored and faint."""
    back = sheet()
    x, y = place(rng, 900, 400)
    boxes = [
        write(back, (x, y + 50 * n), phrase(rng, 2, 6), rng.randint(9, 16), grey(level))
        for n in range(rng.randint(1, 6))
    ]
    image = back.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    left, top, right, bottom = around(*boxes)
    return image, (WIDTH - right, top, WIDTH - left, bottom)


def show_through_160(rng: random.Random) -> Page:
    return _show_through(rng, rng.randint(160, 170))


def show_through_175(rng: random.Random) -> Page:
    return _show_through(rng, rng.randint(171, 180))


def show_through_190(rng: random.Random) -> Page:
    return _show_through(rng, rng.randint(181, 195))


def coffee_ring(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 400, 400)
    side = rng.randint(200, 400)
    level = (rng.randint(170, 215), rng.randint(140, 190), rng.randint(100, 160))
    start = rng.randint(0, 360)
    ImageDraw.Draw(image).arc(
        (x, y, x + side, y + side),
        start,
        start + rng.randint(180, 359),
        fill=level,
        width=rng.randint(3, 10),
    )
    return image, around((x, y, x + side, y + side))


def tape(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 300, 100)
    box = (x, y, x + rng.randint(150, 300), y + rng.randint(40, 90))
    ImageDraw.Draw(image).rectangle(box, fill=grey(rng.randint(190, 235)))
    return image, around(box)


def fold_shadow(rng: random.Random) -> Page:
    image = sheet()
    y = rng.randint(600, 1600)
    ImageDraw.Draw(image).rectangle(
        (0, y, WIDTH, y + rng.randint(4, 30)), fill=grey(rng.randint(170, 220))
    )
    return image.filter(ImageFilter.GaussianBlur(4)), (0, y - 40, WIDTH, y + 70)


def smudge(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 200, 200)
    box = (x, y, x + rng.randint(40, 200), y + rng.randint(30, 120))
    ImageDraw.Draw(image).ellipse(box, fill=grey(rng.randint(120, 210)))
    return image.filter(ImageFilter.GaussianBlur(rng.randint(6, 14))), around(
        box, margin=60
    )


def paper_clip(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    x, y = rng.randint(200, 1300), rng.randint(60, 120)
    wide, tall = mm(rng.uniform(5, 9)), mm(rng.uniform(20, 32))
    width, level = rng.randint(3, 6), grey(rng.randint(60, 150))
    draw.rounded_rectangle(
        (x, y, x + wide, y + tall), wide // 2, outline=level, width=width
    )
    inner = wide // 4
    draw.rounded_rectangle(
        (x + inner, y + 2 * inner, x + wide - inner, y + tall - inner),
        inner,
        outline=level,
        width=width,
    )
    return image, around((x, y, x + wide, y + tall))


BLANK: dict[str, Kind] = {
    kind.__name__: kind
    for kind in (
        blank,
        coloured_paper,
        paper_grain,
        shadow,
        watermark,
        speck_small,
        speck_1mm,
        speck_large,
        specks_many,
        specks_a_few,
        round_spot,
        irregular_blot,
        salt_and_pepper,
        hair,
        scratch,
        staple,
        staple_holes,
        binder_holes,
        punched_holes,
        punched_holes_ringed,
        ragged_edge,
        scan_band,
        scan_wedge,
        broken_scan_edge,
        fold_across,
        fold_down,
        dashed_line,
        perforated_line,
        crop_marks,
        registration_marks,
        corner_ornaments,
        one_checkbox,
        checkbox_form,
        comb_field,
        fill_in_lines,
        ruled,
        crooked_rules,
        empty_table,
        border_frame,
        thick_separator,
        empty_signature_line,
        show_through_160,
        show_through_175,
        show_through_190,
        coffee_ring,
        tape,
        fold_shadow,
        smudge,
        paper_clip,
    )
}


# Pages with something printed.


def _line(
    rng: random.Random,
    points: float,
    string: str,
    fill: tuple[int, int, int] = BLACK,
    paper: tuple[int, int, int] = WHITE,
    stroke: int = 0,
) -> Page:
    image = sheet(paper)
    box = write(image, place(rng, 900, 250), string, points, fill, stroke)
    return image, around(box, margin=6)


def _sized(points: float, least: int = 2, most: int = 7) -> Kind:
    def kind(rng: random.Random) -> Page:
        return _line(rng, points, phrase(rng, least, most))

    return kind


def one_word(rng: random.Random) -> Page:
    return _line(rng, rng.randint(8, 12), rng.choice(WORDS[:12]))


def one_short_word(rng: random.Random) -> Page:
    return _line(
        rng, rng.randint(9, 12), rng.choice(("No", "Yes", "Tax", "Due", "Sum", "End"))
    )


def page_number(rng: random.Random) -> Page:
    return _line(rng, rng.randint(9, 12), str(rng.randint(12, 989)))


def page_of(rng: random.Random) -> Page:
    return _line(
        rng, rng.randint(8, 11), f"Page {rng.randint(1, 40)} of {rng.randint(41, 90)}"
    )


def dashed_number(rng: random.Random) -> Page:
    return _line(rng, rng.randint(9, 12), f"- {rng.randint(2, 98)} -")


def a_date(rng: random.Random) -> Page:
    date = f"{rng.randint(10, 28)}.0{rng.randint(1, 9)}.20{rng.randint(10, 27)}"
    return _line(rng, rng.randint(8, 12), date)


def a_sum(rng: random.Random) -> Page:
    return _line(
        rng, rng.randint(8, 12), f"{rng.randint(1, 999)},{rng.randint(10, 99)} EUR"
    )


def capitals(rng: random.Random) -> Page:
    return _line(rng, rng.randint(9, 14), phrase(rng, 1, 4).upper())


def bold_line(rng: random.Random) -> Page:
    return _line(rng, rng.randint(9, 14), phrase(rng, 2, 4), stroke=1)


def heading(rng: random.Random) -> Page:
    return _line(rng, rng.randint(22, 32), phrase(rng, 1, 2).title())


def title(rng: random.Random) -> Page:
    return _line(
        rng,
        rng.randint(44, 60),
        rng.choice(("REPORT", "Invoice", "ANNEX A", "Minutes")),
    )


def _coloured(colour: tuple[int, int, int]) -> Kind:
    def kind(rng: random.Random) -> Page:
        return _line(rng, rng.randint(9, 14), phrase(rng, 2, 5), fill=colour)

    return kind


def _grey_print(level: int) -> Kind:
    def kind(rng: random.Random) -> Page:
        return _line(rng, rng.randint(10, 14), phrase(rng, 2, 5), fill=grey(level))

    return kind


def on_coloured_paper(rng: random.Random) -> Page:
    paper = (rng.randint(225, 250), rng.randint(210, 240), rng.randint(180, 230))
    return _line(rng, rng.randint(9, 12), phrase(rng, 2, 5), paper=paper)


def _on_band(band: tuple[int, int, int], fill: tuple[int, int, int]) -> Kind:
    def kind(rng: random.Random) -> Page:
        image = sheet()
        x, y = place(rng, 900, 200)
        points = rng.randint(9, 16)
        string = phrase(rng, 2, 5)
        draw = ImageDraw.Draw(image)
        left, top, right, bottom = draw.textbbox((x, y), string, font=font(points))
        pad = rng.randint(8, 30)
        band_box = (left - pad, top - pad, right + pad, bottom + pad)
        draw.rectangle(band_box, fill=band)
        write(image, (x, y), string, points, fill)
        return image, band_box

    return kind


def inverted_page(rng: random.Random) -> Page:
    image = sheet(BLACK)
    box = write(
        image, place(rng, 900, 250), phrase(rng, 2, 5), rng.randint(9, 14), WHITE
    )
    return image, around(box, margin=6)


def paragraph(rng: random.Random) -> Page:
    image = sheet()
    x, y = place(rng, 1000, 500)
    points = rng.randint(8, 11)
    boxes = [
        write(image, (x, y + round(points * 3.6) * n), phrase(rng, 5, 10), points)
        for n in range(rng.randint(3, 8))
    ]
    return image, around(*boxes, margin=6)


def words_on_ruled_paper(rng: random.Random) -> Page:
    image, _ = ruled(rng)
    box = write(image, place(rng, 900, 250), phrase(rng, 2, 5), rng.randint(10, 14))
    return image, around(box, margin=6)


def words_in_a_table(rng: random.Random) -> Page:
    image = sheet()
    draw = ImageDraw.Draw(image)
    boxes: list[Box] = []
    for row in range(5):
        draw.line((150, 400 + 100 * row, 1500, 400 + 100 * row), fill=BLACK, width=3)
    for column in range(6):
        draw.line(
            (150 + 270 * column, 400, 150 + 270 * column, 800), fill=BLACK, width=3
        )
    for _ in range(rng.randint(2, 8)):
        at = (170 + 270 * rng.randrange(5), 425 + 100 * rng.randrange(4))
        boxes.append(write(image, at, str(rng.randint(10, 9999)), rng.randint(9, 12)))
    return image, around((150, 400, 1500, 800))


def words_on_a_dirty_scan(rng: random.Random) -> Page:
    image, _ = specks_many(rng)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, rng.randint(20, 90), HEIGHT), fill=BLACK)
    box = write(image, place(rng, 900, 250), phrase(rng, 2, 5), rng.randint(9, 14))
    return image, around(box, margin=6)


def words_in_a_shadow(rng: random.Random) -> Page:
    image, _ = shadow(rng)
    box = write(image, place(rng, 900, 250), phrase(rng, 2, 5), rng.randint(9, 14))
    return image, around(box, margin=6)


def words_by_a_dark_picture(rng: random.Random) -> Page:
    image = sheet()
    ImageDraw.Draw(image).rectangle(
        (150, 300, 1500, 900), fill=grey(rng.randint(20, 70))
    )
    at = (rng.randint(300, 1100), rng.randint(915, 940))
    box = write(image, at, f"Figure {rng.randint(1, 30)}", rng.randint(9, 12), grey(60))
    return image, around(box, margin=4)


PRINT: dict[str, Kind] = {
    "line_3pt": _sized(3, 4, 8),
    "line_4pt": _sized(4, 3, 8),
    "line_5pt": _sized(5),
    "line_6pt": _sized(6),
    "line_8pt": _sized(8),
    "line_10pt": _sized(10),
    "line_12pt": _sized(12),
    "line_14pt": _sized(14, 2, 5),
    **{
        kind.__name__: kind
        for kind in (
            one_word,
            one_short_word,
            page_number,
            page_of,
            dashed_number,
            a_date,
            a_sum,
            capitals,
            bold_line,
            heading,
            title,
            on_coloured_paper,
            inverted_page,
            paragraph,
            words_on_ruled_paper,
            words_in_a_table,
            words_on_a_dirty_scan,
            words_in_a_shadow,
            words_by_a_dark_picture,
        )
    },
    "red": _coloured((200, 0, 0)),
    "green": _coloured((0, 120, 0)),
    "blue": _coloured((0, 0, 200)),
    "brown": _coloured((140, 70, 20)),
    "grey_60": _grey_print(60),
    "grey_90": _grey_print(90),
    "grey_110": _grey_print(110),
    "grey_130": _grey_print(130),
    "grey_150": _grey_print(150),
    "white_on_black": _on_band(BLACK, WHITE),
    "white_on_blue": _on_band((0, 40, 160), WHITE),
    "white_on_grey_90": _on_band(grey(90), WHITE),
    "white_on_grey_130": _on_band(grey(130), WHITE),
    "black_on_grey": _on_band(grey(200), BLACK),
    "yellow_on_navy": _on_band((10, 20, 80), (255, 230, 0)),
}


def judged(name: str, kind: Kind, seed: int) -> tuple[bool, bool]:
    """Whether the page of ``kind`` and ``seed`` is judged inked, as a whole
    page and in the box of what is drawn."""
    image, box = kind(random.Random(f"{name} {seed}"))  # noqa: S311 - made pages
    ink = PageInk.of(image)
    return ink.on_page(), ink.in_box(box)


def main() -> None:
    first, past = int(sys.argv[1]), int(sys.argv[2])
    for title_, kinds, want in (("BLANK", BLANK, False), ("PRINT", PRINT, True)):
        wrong: dict[str, tuple[int, int]] = {}
        for name, kind in kinds.items():
            results = [judged(name, kind, seed) for seed in range(first, past)]
            page = sum(on is not want for on, _ in results)
            box = sum(inside is not want for _, inside in results)
            if page or box:
                wrong[name] = page, box
        print(f"{title_}: {len(kinds)} kinds, seeds {first} to {past - 1}")
        print(f"  kinds wrong as a page or in the box: {len(wrong)}")
        for name, (page, box) in wrong.items():
            print(f"    {name:24} page {page:3}  box {box:3}")


if __name__ == "__main__":
    main()
