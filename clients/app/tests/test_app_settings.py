"""What the app reads a document with: the settings of `slm-ocr parse`, as flags
and variables, with defaults of the app's own for what need not be said."""

import pytest
from pydantic import SecretStr

from slm_ocr.local import engine as local_engine
from slm_ocr.local import pins
from slm_ocr.pipeline.config import Shape
from slm_ocr.pipeline.settings import SettingsError
from slm_ocr_app.engine import DEFAULT_URL, EngineAddress, read_settings

LOCAL = EngineAddress(DEFAULT_URL)


def test_nothing_said_reads_with_the_local_engine_and_the_default_profile() -> None:
    settings = read_settings(LOCAL, {}, {})

    config = settings.config
    assert config.engine.base_url == "http://127.0.0.1:18080"
    recogniser = pins.PINS.recognisers[local_engine.DEFAULT_PROFILE]
    assert config.engine.model == recogniser.served_as
    assert config.recognition.profile == local_engine.DEFAULT_PROFILE
    assert config.shape is Shape.TWO_STAGE
    # What the local engine takes at once, and time for it to do so.
    assert config.concurrency == 2
    assert config.engine.read_timeout == 1800
    assert config.engine.overall_timeout == 1800
    assert config.documents.max_document_bytes == 100 * 1024**2
    assert config.documents.max_pages == 500
    assert settings.wait_ready is None


def test_an_engine_elsewhere_keeps_the_pipeline_s_own_defaults() -> None:
    address = EngineAddress("https://engine.example", named=True)

    config = read_settings(address, {}, {}).config

    assert config.engine.base_url == "https://engine.example"
    assert config.concurrency == 32
    assert config.engine.read_timeout == 180


def test_a_flag_wins_over_its_variable_and_a_variable_over_the_default() -> None:
    environment = {
        "SLM_OCR_PROFILE": "qwen3.5-4b",
        "SLM_OCR_CONCURRENCY": "7",
        "SLM_OCR_SHAPE": "single-stage",
        "SLM_OCR_WAIT_READY": "30",
    }

    settings = read_settings(LOCAL, environment, {"--concurrency": "3"})

    config = settings.config
    assert config.recognition.profile == "qwen3.5-4b"
    assert config.engine.model == "Qwen/Qwen3.5-4B"
    assert config.concurrency == 3
    assert config.shape is Shape.SINGLE_STAGE
    assert settings.wait_ready == 30


def test_the_headers_are_the_address_s_and_those_of_no_other_variable() -> None:
    address = EngineAddress(
        "http://127.0.0.1:9", headers={"Key": SecretStr("canary")}, named=True
    )

    config = read_settings(
        address, {"SLM_OCR_ENGINE_HEADERS": "Other: x", "SLM_OCR_REPORT": "nope"}, {}
    ).config

    assert {
        name: value.get_secret_value() for name, value in config.engine.headers.items()
    } == {"Key": "canary"}
    assert "canary" not in repr(config)


@pytest.mark.parametrize(
    ("environment", "flags", "said"),
    [
        ({"SLM_OCR_CONCURRENCY": "many"}, {}, "SLM_OCR_CONCURRENCY"),
        ({}, {"--profile": "no-such"}, "--model"),
        ({}, {"--dpi": "-1"}, "--dpi"),
    ],
    ids=["not a number", "a profile with no model of its own", "not allowed"],
)
def test_a_wrong_setting_is_said_by_its_name(
    environment: dict[str, str], flags: dict[str, str], said: str
) -> None:
    with pytest.raises(SettingsError, match=said):
        read_settings(LOCAL, environment, flags)
