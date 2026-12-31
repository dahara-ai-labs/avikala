"""The **recogniser** an **engine** serves, read through a recogniser profile."""

import functools
from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from typing import Protocol

from PIL import Image

from avikala.engine import (
    Completion,
    EngineClient,
    EngineError,
    EngineRejectedError,
)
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
# What an engine, or what stands before it, can answer a request it will not serve
# with a field it was not asked for.
_REFUSED = frozenset({400, 403, 404, 422, 500, 501})


@dataclass
class Asking:
    """What one document's requests have learned of asking for probabilities."""

    refused: bool = False
    """Whether the engine refused a request that it answered without the
    question, which the document's later requests then leave out."""


ASKING: ContextVar[Asking | None] = ContextVar("avikala_asking", default=None)
"""Of the document that is being read, set by the pipeline for each. With none
set, each refused request is learned of alone."""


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
        """``payload`` read as ``kind``; see ``Recogniser.recognise``."""
        try:
            completion, refused = await self._complete(payload, kind)
        except EngineError as error:
            # Its message quotes neither the request nor the engine's answer.
            return RecognitionFailure(message=str(error), attempts=error.attempts)
        if completion.cut_off:
            return RecognitionFailure(
                message="the token limit cut off the recogniser's answer",
                cut_off=True,
                attempts=refused + completion.attempts,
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
                        attempts=refused + completion.attempts,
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
            attempts=refused + completion.attempts,
            certainty=completion.certainty,
        )

    async def _complete(
        self, payload: bytes, kind: RecognitionKind
    ) -> tuple[Completion, int]:
        """The engine's answer, and how often the request was sent before the
        one that brought it was built.

        An engine that will not give token probabilities never fails a parse by
        that: what it refuses is sent once more without asking for them. Only if
        that is answered is it taken for a refusal, and no more is asked for this
        document; if it fails too, its error is the request's.
        """
        complete = functools.partial(
            self._client.complete,
            payload,
            media_type=f"image/{self._profile.image_format}",
            prompt=getattr(self._profile.prompts, kind.value),
        )
        asking = ASKING.get()
        if not self._profile.token_probabilities or (asking and asking.refused):
            return await complete(sampling=self._sampling), 0
        try:
            return await complete(sampling=self._sampling | _ASK_PROBABILITIES), 0
        except EngineRejectedError as error:
            if error.status not in _REFUSED or error.engine_died:
                raise
            refused = error.attempts
        try:
            completion = await complete(sampling=self._sampling)
        except EngineError as error:
            error.attempts += refused
            raise
        if asking:
            asking.refused = True
        return completion, refused
