"""The parts of the comparison's two drivers that run without their tools."""

import base64
import importlib.util
import io
from pathlib import Path
from types import ModuleType

import pytest
from PIL import Image

_ENVIRONMENTS = Path(__file__).resolve().parents[1] / "envs"


def _driver(environment: str) -> ModuleType:
    path = _ENVIRONMENTS / environment / "driver.py"
    spec = importlib.util.spec_from_file_location(f"blind_{environment}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _png(width: int, height: int) -> bytes:
    held = io.BytesIO()
    Image.new("RGB", (width, height), "black").save(held, "PNG")
    return held.getvalue()


def test_a_download_that_is_not_the_pinned_file_is_refused() -> None:
    jev = _driver("jev")

    with pytest.raises(jev.PinError, match="SHA-256"):
        jev.checked(b"other", "0" * 64, "a file")


def test_only_a_very_long_picture_is_padded() -> None:
    jev = _driver("jev")
    plain, long = _png(300, 20), _png(1000, 2)

    assert jev.padded(plain) == plain
    assert Image.open(io.BytesIO(jev.padded(long))).size == (1000, 5)


def test_the_request_holds_the_text_and_both_pictures() -> None:
    jev = _driver("jev")

    body = jev.request_body("words", _png(10, 10), _png(12, 12))

    assert body["state"] == "words"
    sizes = [
        Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).size
        for url in body["files"]
    ]
    assert sizes == [(10, 10), (12, 12)]


def test_an_engine_elsewhere_is_not_asked() -> None:
    jev = _driver("jev")

    with pytest.raises(ValueError, match="this machine"):
        jev.ask("http://example.com", "t", _png(1, 1), _png(1, 1))


def test_the_compared_converter_writes_where_the_harness_reads() -> None:
    docling = _driver("docling")

    assert docling.output_base(Path("out"), "a/b.c.pdf") == Path("out/a/b.c")


def test_a_model_that_is_not_the_pinned_one_is_refused(tmp_path: Path) -> None:
    docling = _driver("docling")
    held = tmp_path / "model.onnx"
    held.write_bytes(b"other")
    ocr = {"model.onnx": "0" * 64}

    with pytest.raises(docling.PinError, match=r"model\.onnx"):
        docling.check_files(tmp_path, ocr)
    with pytest.raises(docling.PinError, match=r"missing\.onnx"):
        docling.check_files(tmp_path, {"missing.onnx": "0" * 64})
    with pytest.raises(docling.PinError, match="commit"):
        docling.check_commit(Path("snapshots/abc"), "def")
    docling.check_commit(Path("snapshots/abc"), "abc")
