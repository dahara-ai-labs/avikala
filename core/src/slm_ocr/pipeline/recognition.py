"""**Recognition**: turning the pixels of a region or page into text.

``crop_region`` cuts a region out of its page image. ``Recogniser`` is the
interface the pipeline reads a crop through: it prepares the pixels as a
payload, and recognises from the payload. What comes back is a
``Recognition``: text, or a failure that says why. A failure is never an empty
text.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from PIL import Image, ImageDraw
from pydantic import Field, field_validator

from slm_ocr.pipeline._model import ConfigModel
from slm_ocr.pipeline.profiles import load_profile
from slm_ocr.result import ElementType, TextFormat


class RecognitionKind(StrEnum):
    """What a region or page is to be read as."""

    TEXT = "text"
    TABLE = "table"
    FORMULA = "formula"
    PAGE = "page"
    """A whole page, read by a single-stage recogniser."""


@dataclass(frozen=True)
class RegionRef:
    """Which region a recognition is of. It is never sent to the engine.

    A whole page read by a single-stage recogniser is its page's region 0.
    """

    page: int
    """The page's number, from 1."""

    order: int
    """The region's position in the page's reading order: ``Region.order``."""


def _check_attempts(attempts: int, *, least: int = 1) -> None:
    if attempts < least:
        raise ValueError(f"a recognition needs at least {least} attempts")


@dataclass(frozen=True, kw_only=True)
class RecognisedText:
    """What was read, normalised for the element it becomes."""

    text: str
    text_format: TextFormat | None = None
    """Of a table, a formula or a whole page; ``None`` for plain text."""

    attempts: int
    """How often the request was sent."""

    def __post_init__(self) -> None:
        _check_attempts(self.attempts)


@dataclass(frozen=True, kw_only=True)
class RecognitionFailure:
    """Why a region could not be read."""

    message: str
    """It reaches the result and the logs, so it quotes nothing of the document."""

    cut_off: bool = False
    """Whether the token limit ended the answer before the recogniser had."""

    nothing_read: bool = False
    """Whether there is ink of which nothing was read: the answer was empty, or
    the page image was never sent. Trying again is expected to give the same."""

    attempts: int
    """How often the request was sent; 0 if none was, and only then."""

    def __post_init__(self) -> None:
        if not self.message:
            raise ValueError("a failure needs a message")
        _check_attempts(self.attempts, least=0 if self.nothing_read else 1)


Recognition = RecognisedText | RecognitionFailure


class Recogniser(Protocol):
    """Reads one image, in two steps: ``prepare``, then ``recognise``.

    They are apart so that what waits its turn to be sent is the payload and not
    the pixels, which are many times its size (C29).
    """

    def prepare(self, image: Image.Image) -> bytes:
        """``image`` as ``recognise`` takes it, resized and encoded as it will be
        sent.

        ``image`` is the crop of a region, or a whole page image, in RGB. It
        blocks, so the pipeline calls it in a worker thread, from more than one
        at a time.
        """
        ...

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        """What the image behind ``payload`` holds, read as ``kind``.

        ``payload`` is what ``prepare`` gave for it. The answer is normalised for
        an element of ``element_type``. ``ref`` names the region for the caller's
        own use and is not sent anywhere.

        A request that fails comes back as a ``RecognitionFailure``; any other
        exception is a bug and propagates. Calls run concurrently.
        """
        ...


def crop_region(
    image: Image.Image,
    box: tuple[float, float, float, float],
    *,
    margin: int = 0,
    also: Sequence[tuple[float, float, float, float]] = (),
    apart: Sequence[tuple[float, float, float, float]] = (),
    blank: Sequence[tuple[float, float, float, float]] = (),
) -> Image.Image:
    """The part of ``image`` inside ``box``, with ``margin`` pixels around it, as
    far as the page goes.

    ``box`` is ``(x0, y0, x1, y1)`` in pixels. A pixel it covers in part is
    taken whole. Raises ``ValueError`` if it covers no pixel of the page.

    Where a box of ``also`` sticks out of that, the crop grows to hold it, and
    in the part it grows by, what lies in a box of ``apart`` and in none of
    ``also`` is painted white, as it is read elsewhere. What lies in a box of
    ``blank`` is painted white wherever it is.
    """
    width, height = image.size
    x0, y0 = math.floor(box[0]), math.floor(box[1])
    x1, y1 = math.ceil(box[2]), math.ceil(box[3])
    # Checked before the margin, which would give an inverted box, or one just
    # off the page, some pixels of its own.
    if max(0, x0) >= min(width, x1) or max(0, y0) >= min(height, y1):
        raise ValueError(f"the box {box} covers no pixel of the page")
    shown = (
        max(0, x0 - margin),
        max(0, y0 - margin),
        min(width, x1 + margin),
        min(height, y1 + margin),
    )
    taken = [
        (
            max(0, math.floor(a)),
            max(0, math.floor(b)),
            min(width, math.ceil(c)),
            min(height, math.ceil(d)),
        )
        for a, b, c, d in also
    ]
    boxes = [shown, *taken]
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    if (left, top, right, bottom) == shown and not blank:
        return image.crop(shown)
    crop = image.crop((left, top, right, bottom))
    draw = ImageDraw.Draw(crop)

    def paint(boxes: Sequence[tuple[float, float, float, float]]) -> None:
        for a, b, c, d in boxes:
            x0, y0 = max(left, math.floor(a)), max(top, math.floor(b))
            x1, y1 = min(right, math.ceil(c)), min(bottom, math.ceil(d))
            if x0 < x1 and y0 < y1:
                draw.rectangle(
                    (x0 - left, y0 - top, x1 - left - 1, y1 - top - 1), "white"
                )

    paint(apart)
    # What the box holds and what it took are painted over by nothing of those.
    for box in (*taken, shown):
        crop.paste(image.crop(box), (box[0] - left, box[1] - top))
    paint(blank)
    return crop


class RecognitionConfig(ConfigModel):
    """How regions are cropped and read."""

    profile: str = Field(min_length=1)
    """The name of the recogniser profile. It has no default: a profile is
    tuned for one recogniser."""

    crop_margin: int = Field(default=0, ge=0)
    """Pixels of the page image added around a region's box when it is cropped."""

    max_tokens: int | None = Field(default=None, ge=1)
    """The token limit, if not the profile's."""

    read_pictures: bool = False
    """Whether to send the pictures the profile does not (``unread_labels``). It
    does nothing for a profile that sends them all."""

    @field_validator("profile")
    @classmethod
    def _profile_loads(cls, name: str) -> str:
        load_profile(name)
        return name
