"""The files of the local engine, each with the address it is downloaded from and
the size and SHA-256 it must have (C63 and C64 in
``plans/milestone-04-inference-on-modal.md``). Their licences are recorded in
``NOTICE``.

It is the one table of them: ``just mac-engine`` (``scripts/mac_engine.py``)
downloads and checks what is here, and the app says from it which command starts
an engine and how much that downloads.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class PinnedFile:
    """A file to download, and the size and SHA-256 it must have."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Recogniser:
    """The GGUF files of one recogniser, and the name the engine serves it
    under."""

    served_as: str
    directory: str
    revision: str
    """The commit of the GGUF repository, which both URLs name."""

    weights: PinnedFile
    projector: PinnedFile


@dataclass(frozen=True)
class Pins:
    """What a run downloads."""

    engine: PinnedFile
    server: str
    """Where ``llama-server`` is in the engine's archive."""

    recognisers: Mapping[str, Recogniser]
    """By the recogniser profile's name."""


ENGINE_BUILD = "b13681"

_GLM_REVISION = "65a42de1148dbed2297e922b5dbc7d9b70c36578"
_QWEN_REVISION = "8d43d974efc48399cb58957ad49c8b26bf5a109c"


def _weight(
    repository: str, revision: str, name: str, size: int, sha256: str
) -> PinnedFile:
    url = f"https://huggingface.co/{repository}/resolve/{revision}/{name}"
    return PinnedFile(name, url, size, sha256)


PINS = Pins(
    engine=PinnedFile(
        f"llama-{ENGINE_BUILD}-bin-macos-arm64.tar.gz",
        "https://github.com/ggml-org/llama.cpp/releases/download/"
        f"{ENGINE_BUILD}/llama-{ENGINE_BUILD}-bin-macos-arm64.tar.gz",
        17_906_490,
        "7394369cf68fb72757fe7308c6a0546b1f764e6f152010f68e0888e8ee02f1fd",
    ),
    server=f"llama-{ENGINE_BUILD}/llama-server",
    recognisers={
        "glm-ocr": Recogniser(
            served_as="zai-org/GLM-OCR",
            directory="GLM-OCR-GGUF",
            revision=_GLM_REVISION,
            weights=_weight(
                "ggml-org/GLM-OCR-GGUF",
                _GLM_REVISION,
                "GLM-OCR-f16.gguf",
                1_785_771_648,
                "b06675e983db9593db78603b06f097e48c0cf078b37731c0a09612f4a249cf6f",
            ),
            projector=_weight(
                "ggml-org/GLM-OCR-GGUF",
                _GLM_REVISION,
                "mmproj-GLM-OCR-Q8_0.gguf",
                484_403_648,
                "9c4b58e33e316ed142eb5dcb41abec3844d3e6e5dc361ffb782c3fa9d175141f",
            ),
        ),
        "qwen3.5-4b": Recogniser(
            served_as="Qwen/Qwen3.5-4B",
            directory="Qwen3.5-4B-GGUF",
            revision=_QWEN_REVISION,
            weights=_weight(
                "ggml-org/Qwen3.5-4B-GGUF",
                _QWEN_REVISION,
                "Qwen3.5-4B-BF16.gguf",
                8_424_393_664,
                "23ac53ca9a982b6e5f400a8d0efc97cf70734192e47ecd4babd8e7e0a53ed579",
            ),
            projector=_weight(
                "ggml-org/Qwen3.5-4B-GGUF",
                _QWEN_REVISION,
                "mmproj-Qwen3.5-4B-BF16.gguf",
                675_569_120,
                "aebc8a348f0be53d0eb7efc28fd2a42aa224c800a6c83fc9d42d5b96c7fa47c0",
            ),
        ),
    },
)

DEFAULT_PROFILE = "glm-ocr"
"""The recogniser profile that is read with where none is named."""


def download_size(profile: str) -> int:
    """The bytes a first start of the engine for ``profile`` downloads."""
    recogniser = PINS.recognisers[profile]
    return PINS.engine.size + recogniser.weights.size + recogniser.projector.size
