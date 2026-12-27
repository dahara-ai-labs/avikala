"""What the calls of the app's interface carry, as "The shapes" of the milestone
14 breakdown set them out. The browser ignores a field it does not know, and a
field that does not apply is absent, never null: each is written with
``exclude_none``."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Limits(Shape):
    """The largest of each that the app takes."""

    document_bytes: int
    pages: int
    result_bytes: int


class Engine(Shape):
    state: Literal["ready", "not_answering", "none"]
    host: str
    on_this_computer: bool
    command: str | None = None
    """What starts an engine that the app would find, where there is one."""


class State(Shape):
    """``GET /api/state``."""

    version: str
    limits: Limits
    engine: Engine
