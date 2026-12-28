"""Tests of the logo, ``docs/assets/brand.py``."""

import re
import xml.etree.ElementTree as ET

import brand
import pytest
import readme_assets

SVG = "{http://www.w3.org/2000/svg}"
LABEL = "Avikala अविकल"

VARIANTS = {
    "logo-on-paper.svg": {brand.PAPER_INK, brand.PAPER_GOLD},
    "logo-on-midnight.svg": {brand.IVORY, brand.OLD_GOLD},
    "logo-on-white.svg": {brand.WHITE_INK, brand.WHITE_GOLD},
    "logo-one-colour.svg": {brand.BLACK},
    "logo-one-colour-reversed.svg": {brand.WHITE},
    "symbol-on-paper.svg": {brand.PAPER_INK, brand.PAPER_GOLD},
    "symbol-on-midnight.svg": {brand.IVORY, brand.OLD_GOLD},
    "symbol-on-white.svg": {brand.WHITE_INK, brand.WHITE_GOLD},
}
# The ground each form is for, by the file's name.
GROUNDS = {
    "on-paper": brand.PAPER,
    "on-midnight": brand.MIDNIGHT,
    "on-white": brand.WHITE,
}
ICONS = (512, 180, 32, 16)


@pytest.fixture(scope="module")
def files() -> dict[str, str]:
    return brand.files(LABEL)


def colours(content: str) -> set[str]:
    return set(re.findall(r'(?:fill|stroke)="(#[0-9A-Fa-f]{3,6})"', content))


def test_every_form_of_the_logo_is_made(files: dict[str, str]) -> None:
    assert set(files) == {*VARIANTS, *(f"icon-{size}.svg" for size in ICONS)}


def test_no_form_needs_a_font_or_anything_from_outside(
    files: dict[str, str],
) -> None:
    for name, content in files.items():
        root = ET.fromstring(content)  # noqa: S314 - our own output
        assert not list(root.iter(f"{SVG}text")), name
        assert "href=" not in content, name


@pytest.mark.parametrize("name", VARIANTS)
def test_each_form_is_in_its_own_colours(files: dict[str, str], name: str) -> None:
    assert colours(files[name]) == VARIANTS[name]


@pytest.mark.parametrize("size", ICONS)
def test_an_icon_is_of_its_size_on_midnight_and_heavier_when_small(
    files: dict[str, str], size: int
) -> None:
    content = files[f"icon-{size}.svg"]
    root = ET.fromstring(content)  # noqa: S314 - our own output

    assert (root.get("width"), root.get("height")) == (str(size), str(size))
    assert colours(content) == {brand.MIDNIGHT, brand.IVORY, brand.OLD_GOLD}
    assert f'stroke-width="{36 if size < 40 else 30}"' in content


def test_the_names_are_read_to_one_who_cannot_see_them(
    files: dict[str, str],
) -> None:
    assert f'aria-label="{LABEL}"' in files["logo-on-midnight.svg"]


def test_the_lockup_holds_the_letter_and_both_names(files: dict[str, str]) -> None:
    logo = files["logo-on-midnight.svg"]
    letter = files["symbol-on-midnight.svg"]
    root = ET.fromstring(logo)  # noqa: S314 - our own output
    width, height = map(float, root.get("viewBox", "").split()[2:])

    # The letter's ring is in both; the names are far wider than it.
    ring = re.search(r'<path d="(M136 118A48 48[^"]*)"', letter)
    assert ring
    assert ring[1] in logo
    assert width / height > 7


@pytest.mark.parametrize("name", [n for n in VARIANTS if "one-colour" not in n])
def test_the_ring_and_the_letters_stand_out_from_their_ground(name: str) -> None:
    ground = GROUNDS[name.removesuffix(".svg").partition("-")[2]]

    # WCAG's 3:1 for a shape that carries meaning.
    for colour in VARIANTS[name]:
        assert readme_assets.contrast(colour, ground) >= 3, colour


@pytest.mark.parametrize(
    ("theme", "ground", "letters", "ring"),
    [
        (readme_assets.LIGHT, brand.PAPER, brand.PAPER_INK, brand.PAPER_GOLD),
        (readme_assets.DARK, brand.MIDNIGHT, brand.IVORY, brand.OLD_GOLD),
    ],
    ids=["paper", "midnight"],
)
@pytest.mark.parametrize("name", ["hero", "hero-narrow"])
def test_each_hero_carries_the_logo_on_its_ground(
    name: str,
    theme: readme_assets.Palette,
    ground: str,
    letters: str,
    ring: str,
) -> None:
    sources = readme_assets.load_sources()

    figure = readme_assets.THEMED[name](sources, theme)
    content = figure.render()

    assert f'fill="{ground}"' in content
    assert brand.lockup(letters, ring) in content
    assert "व of अविकल" in figure.alt


@pytest.mark.parametrize("hero", readme_assets.HEROES.values(), ids=lambda p: p.name)
def test_the_heros_small_text_can_be_read(hero: readme_assets.Palette) -> None:
    page = readme_assets.PAGE
    pairs = {
        "letters": (hero.ink, hero.card),
        "soft text": (hero.muted, hero.card),
        "kicker": (hero.accent_text, hero.card),
        "code": (hero.code_ink, hero.code_bg),
        "code, soft": (hero.code_muted, hero.code_bg),
        "heading in code": (hero.code_string, hero.code_bg),
        "key in code": (hero.code_key, hero.code_bg),
        "line not read": (brand.OLD_GOLD, hero.code_bg),
        "the tag": (readme_assets.TAG_TEXT, page.accent),
    }

    for what, (colour, ground) in pairs.items():
        assert readme_assets.contrast(colour, ground) >= 4.5, what


@pytest.mark.parametrize("palette", readme_assets.PALETTES, ids=lambda p: p.name)
def test_the_accents_from_the_logo_can_be_seen(
    palette: readme_assets.Palette,
) -> None:
    # WCAG's 3:1 for graphics, and 4.5:1 for small text.
    for ground in (palette.card, palette.page):
        for colour in (palette.accent, *palette.categories):
            assert readme_assets.contrast(colour, ground) >= 3, colour
    assert readme_assets.contrast(palette.accent_text, palette.card) >= 4.5


def test_check_covers_the_logos_files() -> None:
    built = readme_assets.build(readme_assets.load_sources())

    folder = readme_assets.ASSETS / "logo"
    assert {path.name for path in built if path.parent == folder} == set(
        brand.files(LABEL)
    )
