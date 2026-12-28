"""Running the pipeline over a list of pages, and keeping a run off the network."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from avikala_bench.blind import convert, offline


def test_a_page_is_parsed_by_the_project_s_command() -> None:
    command = convert.parse_command(
        Path("pdfs/a/b.c.pdf"),
        Path("out/a/b.c"),
        avikala="avikala",
        engine_url="http://127.0.0.1:1",
        model="made/up",
        profile="glm-ocr",
    )

    assert command[:3] == ["avikala", "parse", str(Path("pdfs/a/b.c.pdf"))]
    assert command[command.index("--output") + 1] == str(Path("out/a/b.c.result.json"))
    assert command[command.index("--markdown") + 1] == str(Path("out/a/b.c.md"))


def test_the_environment_of_a_parse_has_no_settings_and_no_telemetry() -> None:
    kept = convert.environment({"AVIKALA_MODEL": "x", "PATH": "/bin"})

    assert kept["PATH"] == "/bin"
    assert "AVIKALA_MODEL" not in kept
    assert kept["ORT_DISABLE_TELEMETRY"] == "1"


def test_each_page_s_exit_is_recorded_and_a_parsed_page_is_left(tmp_path: Path) -> None:
    calls: list[str] = []

    def command(page: Path, base: Path) -> list[str]:
        calls.append(page.name)
        code = "import time; time.sleep(30)" if page.name == "slow.pdf" else "exit(3)"
        return [sys.executable, "-c", code]

    pages = ["a/quick.pdf", "a/slow.pdf"]
    run = lambda: convert.convert(  # noqa: E731
        pages, tmp_path / "pdfs", tmp_path / "out", command=command, seconds=2
    )

    assert [(o["page"], o["exit"]) for o in run()] == [
        ("a/quick.pdf", 3),
        ("a/slow.pdf", "timeout"),
    ]
    assert json.loads((tmp_path / "out/a/quick.meta.json").read_text())["exit"] == 3
    assert [o["exit"] for o in run()] == [3, "timeout"]
    assert calls == ["quick.pdf", "slow.pdf"]


def test_a_sandboxed_command_runs_under_the_rule() -> None:
    assert offline.sandboxed(["true"], Path("rule.sb")) == [
        "sandbox-exec",
        "-f",
        "rule.sb",
        "true",
    ]


def test_without_a_sandbox_the_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def none(name: str) -> None:
        return None

    monkeypatch.setattr(shutil, "which", none)

    with pytest.raises(offline.OfflineError, match="sandbox-exec"):
        offline.check_blocks()


needs_sandbox = pytest.mark.skipif(
    shutil.which("sandbox-exec") is None, reason="sandbox-exec is macOS's"
)


@needs_sandbox
def test_the_rule_refuses_outside_addresses_and_leaves_loopback() -> None:
    offline.check_blocks()


@needs_sandbox
def test_a_rule_that_lets_connections_out_is_found(tmp_path: Path) -> None:
    # Reads as loopback only, and is not: the local address of an outgoing
    # connection matches "localhost".
    rule = tmp_path / "open.sb"
    rule.write_text(
        "(version 1)\n(allow default)\n(deny network*)\n"
        '(allow network* (local ip "localhost:*"))\n'
        '(allow network* (remote ip "localhost:*"))\n'
    )

    with pytest.raises(offline.OfflineError, match="outside address"):
        offline.check_blocks(rule)
