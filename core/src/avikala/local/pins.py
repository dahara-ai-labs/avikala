"""The files of the local engine, each with the address it is downloaded from and
the size and SHA-256 it must have (C63 and C64 in
``plans/milestone-04-inference-on-modal.md``). Their licences and what they
contain are recorded in ``NOTICE``.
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

    licence: str = ""

    memory_gib: int = 0
    """The least memory a computer must have for the engine to be started."""


@dataclass(frozen=True)
class DecisionModel:
    """The GGUF file of the model that answers a typed question, fetched only
    where it is asked for (``avikala setup --kind``)."""

    served_as: str
    directory: str
    revision: str
    """The commit of the GGUF repository, which the URL names."""

    weights: PinnedFile

    licence: str = ""

    memory_gib: int = 0
    """The least memory a computer must have for the engine to be started."""


@dataclass(frozen=True)
class Pins:
    """What the local engine is made of."""

    engine: PinnedFile
    server: str
    """Where ``llama-server`` is in the engine's archive."""

    recognisers: Mapping[str, Recogniser]
    """By the recogniser profile's name."""

    platform: tuple[str, str] = ("Darwin", "arm64")
    """What ``platform.system()`` and ``platform.machine()`` must say for the
    engine to run."""

    engine_licence: str = "MIT"

    decider: DecisionModel | None = None
    """The model that says what kind a document is."""


ENGINE_BUILD = "b13681"

_GLM_REVISION = "65a42de1148dbed2297e922b5dbc7d9b70c36578"
_PADDLEOCR_VL_REVISION = "160d75aebaf1c56c6bd3b8b195e14d2a2b9b52a2"
_QWEN_REVISION = "8d43d974efc48399cb58957ad49c8b26bf5a109c"
_KEV_REVISION = "f4624b6bb7072f1bab726a622c1cad3f96030b9e"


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
            licence="MIT",
            memory_gib=8,
        ),
        # The publisher's own conversion, at BF16.
        "paddleocr-vl-1.8": Recogniser(
            served_as="PaddlePaddle/PaddleOCR-VL-1.8",
            directory="PaddleOCR-VL-1.8-GGUF",
            revision=_PADDLEOCR_VL_REVISION,
            weights=_weight(
                "PaddlePaddle/PaddleOCR-VL-1.8-GGUF",
                _PADDLEOCR_VL_REVISION,
                "PaddleOCR-VL-1.8-GGUF.gguf",
                935_768_736,
                "01583c92c074f87c87b6b79f40097848fdc79c752eb312dd77dfed4af61414ac",
            ),
            projector=_weight(
                "PaddlePaddle/PaddleOCR-VL-1.8-GGUF",
                _PADDLEOCR_VL_REVISION,
                "PaddleOCR-VL-1.8-GGUF-mmproj.gguf",
                881_770_560,
                "7562bdda11508e21e988791409a01b2e65a7e7dd97d8ecd5baec475ec76ab567",
            ),
            licence="Apache-2.0",
            memory_gib=8,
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
            licence="Apache-2.0",
            memory_gib=24,
        ),
    },
    decider=DecisionModel(
        served_as="jaredpalmer/kev-4b",
        directory="Kev-4B-GGUF",
        revision=_KEV_REVISION,
        weights=_weight(
            "ggml-org/Kev-4B-GGUF",
            _KEV_REVISION,
            "Kev-4B-Q4_K_M.gguf",
            3_033_489_824,
            "33ae6b18926502b2209a1bf7d3b61a350d65938441515c686bb87d226a19eff9",
        ),
        licence="Apache-2.0",
        memory_gib=8,
    ),
)
