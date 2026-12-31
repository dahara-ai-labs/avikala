"""The **recogniser** an **engine** serves, read through a recogniser profile."""

from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from typing import Protocol

from PIL import Image

from avikala.engine import EngineClient, EngineError
from avikala.pipeline.normalisation import normalise
from avikala.pipeline.otsl import OtslError, otsl_to_html
from avikala.pipeline.profiles import RecogniserProfile
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionFailure,
    RecognitionKind,
    RegionRef,
)
from avikala.result import ElementType, TextFormat

# What asks an engine for the probability of each token. One other token's is
# asked for with it, and not looked at: llama.cpp answers 0 of them with nothing
# at all, and no number with 20 of them (read at b13681).
_ASK_PROBABILITIES = {"logprobs": True, "top_logprobs": 1}
# A refusal can be a passing fault of the engine, so it takes this many in one
# document to leave the question out of its later requests.
_REFUSALS_TAKEN = 2


@dataclass
class Asking:
    """What one document's requests have learned of asking for probabilities."""

    refusals: int = 0
    """The requests the engine refused with the question and answered, at once,
    without it."""

    @property
    def refused(self) -> bool:
        """Whether the engine is taken to refuse the question, which the
        document's later requests then leave out."""
        return self.refusals >= _REFUSALS_TAKEN


ASKING: ContextVar[Asking | None] = ContextVar("avikala_asking", default=None)
"""Of the document that is being read, set by the pipeline for each. With none
set, each request asks."""


def _padded(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """``image`` in the middle of a white one of ``size``."""
    if size == image.size:
        return image
    widened = Image.new("RGB", size, "white")
    widened.paste(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    return widened


class _Resizable(Protocol):
    """``Image.resize`` as far as it is used. Pillow's own type names NumPy's,
    which is unknown where NumPy is not installed."""

    def resize(self, size: tuple[int, int], resample: int) -> Image.Image: ...


def _resized(image: _Resizable, size: tuple[int, int]) -> Image.Image:
    # Bicubic, as the recognisers' own processors resize.
    return image.resize(size, Image.Resampling.BICUBIC)


class EngineRecogniser:
    """Sends each image to the engine of ``client``, as ``profile`` says.

    ``max_tokens``, if given, is the token limit in place of the profile's. The
    client is the caller's to close.
    """

    def __init__(
        self,
        client: EngineClient,
        profile: RecogniserProfile,
        *,
        max_tokens: int | None = None,
    ) -> None:
        self._client = client
        self._profile = profile
        self._sampling = profile.sampling.model_dump(exclude_none=True) | {
            "max_tokens": max_tokens or profile.max_tokens
        }

    def prepare(self, image: Image.Image) -> bytes:
        """``image`` at the profile's size and in its encoding."""
        geometry = self._profile.geometry
        image = _padded(image, geometry.padded(*image.size))
        size = geometry.resized(*image.size)
        encoded = BytesIO()
        # The quality is for JPEG; PNG has none.
        _resized(image, size).save(
            encoded, format=self._profile.image_format, quality=95
        )
        return encoded.getvalue()

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        """``payload`` read as ``kind``; see ``Recogniser.recognise``.

        An engine that will not give token probabilities fails nothing by that
        (``EngineClient.complete``'s ``optional``).
        """
        asking = ASKING.get()
        ask = self._profile.token_probabilities and not (asking and asking.refused)
        try:
            completion = await self._client.complete(
                payload,
                media_type=f"image/{self._profile.image_format}",
                prompt=getattr(self._profile.prompts, kind.value),
                sampling=self._sampling,
                optional=_ASK_PROBABILITIES if ask else None,
            )
        except EngineError as error:
            # Its message quotes neither the request nor the engine's answer.
            return RecognitionFailure(message=str(error), attempts=error.attempts)
        if completion.refused and asking:
            asking.refusals += 1
        if completion.cut_off:
            return RecognitionFailure(
                message="the token limit cut off the recogniser's answer",
                cut_off=True,
                attempts=completion.attempts,
            )
        answer, asked_for = completion.text, self._profile.table_format
        if asked_for == "otsl":
            asked_for = "html"
            if kind is RecognitionKind.TABLE:
                try:
                    answer = otsl_to_html(answer)
                except OtslError as error:
                    return RecognitionFailure(
                        message=f"the recogniser's table cannot be read: {error}",
                        attempts=completion.attempts,
                    )
        text, text_format = normalise(
            answer,
            element_type=element_type,
            kind=kind,
            table_format=TextFormat(asked_for),
        )
        return RecognisedText(
            text=text,
            text_format=text_format,
            attempts=completion.attempts,
            certainty=completion.certainty,
        )
