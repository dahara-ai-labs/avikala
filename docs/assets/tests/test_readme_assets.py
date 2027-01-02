"""Tests of the README figure generator, ``docs/assets/readme_assets.py``."""

import dataclasses
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import jsonschema
import pytest
import readme_assets

from avikala.local import engine
from avikala.local.pins import PINS
from avikala.local.setup import sized
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.models import LAYOUT_FILES
from avikala_bench import charts

SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def sources() -> readme_assets.Sources:
    return readme_assets.load_sources()


@pytest.fixture(scope="module")
def files(sources: readme_assets.Sources) -> dict[str, str]:
    built = readme_assets.build(sources)
    # The figures and the chart; the logo's files are test_brand.py's.
    return {
        path.name: content
        for path, content in built.items()
        if path.suffix == ".svg" and path.parent == readme_assets.ASSETS
    }


def test_the_committed_assets_match_their_sources() -> None:
    # The same check as the readme-check hook, so `just check` fails on a
    # stale figure, a changed logo, a tape without its GIF or a broken link.
    assert readme_assets.main(["--check"]) == 0


def test_a_build_is_a_pure_function_of_the_sources(
    sources: readme_assets.Sources,
) -> None:
    assert readme_assets.build(sources) == readme_assets.build(sources)


def test_every_figure_comes_in_both_themes(files: dict[str, str]) -> None:
    for name in readme_assets.THEMED:
        assert f"{name}-light.svg" in files
        assert f"{name}-dark.svg" in files


def test_every_figure_is_titled_described_and_still_for_reduced_motion(
    files: dict[str, str],
) -> None:
    for name, content in files.items():
        root = ET.fromstring(content)  # noqa: S314 - our own output
        assert root.get("role") == "img", name
        title = root.find(f"{SVG}title")
        desc = root.find(f"{SVG}desc")
        assert title is not None, name
        assert title.text, name
        assert desc is not None, name
        assert desc.text, name
        assert "prefers-reduced-motion:reduce" in content, name


def test_no_figure_loads_anything_from_outside() -> None:
    for path in readme_assets.ASSETS.glob("*.svg"):
        content = path.read_text(encoding="utf-8")
        assert "href=" not in content, path
        assert "@import" not in content, path
        assert "url(http" not in content, path


@pytest.mark.parametrize(
    ("fixes", "expected"),
    [
        ("Q1, Q2 (the reference has no tests, CI or lint).", ["Q1", "Q2"]),
        (
            "A1\u2013A5, R4, S2 (in part), S6.",
            ["A1", "A2", "A3", "A4", "A5", "R4", "S2", "S6"],
        ),
        ("R3, R4 (in part), R5", ["R3", "R4", "R5"]),
    ],
)
def test_a_fixes_line_names_its_defects(fixes: str, expected: list[str]) -> None:
    assert readme_assets._expand(fixes) == expected  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("milestones", "expected"),
    [
        ((), "unscheduled"),
        ((3,), "done"),
        ((3, 7), "partly"),
        ((7, 9), "current"),
        ((5,), "planned"),
    ],
)
def test_a_defect_is_fixed_only_when_every_milestone_that_fixes_it_is_done(
    sources: readme_assets.Sources, milestones: tuple[int, ...], expected: str
) -> None:
    status = {3: "done", 5: "planned", 7: "current", 9: "planned"}
    given = dataclasses.replace(
        sources,
        milestones=tuple(
            dataclasses.replace(m, status=status.get(m.number, m.status))
            for m in sources.milestones
        ),
    )
    defect = dataclasses.replace(sources.defects[0], milestones=milestones)
    assert readme_assets.defect_status(defect, given) == expected


def with_releases(
    sources: readme_assets.Sources, releases: dict[int, str]
) -> readme_assets.Sources:
    """The sources with just these milestones done, each with its release."""
    return dataclasses.replace(
        sources,
        milestones=tuple(
            dataclasses.replace(
                m,
                status="done" if m.number in releases else "planned",
                release=releases.get(m.number),
            )
            for m in sources.milestones
        ),
    )


@pytest.mark.parametrize(
    ("releases", "expected"),
    [
        ({1: "v0.1.0"}, "Milestone 1 is released (`v0.1.0`)."),
        (
            {1: "v0.1.0", 2: "v0.2.0"},
            "Milestones 1 and 2 are released (`v0.1.0`, `v0.2.0`).",
        ),
        (
            {1: "v0.1.0", 2: "v0.2.0", 3: "v0.3.0", 7: "v0.4.0"},
            "Milestones 1 to 3 and 7 are released "
            "(`v0.1.0`, `v0.2.0`, `v0.3.0`, `v0.4.0`).",
        ),
    ],
)
def test_the_status_line_names_only_the_released_milestones(
    sources: readme_assets.Sources, releases: dict[int, str], expected: str
) -> None:
    # The tracks close their milestones out of numerical order.
    block = readme_assets.status_block(with_releases(sources, releases))
    assert block.endswith(expected), block


# A milestone is done only once its release is tagged (D29).
def test_a_current_milestone_whose_work_is_done_says_which_release_closes_it(
    sources: readme_assets.Sources,
) -> None:
    given = with_releases(sources, {1: "v0.1.0", 2: "v0.2.0"})
    given = dataclasses.replace(
        given,
        milestones=tuple(
            dataclasses.replace(m, status="current", closes="v0.7.0")
            if m.number == 4
            else m
            for m in given.milestones
        ),
    )

    block = readme_assets.status_block(given)

    assert "Milestones 1 and 2 are released (`v0.1.0`, `v0.2.0`); " in block
    assert block.endswith(
        "milestone 4, Inference on Modal, is current. "
        "The work of milestone 4 is done; it closes with `v0.7.0`."
    ), block


def test_releases_are_in_version_order_not_milestone_order(
    sources: readme_assets.Sources,
) -> None:
    given = with_releases(sources, {3: "v0.9.0", 4: "v0.11.0", 7: "v0.10.0"})
    assert given.releases == ("v0.9.0", "v0.10.0", "v0.11.0")


def test_a_deviation_row_says_what_is_in_place_and_what_is_planned(
    repository: Path,
) -> None:
    register = repository / "docs" / "deviations.md"
    register.write_text(
        "| V1 | a | b | c | D5 | In place (milestone 2): x. "
        "Planned (milestones 6, 9): y. |\n"
        "| V2 | a | b | c | D5 | Planned (from milestone 6): z |\n",
        encoding="utf-8",
    )
    assert readme_assets.read_deviations() == {
        "V1": readme_assets.Deviation((2,), (6, 9)),
        "V2": readme_assets.Deviation((), (6,)),
    }


def test_the_register_marks_which_defects_are_inferred(
    sources: readme_assets.Sources,
) -> None:
    inferred = {defect.id for defect in sources.defects if defect.inferred}
    assert {"A4", "P5"} <= inferred
    assert "R1" not in inferred


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the repository that the generator reads in place of this one."""
    root = readme_assets.ROOT
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=root,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.split("\0")
    for name in filter(None, tracked):
        source = root / name
        # A file deleted but not yet committed is listed and is not there.
        if source.exists():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, tmp_path / name, follow_symlinks=False)
    for constant in ("ASSETS", "LOGOS", "EXAMPLE", "NAMED"):
        inside = getattr(readme_assets, constant).relative_to(root)
        monkeypatch.setattr(readme_assets, constant, tmp_path / inside)
    monkeypatch.setattr(readme_assets, "ROOT", tmp_path)
    return tmp_path


def edit(path: Path, pattern: str, replacement: str) -> None:
    content, count = re.subn(
        pattern, replacement, path.read_text(encoding="utf-8"), count=1, flags=re.M
    )
    assert count == 1, pattern
    path.write_text(content, encoding="utf-8")


def check_errors(capsys: pytest.CaptureFixture[str]) -> str:
    assert readme_assets.main(["--check"]) == 1
    return capsys.readouterr().err


def test_check_passes_on_an_untouched_copy(repository: Path) -> None:
    assert readme_assets.main(["--check"]) == 0


def test_check_fails_on_a_stale_figure(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(
        repository / "docs" / "assets" / "hero-light.svg",
        "nothing missing",
        "all there",
    )
    assert "hero-light.svg differs from its source" in check_errors(capsys)


def test_check_fails_on_a_broken_link(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(repository / "README.md", r"\]\(GLOSSARY\.md\)", "](GLOSSARIES.md)")
    assert "README.md: GLOSSARIES.md does not exist" in check_errors(capsys)


@pytest.mark.parametrize(
    ("document", "path", "problem"),
    [
        # A page of the docs site links out of docs/ by the file's URL on GitHub.
        ("docs/pipeline.md", "blob/main/no-such-file.py", "does not exist"),
        (
            "docs/adr/0001-two-targets-one-contract.md",
            "tree/main/no-such-dir/",
            "does not exist",
        ),
        (
            "docs/pipeline.md",
            "blob/main/GLOSSARY.md#no-such-heading",
            "no heading with that anchor",
        ),
    ],
)
def test_check_fails_on_a_broken_link_into_the_repository(
    repository: Path,
    capsys: pytest.CaptureFixture[str],
    document: str,
    path: str,
    problem: str,
) -> None:
    link = f"https://github.com/dahara-ai-labs/avikala/{path}"
    with (repository / document).open("a", encoding="utf-8") as page:
        page.write(f"\n[a link]({link})\n")
    errors = check_errors(capsys)
    assert f"{document}: {link}" in errors
    assert problem in errors


def test_check_fails_on_a_broken_link_in_the_results_readme(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit(
        repository / "results" / "README.md",
        r"\]\(schema/result\.v1\.schema\.json\)",
        "](schema/result.v2.schema.json)",
    )
    assert (
        "results/README.md: schema/result.v2.schema.json does not exist"
        in check_errors(capsys)
    )


@pytest.mark.parametrize(
    ("pattern", "replacement"),
    [
        (r"Deviations: the \d+ rows", "Deviations: the 3 rows"),
        (r"(<img alt=\"Figure 5[^\"]*?)\d+ fixed", r"\g<1>30 fixed"),
        (r"\| Planned \(M5, M10, M13\) \|", "| **In place** (M5) |"),
    ],
)
def test_check_fails_when_the_readmes_counts_or_status_are_edited(
    repository: Path,
    capsys: pytest.CaptureFixture[str],
    pattern: str,
    replacement: str,
) -> None:
    edit(repository / "README.md", pattern, replacement)
    assert "README.md's generated text differs" in check_errors(capsys)


def test_check_fails_when_the_deviations_register_gains_a_row(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    register = repository / "docs" / "deviations.md"
    with register.open("a", encoding="utf-8") as rows:
        rows.write("| V99 | a | b | c | D2 | Planned (milestone 9) |\n")
    errors = check_errors(capsys)
    assert "README.md's generated text differs" in errors
    assert "numbers-light.svg differs from its source" in errors

    assert readme_assets.main([]) == 0
    assert readme_assets.main(["--check"]) == 0


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("01 · In one minute", "01--in-one-minute"),
        ("Credits and licence", "credits-and-licence"),
        ("The `parse` command, end to end", "the-parse-command-end-to-end"),
        ("[Schemathesis](https://example.test)", "schemathesis"),
    ],
)
def test_anchors_follow_githubs_rule(heading: str, anchor: str) -> None:
    assert readme_assets.slug(heading) == anchor


def test_a_repeated_heading_gets_a_numbered_anchor() -> None:
    assert readme_assets.anchors("# Notes\n\n## Notes\n") == {"notes", "notes-1"}


def test_contrast_is_wcags_ratio() -> None:
    assert readme_assets.contrast("#000000", "#FFFFFF") == pytest.approx(21)
    assert readme_assets.contrast("#777777", "#777777") == pytest.approx(1)


def with_current(
    sources: readme_assets.Sources, current: tuple[int, ...]
) -> readme_assets.Sources:
    """The sources with just these milestones current, and those not done planned,
    none of them waiting for a release."""
    return dataclasses.replace(
        sources,
        milestones=tuple(
            dataclasses.replace(m, status="current", closes=None)
            if m.number in current
            else dataclasses.replace(
                m, status="done" if m.status == "done" else "planned"
            )
            for m in sources.milestones
        ),
    )


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        ((4,), "; milestone 4, Inference on Modal, is current."),
        (
            (4, 5),
            "; milestone 4, Inference on Modal (track B), and milestone 5, "
            "Evaluation harness (track B), are current.",
        ),
        (
            (4, 5, 9),
            "; milestone 4, Inference on Modal (track B), milestone 5, Evaluation "
            "harness (track B), and milestone 9, Kubernetes target and autoscaling "
            "(track A), are current.",
        ),
        (
            (4, 5, 6, 9),
            "; milestone 4, Inference on Modal (track B), milestone 5, Evaluation "
            "harness (track B), milestone 6, Modal target (track B), and milestone "
            "9, Kubernetes target and autoscaling (track A), are current.",
        ),
    ],
)
def test_the_status_line_names_each_current_milestones_track(
    sources: readme_assets.Sources, current: tuple[int, ...], expected: str
) -> None:
    block = readme_assets.status_block(with_current(sources, current))
    assert block.endswith(expected), block


def status_texts(content: str) -> list[tuple[float, float, str]]:
    """Where each line of a figure that says what is current starts, its font
    size and its words."""
    return [
        (float(element.get("x", "0")), float(element.get("font-size", "0")), words)
        for element in ET.fromstring(content).iter(f"{SVG}text")  # noqa: S314
        if "urrent:" in (words := "".join(element.itertext())) or "current." in words
    ]


@pytest.mark.parametrize("current", [(4,), (4, 5), (4, 5, 9), (4, 5, 6, 9)])
@pytest.mark.parametrize(
    ("name", "right_edge"),
    [("milestones", readme_assets.WIDTH - 40)],
)
def test_a_figures_line_of_current_milestones_fits(
    sources: readme_assets.Sources,
    current: tuple[int, ...],
    name: str,
    right_edge: int,
) -> None:
    draw = readme_assets.THEMED[name]
    figure = draw(with_current(sources, current), readme_assets.PALETTES[0])

    [(x, size, words)] = status_texts(figure.render())

    assert x + readme_assets.width_of(words, size) <= right_edge, words
    for number in current:
        assert str(number) in words


def with_done(
    sources: readme_assets.Sources, done: tuple[int, ...]
) -> readme_assets.Sources:
    """The sources with just these milestones done, and the others current."""
    return dataclasses.replace(
        sources,
        milestones=tuple(
            dataclasses.replace(m, status="done" if m.number in done else "current")
            for m in sources.milestones
        ),
    )


def words_of(sources: readme_assets.Sources, name: str) -> str:
    """Every line of text a figure draws, one a line."""
    figure = readme_assets.THEMED[name](sources, readme_assets.PALETTES[0])
    drawn = ET.fromstring(figure.render()).iter(f"{SVG}text")  # noqa: S314
    return "\n".join("".join(element.itertext()) for element in drawn)


@pytest.mark.parametrize(
    ("done", "footnote"),
    [
        (
            (1, 2, 3, 7, 8),
            "KEDA is to scale the Kubernetes worker and engine from zero (M9); "
            "the Modal target is to use Modal's own autoscaler (M6).",
        ),
        (
            (1, 2, 3, 7, 8, 9),
            "KEDA scales the Kubernetes worker and engine from zero (M9); "
            "the Modal target is to use Modal's own autoscaler (M6).",
        ),
        (
            (1, 2, 3, 6, 7, 8, 9),
            "KEDA scales the Kubernetes worker and engine from zero (M9). "
            "The Modal target uses Modal's own autoscaler.",
        ),
    ],
)
def test_the_figure_of_the_targets_says_which_is_built(
    sources: readme_assets.Sources, done: tuple[int, ...], footnote: str
) -> None:
    assert footnote in words_of(with_done(sources, done), "targets").splitlines()


@pytest.mark.parametrize("locked", [frozenset[str](), frozenset({"xlsxwriter"})])
def test_the_hero_offers_excel_once_its_writer_is_locked(
    sources: readme_assets.Sources, locked: frozenset[str]
) -> None:
    given = dataclasses.replace(sources, locked=locked)

    line = "Markdown, JSON, Excel" if locked else "Markdown, JSON"
    assert line in words_of(given, "hero").splitlines()


def test_milestones_on_both_tracks_can_be_current_and_three_on_one(
    repository: Path,
) -> None:
    showcase = repository / "docs" / "assets" / "showcase.toml"
    for number in (4, 5, 6, 9):
        edit(showcase, rf'(number = {number}\nstatus = )"\w+"', r'\g<1>"current"')

    assert readme_assets.main([]) == 0
    assert readme_assets.main(["--check"]) == 0
    readme = (repository / "README.md").read_text(encoding="utf-8")
    assert "milestone 6, Modal target (track B)" in readme
    assert "milestone 9, Kubernetes target and autoscaling (track A)" in readme


# --------------------------------------------------------------------------
# The chart and the benchmark page, and README the benchmarks figure (C123)

BENCHMARKS_FIGURE = (
    "docs/assets/benchmarks-light.svg",
    "docs/assets/benchmarks-dark.svg",
)
CHART_AND_PAGE = (
    "docs/assets/accuracy-cost-light.svg",
    "docs/assets/accuracy-cost-dark.svg",
    "docs/benchmarks.md",
)


def add_made_up_results(repository: Path) -> None:
    """The harness's made-up result files, in the copy's own results/."""
    made_up = repository / "benchmarks" / "tests" / "fixtures" / "made-up-results"
    for path in made_up.glob("*/*/*.json"):
        target = repository / "results" / path.relative_to(made_up)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def switch_benchmarks_figure(repository: Path, to: str) -> None:
    showcase = repository / "docs" / "assets" / "showcase.toml"
    edit(showcase, r"^from_results = \w+$", f"from_results = {to}")


def contents(repository: Path, names: tuple[str, ...]) -> list[bytes]:
    return [(repository / name).read_bytes() for name in names]


def benchmarks_figure_alt(repository: Path) -> str:
    readme = (repository / "README.md").read_text(encoding="utf-8")
    [alt] = re.findall(r'<img alt="(Figure 6, benchmarks[^"]*)"', readme)
    return alt


def test_benchmarks_figure_is_as_it_was_with_result_files_until_the_setting_changes(
    repository: Path,
) -> None:
    switch_benchmarks_figure(repository, "false")
    before = contents(repository, BENCHMARKS_FIGURE)
    alt = benchmarks_figure_alt(repository)
    add_made_up_results(repository)

    assert readme_assets.main([]) == 0

    assert contents(repository, BENCHMARKS_FIGURE) == before
    assert benchmarks_figure_alt(repository) == alt
    assert b"No figures yet" in before[0]
    assert readme_assets.main(["--check"]) == 0


def test_benchmarks_figure_is_drawn_from_the_results_once_the_setting_says_so(
    repository: Path,
) -> None:
    add_made_up_results(repository)
    switch_benchmarks_figure(repository, "true")

    assert readme_assets.main([]) == 0

    for content in contents(repository, BENCHMARKS_FIGURE):
        root = ET.fromstring(content)  # noqa: S314 - our own output
        said = "\n".join(
            "".join(element.itertext()) for element in root.iter(f"{SVG}text")
        )
        assert "50.00 \u00b7 $2 engine cost" in said
        assert "40.00 \u00b7 $4 engine cost" in said
        assert "engine not saturated (25% of samples)" in said
        assert "Published, not measured here" in said
        assert "No figures yet" not in said
    assert "50.00" in benchmarks_figure_alt(repository)
    assert readme_assets.main(["--check"]) == 0


def test_benchmarks_figure_switched_over_with_no_result_file_says_there_is_none(
    repository: Path,
) -> None:
    switch_benchmarks_figure(repository, "true")

    assert readme_assets.main([]) == 0

    for content in contents(repository, BENCHMARKS_FIGURE):
        assert b"No figures yet" in content


def test_the_setting_is_true_or_false(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    switch_benchmarks_figure(repository, '"no"')

    assert "from_results must be true or false" in check_errors(capsys)


def test_check_fails_when_a_result_file_is_added_and_nothing_redrawn(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_made_up_results(repository)

    said = check_errors(capsys)

    for name in CHART_AND_PAGE:
        assert name in said


@pytest.mark.parametrize(
    ("name", "pattern", "replacement"),
    [
        ("docs/assets/accuracy-cost-light.svg", "No figures yet", "Some figures"),
        ("docs/assets/accuracy-cost-dark.svg", "No figures yet", "Some figures"),
        ("docs/benchmarks.md", "No result file is committed yet", "A result"),
    ],
)
def test_check_fails_when_the_chart_or_the_page_is_edited_by_hand(
    repository: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    pattern: str,
    replacement: str,
) -> None:
    edit(repository / name, pattern, replacement)

    assert f"{name}" in check_errors(capsys)


def test_check_names_a_result_file_the_generator_refuses(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_made_up_results(repository)
    path = "results/olmocr-bench/avikala/2000-01-01-fixture-accuracy.json"
    edit(repository / path, '"kind": "modal"', '"kind": "simulator"')

    assert f"{path}: its engine is 'simulator'" in check_errors(capsys)


def test_the_charts_themes_are_the_figures_palettes() -> None:
    for theme, palette in zip(charts.THEMES, readme_assets.PALETTES, strict=True):
        for name, value in dataclasses.asdict(theme).items():
            assert getattr(palette, name) == value, (theme.name, name)


# --------------------------------------------------------------------------
# The product's names, the sizes and figure 1


def renamed(sources: readme_assets.Sources) -> readme_assets.Sources:
    product = dataclasses.replace(
        sources.product, name="Qwerty", command="qwerty", native="क"
    )
    return dataclasses.replace(sources, product=product)


def test_the_figures_take_the_products_names_from_one_table(
    sources: readme_assets.Sources,
) -> None:
    given = renamed(sources)

    assert "qwerty parse" in words_of(given, "replicate").splitlines()
    hero = readme_assets.THEMED["hero"](given, readme_assets.PALETTES[0])
    assert hero.title == "Qwerty"
    assert hero.alt.startswith("Qwerty, क: ")


def test_each_figures_number_is_the_one_in_the_table(
    sources: readme_assets.Sources,
) -> None:
    for name, number in readme_assets.FIGURE_NUMBERS.items():
        figure = readme_assets.THEMED[name](sources, readme_assets.PALETTES[0])
        assert f"FIG. {number} · " in words_of(sources, name).upper(), name
        assert figure.alt.startswith(f"Figure {number}, "), name
    assert sorted(readme_assets.FIGURE_NUMBERS.values()) == list(
        range(1, len(readme_assets.FIGURE_NUMBERS) + 1)
    )


def test_the_download_is_what_the_pins_add_up_to(
    sources: readme_assets.Sources,
) -> None:
    pins = PINS
    recogniser = pins.recognisers[engine.DEFAULT_PROFILE]
    total = pins.engine.size + recogniser.weights.size + recogniser.projector.size
    total += sum(file.size or 0 for file in LAYOUT_FILES)

    assert sized(total) in words_of(sources, "numbers").splitlines()
    table = readme_assets.sizes_block(sources)
    assert sized(recogniser.weights.size + recogniser.projector.size) in table
    assert sized(pins.engine.size) in table
    assert recogniser.served_as.rpartition("/")[2] in table
    assert "pins.py" in readme_assets.sources_block(sources)


def test_figure_1_shows_the_markdown_that_the_pipeline_writes(
    sources: readme_assets.Sources,
) -> None:
    shown = readme_assets.named_lines(sources)

    elements = sources.named.elements
    assert "\n\n".join(line for _, line in shown if line) + "\n" == to_markdown(
        elements
    )
    assert [element.id for element, _ in shown] == [e.id for e in elements]


def figure_1_lines(sources: readme_assets.Sources) -> dict[str, str]:
    return {element.id: line for element, line in readme_assets.named_lines(sources)}


def test_an_alt_text_stands_on_one_line() -> None:
    # A blank line inside it would end the README's block of HTML.
    assert "\n" not in readme_assets.alt_attribute("a mark\n\n[and a line]")


def test_figure_1_names_a_failed_part(sources: readme_assets.Sources) -> None:
    assert figure_1_lines(sources)["p1-3"] == "<!-- element p1-3 failed -->"


def test_figure_1_names_the_picture(sources: readme_assets.Sources) -> None:
    assert figure_1_lines(sources)["p1-2"] == (
        "[Chart p1-2 on page 1: content not read]"
    )


def test_figure_1_names_the_print_passed_over(
    sources: readme_assets.Sources,
) -> None:
    assert figure_1_lines(sources)["p1-4"] == (
        "<!-- element p1-4 failed -->\n\n[Print p1-4 on page 1: not read]"
    )


def test_figure_1s_example_is_a_result_of_the_contract() -> None:
    schema = json.loads(
        (readme_assets.ROOT / "contracts" / "result.v1.schema.json").read_text()
    )
    given = json.loads(readme_assets.NAMED.read_text(encoding="utf-8"))
    jsonschema.validate(given, schema)


def test_the_stack_names_a_package_only_once_the_lock_file_holds_it(
    sources: readme_assets.Sources,
) -> None:
    entry = {
        "group": "Toolchain",
        "name": "Nothing Real",
        "monogram": "Nr",
        "role": "a test",
        "status": "in use",
        "package": "no-such-package-anywhere",
    }
    given = dataclasses.replace(sources, stack=(*sources.stack, entry))

    assert "Nothing Real" not in words_of(given, "stack")
    assert (
        "Nothing Real"
        not in readme_assets.THEMED["stack"](given, readme_assets.LIGHT).alt
    )


def test_the_readme_need_not_show_what_it_does_not_show_yet(
    sources: readme_assets.Sources,
) -> None:
    markdown = (readme_assets.ROOT / "README.md").read_text(encoding="utf-8")
    markdown += "\n<!-- gen:sizes -->\nold\n<!-- /gen:sizes -->\n"

    written = readme_assets.render_readme(sources, markdown)

    assert '<img alt="Figure 1, what was not read is named.' in written
    assert readme_assets.sizes_block(sources) in written
    assert "\nold\n" not in written


def test_the_hero_is_for_the_reader_not_for_us(
    sources: readme_assets.Sources,
) -> None:
    words = words_of(sources, "hero")
    product = sources.product

    assert "Reads your documents, and says" in words.splitlines()
    assert readme_assets.the_promise(product) in words.splitlines()
    assert product.meaning not in words.splitlines()
    assert f"{sources.releases[-1]} · free and open source" in words.splitlines()
    assert "Markdown, JSON" in words
    assert "on your computer" not in words.lower()
    assert "names what it missed" not in words.lower()
    assert "milestone" not in words.lower()
    assert "current" not in words.lower()


def test_the_narrow_hero_can_be_read_on_a_phone() -> None:
    sources = readme_assets.load_sources()
    figure = readme_assets.hero_narrow(sources, readme_assets.LIGHT)
    content = ET.fromstring(figure.render())  # noqa: S314 - our own output
    # A phone 380 pixels wide, less the page's margins.
    scale = 348 / figure.width
    sizes = [float(t.get("font-size", "0")) for t in content.iter(f"{SVG}text")]

    assert sizes
    assert min(sizes) * scale >= 11
    assert "not read" in words_of(sources, "hero-narrow").splitlines()


def test_the_readme_shows_the_narrow_hero_first_on_a_narrow_screen() -> None:
    markdown = (readme_assets.ROOT / "README.md").read_text(encoding="utf-8")
    [picture] = [
        p
        for p in re.findall(r"<picture>.*?</picture>", markdown, flags=re.S)
        if "docs/assets/hero-light.svg" in p
    ]
    sources_of = re.findall(r'<source media="([^"]+)" srcset="([^"]+)"', picture)

    # The first that matches is taken, so the narrow ones come first.
    assert sources_of == [
        (
            "(max-width: 640px) and (prefers-color-scheme: dark)",
            "docs/assets/hero-narrow-dark.svg",
        ),
        ("(max-width: 640px)", "docs/assets/hero-narrow-light.svg"),
        ("(prefers-color-scheme: dark)", "docs/assets/hero-dark.svg"),
    ]


def test_the_output_figure_cuts_no_formula_open(files: dict[str, str]) -> None:
    content = ET.fromstring(files["output-light.svg"])  # noqa: S314 - our own output
    shown = [line.text for line in content.iter(f"{SVG}text")]

    assert shown.count("$$") == 2
