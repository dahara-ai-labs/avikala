"""The command names a setting under the project's old name as it starts, on
standard error, as standard output carries the protocol."""

from pathlib import Path

import pytest

from avikala_mcp.cli import main
from avikala_mcp.old_settings import old_settings_line


def test_nothing_is_said_where_no_old_setting_holds_anything() -> None:
    assert old_settings_line({"AVIKALA_MCP_URL": "u", "SLM_OCR_MCP_URL": ""}) is None


def test_an_old_setting_is_named_though_the_command_cannot_start(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("AVIKALA_MCP_WORKSPACE", raising=False)
    monkeypatch.setenv("SLM_OCR_MCP_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("SLM_OCR_MCP_API_KEY", "secret-key")

    with pytest.raises(SystemExit):
        main()

    said = capsys.readouterr()
    assert said.out == ""
    first, second = said.err.splitlines()
    assert first == (
        "avikala-mcp: these settings are no longer read, under their old names: "
        "SLM_OCR_MCP_API_KEY (now AVIKALA_MCP_API_KEY), "
        "SLM_OCR_MCP_WORKSPACE (now AVIKALA_MCP_WORKSPACE)"
    )
    assert second.startswith("avikala-mcp: AVIKALA_MCP_")
