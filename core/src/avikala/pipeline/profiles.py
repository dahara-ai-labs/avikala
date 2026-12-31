"""**Recogniser profiles**: what depends on the recogniser (C23).

A profile holds one prompt per recognition kind, the sampling fields, the crop
geometry, the image encoding, the table format asked for, the token limit and
the pictures the recogniser is not sent.
They ship as TOML files in ``recogniser_profiles/``, each naming the model card
it was written from. Every key is read, and an unknown one is refused (P2).
"""

import math
import tomllib
from collections.abc import Mapping
from importlib import resources
from typing import Literal, Self

from pydantic import Field, ValidationError, model_validator

from avikala.pipeline._model import ConfigModel

_SHIPPED = resources.files("avikala.pipeline") / "recogniser_profiles"


class CropGeometry(ConfigModel):
    """The sizes a recogniser takes an image at."""

    multiple: int = Field(ge=1)
    """Each side is a multiple of this."""

    min_pixels: int = Field(ge=1)
    max_pixels: int = Field(ge=1)

    max_side_ratio: int | None = Field(default=None, ge=2)
    """The most times the longer side of an image may be the shorter one, past
    which the engine refuses it; ``None`` if it refuses none. A thinner crop is
    padded with white before it is resized (``padded``)."""

    @model_validator(mode="after")
    def _limits_in_order(self) -> Self:
        if self.min_pixels > self.max_pixels:
            raise ValueError("min_pixels is more than max_pixels")
        return self

    def padded(self, width: int, height: int) -> tuple[int, int]:
        """The size to widen an image of ``width`` x ``height`` to before it is
        resized: its own, unless it would be sent over ``max_side_ratio``."""
        limit = self.max_side_ratio
        if limit is None:
            return width, height
        sent = self.resized(width, height)
        if max(sent) <= limit * min(sent):
            return width, height
        # To half the limit, so that rounding each side to a multiple stays
        # under the whole of it.
        least = math.ceil(max(width, height) / (limit // 2))
        return max(width, least), max(height, least)

    def resized(self, width: int, height: int) -> tuple[int, int]:
        """The size an image of ``width`` x ``height`` is resized to.

        Each side goes to the nearest multiple. An image then over the maximum is
        scaled down, and one under the minimum up, keeping its shape as nearly
        as multiples allow.
        """
        m = self.multiple
        new = (max(1, round(width / m)) * m, max(1, round(height / m)) * m)
        area = new[0] * new[1]
        if area > self.max_pixels:
            scale = math.sqrt(self.max_pixels / (width * height))
            # The longest a side can be beside one of a single multiple: a strip
            # whose other side was raised to that is over the maximum otherwise.
            longest = self.max_pixels // (m * m) * m
            new = (
                min(longest, max(1, math.floor(width * scale / m)) * m),
                min(longest, max(1, math.floor(height * scale / m)) * m),
            )
        elif area < self.min_pixels:
            scale = math.sqrt(self.min_pixels / (width * height))
            new = (
                math.ceil(width * scale / m) * m,
                math.ceil(height * scale / m) * m,
            )
        return new


class ChatTemplateArguments(ConfigModel):
    """What the engine passes to the recogniser's chat template."""

    enable_thinking: bool


class Sampling(ConfigModel):
    """The sampling fields of a request. One left out is not sent, so the
    engine's own default applies."""

    temperature: float | None = Field(default=None, ge=0)
    top_p: float | None = Field(default=None, gt=0, le=1)
    top_k: int | None = Field(default=None, ge=1)
    min_p: float | None = Field(default=None, ge=0, le=1)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    repetition_penalty: float | None = Field(default=None, gt=0)
    chat_template_kwargs: ChatTemplateArguments | None = None


Picture = Literal["chart", "footer_image", "header_image", "image", "seal"]
"""The layout labels of pictures."""


class Prompts(ConfigModel):
    """One prompt for each recognition kind, under the kind's name."""

    text: str = Field(min_length=1)
    table: str = Field(min_length=1)
    formula: str = Field(min_length=1)
    page: str = Field(min_length=1)


class RecogniserProfile(ConfigModel):
    max_tokens: int = Field(ge=1)
    """The token limit of a response."""

    table_format: Literal["html", "markdown", "otsl"]
    """What the table prompt asks for, and so what a table is that comes back as
    neither. ``otsl`` is a cell-token notation that is turned into HTML
    (``otsl``); a table answer that does not convert is a failed element."""

    image_format: Literal["png", "jpeg"]
    """How a crop is encoded."""

    unread_labels: list[Picture] = Field(default_factory=list[Picture])
    """The layout labels of pictures whose regions are not sent to this
    recogniser: not read by choice. Their elements have no text, as for a label
    mapping with no recognition kind. One that is the page is sent all the same
    (``Pipeline``), and so is a label that is mapped otherwise than the shipped
    table has it."""

    token_probabilities: bool = False
    """Whether a request asks for the probability of each token of the answer,
    by which a part the recogniser was unsure of is told (``unsure_check``). The
    default recogniser's profile alone does: the rule was confirmed for it."""

    reads_whole_pages: bool = True
    """Whether the recogniser has a prompt for a whole page, as a single-stage
    pipeline sends one. One that has none reads a page with its text prompt, so
    no table is marked, and it is for the two-stage shape."""

    geometry: CropGeometry
    sampling: Sampling
    prompts: Prompts


def profile_names() -> list[str]:
    """The names of the profiles that ship with the package."""
    return sorted(
        entry.name.removesuffix(".toml")
        for entry in _SHIPPED.iterdir()
        if entry.name.endswith(".toml")
    )


def parse_profile(keys: Mapping[str, object], name: str) -> RecogniserProfile:
    """The profile in ``keys``, checked. Raises ``ValueError``."""
    try:
        return RecogniserProfile.model_validate(keys)
    except ValidationError as error:
        found = "; ".join(
            f"{'.'.join(map(str, fault['loc']))}: {fault['msg']}"
            for fault in error.errors(include_input=False, include_url=False)
        )
        raise ValueError(f"recogniser profile {name!r}: {found}") from None


def load_profile(name: str) -> RecogniserProfile:
    """The shipped profile ``name``. Raises ``ValueError`` if there is none."""
    names = profile_names()
    if name not in names:
        # The name is not quoted: it is input, as ``ConfigModel`` has it.
        raise ValueError(
            f"no recogniser profile has that name; the profiles are {', '.join(names)}"
        )
    text = (_SHIPPED / f"{name}.toml").read_text(encoding="utf-8")
    return parse_profile(tomllib.loads(text), name)
