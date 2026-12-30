"""Tests of the scripts that make the README's recordings,
``docs/assets/recordings/``. None records anything: they hold the made-up
document and the tapes to what the recordings are to show.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import app_reading
import mcp_client
import pypdfium2 as pdfium
import pytest
import recording
import terminal
from make_document import PRINTED_TOTAL, amounts, invoice_pdf

from avikala.pipeline import cli, models
from layout_model_support import REQUIRE_LAYOUT_MODEL_VARIABLE


def test_the_document_has_two_pages_and_is_the_same_every_time() -> None:
    made = invoice_pdf()

    assert made == invoice_pdf()
    document = pdfium.PdfDocument(made)
    assert len(document) == 2
    document.close()


def test_the_documents_total_is_wrong_on_purpose() -> None:
    assert sum(amounts()) != PRINTED_TOTAL


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> Path:
    try:
        models.check_layout_model()
    except models.MissingWeightsError as error:
        if os.environ.get(REQUIRE_LAYOUT_MODEL_VARIABLE) == "1":
            pytest.fail(f"{error} ({REQUIRE_LAYOUT_MODEL_VARIABLE}=1)")
        pytest.skip(str(error))
    prefix = recording.product()["env_prefix"]
    for name in list(os.environ):
        if name.startswith(f"{prefix}_"):
            monkeypatch.delenv(name)
    return models.models_dir()


def test_the_story_the_recordings_tell_holds_with_a_stand_in(
    tmp_path: Path,
    clean_environment: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The layout model finds the table and the chart, and the table check says
    that the printed total does not add up."""
    document = tmp_path / "invoice.pdf"
    document.write_bytes(invoice_pdf())
    result = tmp_path / "invoice.json"
    markdown = tmp_path / "invoice.md"

    with recording.stand_in_engine() as url:
        code = cli.main(
            [
                "parse",
                str(document),
                "--output",
                str(result),
                "--markdown",
                str(markdown),
                "--engine-url",
                url,
                "--model",
                "stand-in",
                "--profile",
                "glm-ocr",
            ]
        )
    assert code == 0
    assert "<table>" in markdown.read_text(encoding="utf-8")
    text = result.read_text(encoding="utf-8")
    assert '"layout_label": "chart"' in text
    capsys.readouterr()

    assert cli.main(["check", str(result)]) == 3
    assert f"{PRINTED_TOTAL:,.2f}" in capsys.readouterr().err


# Each scene, in each theme it is recorded in.
TAKES = [(scene, shade) for scene in terminal.SCENES for shade in terminal.takes(scene)]


@pytest.mark.parametrize(("scene", "shade"), TAKES)
def test_a_tape_is_written_in_full_and_ends_with_its_still(
    scene: str, shade: str | None
) -> None:
    tape = terminal.tape(scene, dry=None, shade=shade)
    product = recording.product()

    assert not re.search(r"@[a-z_]+@", tape)
    name, still = terminal.names(scene, shade)
    assert f"\nOutput {name}\n" in tape
    lines = [line for line in tape.splitlines() if not line.startswith("#")]
    assert lines[-2:] == [f"Screenshot {still}", "Sleep 1s"]
    command = product["mcp_command" if scene == "mcp" else "command"]
    assert f"{command} " in tape
    assert "npx" not in tape


def test_the_langchain_loader_is_recorded_light_and_dark() -> None:
    light = terminal.tape("langchain", dry=None, shade="light")
    dark = terminal.tape("langchain", dry=None, shade="dark")

    assert 'Set Theme "Github"' in light
    assert 'Set Theme "GitHub Dark"' in dark
    assert terminal.names("langchain", "light") == (
        "langchain-light.gif",
        "langchain-still-light.png",
    )
    # The program is shown first, and then run.
    assert dark.index('Type "cat read.py"') < dark.index('Type "python read.py"')


def test_the_readme_shows_the_program_that_the_recording_runs() -> None:
    readme = (recording.ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.findall(r"```python\n(.*?)```", readme, flags=re.S)
    program = (recording.RECORDINGS / "read.py").read_text(encoding="utf-8")

    assert program in shown
    # Short enough to be read where it stands.
    assert len(program.splitlines()) <= 10


@pytest.mark.parametrize("scene", terminal.SCENES)
def test_the_tapes_take_the_products_names_from_the_table(
    scene: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = recording.product()
    names = real | {
        "command": "qwerty",
        "mcp_command": "qwerty-mcp",
        "env_prefix": "QWERTY",
    }
    monkeypatch.setattr(recording, "product", lambda: names)

    tape = terminal.tape(scene, dry=None, shade=terminal.takes(scene)[0])

    assert real["command"] not in tape
    assert real["env_prefix"] not in tape
    assert "qwerty" in tape


def test_a_real_parse_is_recorded_with_all_its_options_or_not_at_all() -> None:
    every = "--output --markdown --tables --figures"

    assert terminal.parse_options(every, dry=False) == [
        "--tables invoice.xlsx",
        "--figures pictures",
    ]
    with pytest.raises(SystemExit, match="--figures"):
        terminal.parse_options("--output --markdown --tables", dry=False)
    assert terminal.parse_options("--output --markdown", dry=True) == []


@pytest.mark.parametrize("folder", ["docs/assets/terminal", "docs", "."])
def test_a_dry_run_writes_nothing_into_the_repository(folder: str) -> None:
    with pytest.raises(SystemExit, match="outside the repository"):
        terminal.main(["parse", "--dry-run", "--out", str(recording.ROOT / folder)])


def test_a_frame_lasts_as_long_as_it_stood_but_a_wait_is_shortened() -> None:
    film = app_reading.Film(speed=4)
    film.add(b"start page", at=0.0)
    film.add(b"start page", at=0.5)
    film.add(b"reading", at=1.0, waiting=True)
    film.add(b"read", at=9.0)

    frames = film.frames(rest=3.0, end=9.5)

    assert [(frame, ms) for frame, ms in frames] == [
        (b"start page", 1000),
        (b"reading", 2000),
        (b"read", 3500),
    ]


def test_the_app_is_recorded_under_the_products_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = recording.product() | {"command": "qwerty"}
    monkeypatch.setattr(recording, "product", lambda: names)

    assert app_reading.app_command(None)[0].endswith("qwerty")
    assert app_reading.app_command(None)[1:] == ["app", "--no-open"]


def test_the_address_of_the_app_is_read_from_the_file_it_leaves() -> None:
    page = '<meta http-equiv="refresh" content="0; url=http://h/#token=a&amp;b=c">'

    assert app_reading.address_in(page) == "http://h/#token=a&b=c"


def test_the_mcp_client_prints_the_call_and_the_answers_first_lines() -> None:
    lines = mcp_client.first_lines("short\n" + "x" * 200 + "\nmore" * 20)

    assert lines[0] == "  short"
    assert lines[1] == f"  {'x' * mcp_client.WIDTH} …"
    assert len(lines) == mcp_client.LINES + 1
    assert lines[-1] == f"  … and {22 - mcp_client.LINES} more lines"


def test_the_mcp_client_calls_the_tool_of_a_server_it_starts(tmp_path: Path) -> None:
    product = recording.product()
    prefix = product["env_prefix"]
    (tmp_path / "invoice.pdf").write_bytes(invoice_pdf())
    server = shutil.which(product["mcp_command"], path=str(Path(sys.executable).parent))
    assert server
    with terminal._memory_target() as url:  # pyright: ignore[reportPrivateUsage]
        said = subprocess.run(  # noqa: S603 - our own client
            [
                sys.executable,
                str(recording.RECORDINGS / "mcp_client.py"),
                server,
                "invoice.pdf",
            ],
            cwd=tmp_path,
            env=os.environ
            | {
                f"{prefix}_MCP_WORKSPACE": str(tmp_path),
                f"{prefix}_MCP_URL": url,
                f"{prefix}_MCP_AUTH": "none",
            },
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
    assert said.returncode == 0, said.stderr
    assert said.stdout.startswith(
        'tools: parse_document\ncall:  parse_document {"file_path": "invoice.pdf"}\n'
        "answer:\n"
    )


def test_the_tools_own_python_runs_the_client(tmp_path: Path) -> None:
    environment = tmp_path / "tools" / "tool" / "bin"
    environment.mkdir(parents=True)
    (environment / "python").touch()
    (environment / "a-tool").touch()
    commands = tmp_path / "bin"
    commands.mkdir()
    (commands / "a-tool").symlink_to(environment / "a-tool")

    assert terminal.tool_environment(commands, "a-tool") == environment.resolve()


def test_a_recording_starts_without_what_an_earlier_one_wrote(tmp_path: Path) -> None:
    folder = recording.made_up_home(tmp_path)
    (folder / "invoice.md").write_text("old")
    (folder / "pictures").mkdir()
    (folder / "pictures" / "p2-4.png").write_bytes(b"old")
    (folder / "pictures" / "figures.json").write_text("{}")
    (folder / "kept.txt").write_text("not ours")

    recording.made_up_home(tmp_path)

    assert sorted(path.name for path in folder.iterdir()) == [
        "invoice.pdf",
        "kept.txt",
    ]


def test_the_app_is_recorded_where_setup_put_its_models(tmp_path: Path) -> None:
    prefix = recording.product()["env_prefix"]
    light = app_reading.app_environment(tmp_path, "light")
    dark = app_reading.app_environment(tmp_path, "dark")

    assert light["HOME"] == dark["HOME"] == str(tmp_path)
    assert light[f"{prefix}_APP_DIR"] != dark[f"{prefix}_APP_DIR"]
