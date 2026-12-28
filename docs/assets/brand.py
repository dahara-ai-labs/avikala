"""The logo of Avikala, one letter in two scripts, drawn from shapes of its own:
no typeface is used in it, so none is needed to show it.

The letter is a ring and a stem. Beside them it is the "a" of "avikala"; hung
from a line it is the "व" of "अविकल". The logo is that letter, then both names.

``files`` gives every form of it as SVG: the logo on paper, on midnight ink and
on white, in one colour both ways, the letter alone, and the icons. The figures'
generator writes them under ``logo/`` and checks them as it does its figures.
"""

# Two grounds, one family. "Midnight ink", on a dark theme:
MIDNIGHT = "#262B4A"
IVORY = "#F7F3EA"
OLD_GOLD = "#E0B15C"
MIDNIGHT_SOFT = "#B9BCD2"
MIDNIGHT_LINE = "#454B70"
MIDNIGHT_DEEP = "#1B1F38"
# "Paper", on a light one:
PAPER = "#F6F4EF"
PAPER_INK = "#2A2E4C"
# The gold chosen for paper, #C08A2E, a little deeper: it is to be seen at 3:1.
PAPER_GOLD = "#B6822D"
PAPER_SOFT = "#6A6D86"
PAPER_LINE = "#D9D4C8"
# On pure white, and in one colour.
WHITE = "#FFFFFF"
WHITE_INK = "#262B4A"
WHITE_GOLD = "#B9852F"
BLACK = "#111111"

# Centre lines, as SVG path data.
Paths = list[str]

_STROKE = 26
# The square the letter is drawn on.
_SQUARE = 200


def _n(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _strokes(paths: Paths, colour: str, width: float) -> str:
    drawn = "".join(f'<path d="{path}"/>' for path in paths)
    return (
        f'<g fill="none" stroke="{colour}" stroke-width="{_n(width)}" '
        f'stroke-linejoin="round">{drawn}</g>'
    )


def _circle_path(x: float, y: float, radius: float) -> str:
    """A circle whose leftmost point is at ``x``, as a path."""
    r, right = _n(radius), _n(x + 2 * radius)
    return (
        f"M{right} {_n(y)}A{r} {r} 0 1 1 {_n(x)} {_n(y)}A{r} {r} 0 1 1 {right} {_n(y)}Z"
    )


def ring_and_stem(line: str, ring: str, weight: float) -> str:
    """The letter on a square of 200: the ring, its stem, and the line it hangs
    from. The ring stops at the stem's middle, so that no edge of it shows past
    the stem."""
    top, stem, bottom = 38, 136, 118 + 48 + weight / 2
    return (
        f'<clipPath id="ring-cut"><path d="M-90 -90H{stem}V400H-90Z"/></clipPath>'
        f'<g clip-path="url(#ring-cut)"><path d="{_circle_path(40, 118, 48)}" '
        f'fill="none" stroke="{ring}" stroke-width="{_n(weight)}"/></g>'
        f'<path d="M{stem} {top}V{_n(bottom)}" fill="none" stroke="{line}" '
        f'stroke-width="{_n(weight)}"/>'
        f'<path d="M{_n(40 - weight / 2)} {top}H{_n(stem + weight / 2 + 14)}" '
        f'fill="none" stroke="{line}" stroke-width="{_n(weight)}"/>'
    )


def _latin() -> tuple[Paths, list[tuple[float, float]], float]:
    """ "avikala", each "a" a ring and a stem: its lines, its dot and its width.
    The baseline is at 100 and the x-height at 0."""
    gap, over = _STROKE + 27, _STROKE / 2
    x = 0.0
    paths: Paths = []
    dots: list[tuple[float, float]] = []
    for letter in "avikala":
        if letter == "a":
            paths.append(_circle_path(x, 50, 50))
            paths.append(f"M{_n(x + 100)} {_n(-over)}V{_n(100 + over)}")
            x += 100 + gap
        elif letter == "v":
            x -= gap * 0.25
            paths.append(f"M{_n(x)} 0L{_n(x + 43)} 100L{_n(x + 86)} 0")
            x += 86 + gap * 0.75
        elif letter == "i":
            paths.append(f"M{_n(x)} {_n(-over)}V{_n(100 + over)}")
            dots.append((x, -42))
            x += gap
        elif letter == "k":
            paths.append(f"M{_n(x)} -58V{_n(100 + over)}")
            paths.append(f"M{_n(x + 66)} {_n(-over * 0.6)}L{_n(x)} 60")
            end = f"{_n(x + 70 + over * 0.45)} {_n(100 + over * 0.7)}"
            paths.append(f"M{_n(x + 27)} 36L{end}")
            x += 70 + gap * 0.8
        elif letter == "l":
            paths.append(f"M{_n(x)} -58V{_n(100 + over)}")
            x += gap
    return paths, dots, x - gap


def _nagari() -> tuple[Paths, float]:
    """ "अविकल", hung from one line at 0 with stems down to 134: its lines and
    its width."""
    foot, gap, radius, middle = 134, _STROKE + 20, 38, 66
    paths: Paths = []

    def stem(x: float) -> None:
        paths.append(f"M{_n(x)} 0V{foot}")

    def va(x: float) -> float:
        """The ring and stem of "व"; where its stem stands."""
        paths.append(_circle_path(x, middle, radius))
        stem(x + 2 * radius)
        return x + 2 * radius

    # अ: its two bows, the bar that joins them to its stem, and the stem.
    paths.append(
        "M6 30C14 8 62 8 62 38C62 58 46 66 30 66C54 66 68 78 68 98C68 132 14 140 0 104"
    )
    paths.append("M36 66H112")
    stem(112)
    headline_from = 84
    # The short i stands before its consonant and arches over to its stem.
    i_at = 112 + gap
    paths.append(f"M{i_at} {foot}V0")
    end = va(i_at + gap * 0.86)
    paths.append(f"M{i_at} 0C{i_at} -66 {_n(end)} -66 {_n(end)} 0")
    # क
    end = va(end + gap)
    paths.append(
        f"M{_n(end)} 62C{_n(end + 12)} 34 {_n(end + 62)} 28 {_n(end + 62)} 66"
        f"C{_n(end + 62)} 88 {_n(end + 48)} 100 {_n(end + 34)} 96"
    )
    # ल
    x = end + 62 + gap
    paths.append(
        f"M{_n(x + 34)} 112C{_n(x + 10)} 108 {_n(x)} 90 {_n(x)} 70"
        f"A32 32 0 0 1 {_n(x + 64)} 70V88"
    )
    paths.append(f"M{_n(x + 64)} 70A32 32 0 0 1 {_n(x + 128)} 70")
    stem(x + 128)
    width = x + 128 + _STROKE / 2 + 8
    paths.append(f"M{headline_from} 0H{_n(width)}")
    return paths, width


# The letter is scaled to stand as high as the names' letters, and the names
# stand after it.
_SCALE = (199 - 53) / 158
_LATIN_AT = 132 + 78 + 13
_NAMES_APART = 13 + 70
_HEIGHT = 206


def _lockup_width() -> float:
    return _LATIN_AT + _latin()[2] + _NAMES_APART + _nagari()[1]


LOCKUP_SIZE = (_lockup_width(), _HEIGHT)


def lockup(line: str, ring: str) -> str:
    """The logo's shapes on a box of ``LOCKUP_SIZE``: the letter, "avikala" and
    "अविकल". ``ring`` colours the letter's ring and the dot of the i."""
    latin, dots, latin_width = _latin()
    nagari, _ = _nagari()
    at = f"translate({_n(-25 * _SCALE)},{_n(53 - 23 * _SCALE)}) scale({_SCALE:.4f})"
    dot = "".join(
        f'<circle cx="{_n(x)}" cy="{_n(y)}" r="16.2" fill="{ring}"/>' for x, y in dots
    )
    return (
        f'<g transform="{at}">{ring_and_stem(line, ring, 28)}</g>'
        f'<g transform="translate({_LATIN_AT},86)">'
        f"{_strokes(latin, line, _STROKE)}{dot}</g>"
        f'<g transform="translate({_n(_LATIN_AT + latin_width + _NAMES_APART)},65)">'
        f"{_strokes(nagari, line, _STROKE - 2)}</g>"
    )


def _document(inner: str, width: float, height: float, label: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_n(width)} '
        f'{_n(height)}" role="img" aria-label="{label}">{inner}</svg>\n'
    )


def _icon(size: int) -> str:
    """The letter on a tile of midnight ink. A small one is drawn heavier and larger on
    its tile, to hold its shape."""
    weight, pad = (36, 10) if size < 40 else (30, 24)
    scale = _n((_SQUARE - 2 * pad) / _SQUARE)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {_SQUARE} {_SQUARE}" aria-hidden="true">'
        f'<rect width="{_SQUARE}" height="{_SQUARE}" rx="45" fill="{MIDNIGHT}"/>'
        f'<g transform="translate({pad},{pad}) scale({scale})">'
        f'<g transform="translate(7,-4)">{ring_and_stem(IVORY, OLD_GOLD, weight)}'
        "</g></g></svg>\n"
    )


# By the name's ending: the colour of the lines and of the ring.
_LOGOS = {
    "on-paper": (PAPER_INK, PAPER_GOLD),
    "on-midnight": (IVORY, OLD_GOLD),
    "on-white": (WHITE_INK, WHITE_GOLD),
    "one-colour": (BLACK, BLACK),
    "one-colour-reversed": (WHITE, WHITE),
}


def files(label: str) -> dict[str, str]:
    """Every form of the logo, by its file's name; ``label`` is read to one who
    cannot see it."""
    made = {
        f"logo-{name}.svg": _document(lockup(line, ring), *LOCKUP_SIZE, label)
        for name, (line, ring) in _LOGOS.items()
    }
    for name in ("on-paper", "on-midnight", "on-white"):
        line, ring = _LOGOS[name]
        letter = f'<g transform="translate(7,-2)">{ring_and_stem(line, ring, 28)}</g>'
        made[f"symbol-{name}.svg"] = _document(letter, _SQUARE, _SQUARE, label)
    for size in (512, 180, 32, 16):
        made[f"icon-{size}.svg"] = _icon(size)
    return made
