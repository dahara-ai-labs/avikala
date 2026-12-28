"""A setting under the project's old name is named as ignored, not read."""

import pytest

from avikala.old_settings import old_settings_line
from avikala.pipeline import cli


def test_each_old_name_is_given_with_the_new_one() -> None:
    line = old_settings_line(
        {
            "SLM_OCR_MAX_PAGES": "3",
            "SLM_OCR_ENGINE_URL": "http://user:secret@host/",
            "AVIKALA_MODEL": "test/recogniser",
            "PATH": "/bin",
        }
    )

    assert line == (
        "these settings are no longer read, under their old names: "
        "SLM_OCR_ENGINE_URL (now AVIKALA_ENGINE_URL), "
        "SLM_OCR_MAX_PAGES (now AVIKALA_MAX_PAGES)"
    )


@pytest.mark.parametrize("environ", [{}, {"AVIKALA_MODEL": "m"}, {"SLM_OCR_MODEL": ""}])
def test_nothing_is_said_where_no_old_setting_holds_anything(
    environ: dict[str, str],
) -> None:
    assert old_settings_line(environ) is None


def test_the_command_says_it_as_it_starts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SLM_OCR_ENGINE_URL", "http://user:secret@host/")

    with pytest.raises(SystemExit):
        cli.main(["--help"])

    said = capsys.readouterr().err
    assert said.count("\n") == 1
    assert said.startswith("avikala: these settings are no longer read")
    assert "AVIKALA_ENGINE_URL" in said
    assert "secret" not in said


def test_the_command_says_it_before_it_opens_the_app(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SLM_OCR_APP_DIR", "/nowhere")

    with pytest.raises(SystemExit):
        cli.main(["app", "--help"])

    assert "SLM_OCR_APP_DIR (now AVIKALA_APP_DIR)" in capsys.readouterr().err
