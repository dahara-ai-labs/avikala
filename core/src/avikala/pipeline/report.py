"""The parse report: what a parse used, what it did and how long it took.

No text of the document is in it: it holds counts, times, triage signals, the
configuration without its secrets, and failure messages, which quote nothing of
the document.
"""

import re

from pydantic import BaseModel, ConfigDict, JsonValue

from avikala.pipeline.config import PipelineConfig
from avikala.pipeline.triage import TriageDecision
from avikala.result import Check, Finding


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StageSeconds(_Model):
    """How long each stage took, in seconds.

    A stage's figure is the sum over everything it did, pages and requests
    alike. They run side by side, so the sum of the stages can be more than
    ``total``.
    """

    open: float
    """Checking the document and listing its pages."""

    triage: float
    rasterise: float

    layout: float
    """Layout detection and its post-processing; 0 with a single-stage
    pipeline."""

    crop: float
    """Cutting out what is to be read and preparing it to be sent: the resizing
    and encoding, after the page image's ink is marked. A single-stage pipeline
    cuts nothing out."""

    recognise: float
    """Each recognition from when it was sent, so without the wait for its turn,
    with its retries and the waits between them."""

    assemble: float

    total: float
    """From the start of the parse to its end."""


class PageSignals(_Model):
    """The page-triage decision on a page, and the signals it rests on (C21)."""

    page: int
    decision: TriageDecision
    text_characters: int
    image_coverage: float
    from_image: bool


class RegionFailure(_Model):
    """A region, or a page, that could not be read."""

    element_id: str
    page: int

    message: str
    """It quotes nothing of the document."""

    cut_off: bool
    """Whether the token limit ended the answer."""

    nothing_read: bool = False
    """Whether there is ink of which nothing was read: the recogniser's answer
    was empty, or layout detection found no region on the page."""

    attempts: int
    """How often the request was sent; 0 for a page with no region, of which
    nothing was sent."""


class CarriedHeadings(_Model):
    """A table that goes on from an earlier page, sent to the recogniser with
    that page's headings above it."""

    element_id: str
    page: int

    from_element_id: str
    """Of the table the headings stand on."""

    from_page: int

    used: bool
    """Whether the element's text is that answer, without the headings. If not,
    the answer was not the table under the headings, and the element's text is
    of the table read by itself."""


class ParseReport(_Model):
    package_version: str
    """Of ``avikala``."""

    profile: str
    """The recogniser profile."""

    layout_model_revision: str | None
    """``None`` if the layout model did not run: a single-stage pipeline, or a
    layout detector of the caller's."""

    configuration: dict[str, JsonValue]
    """The pipeline's configuration. The values of the engine's headers are
    masked, and the engine's URL has no user, password or query."""

    seconds: StageSeconds

    pages: int
    """The pages of the document; 0 if it could not be opened."""

    regions: int
    """The regions that became elements. The element of a page on which none was
    found is not one."""

    recognition_requests: int
    """The regions, or whole pages, sent to the recogniser."""

    retries: int
    """The requests sent again, over and above ``recognition_requests``, as the
    answers say: a request cancelled when the parse failed has none counted."""

    pictures_not_read: int = 0
    """The regions of pictures that the recogniser profile does not send: not
    read by choice, and no failure."""

    pictures_not_read_with_print: int = 0
    """How many of those hold print that no other region reads."""

    regions_rescued: int = 0
    """The regions that scored under their threshold and were read all the same,
    for print no other region covered (``layout.rescue``). One whose answer was
    too short to keep is not counted: it is a failure."""

    pictures_read_empty: int = 0
    """The pictures read because they are the page's content whose answer was
    empty, with no print seen on them: no failure, but nothing was had of them."""

    headings_carried: tuple[CarriedHeadings, ...] = ()
    """The tables that were sent with the headings of an earlier page, by page.
    Such a table counts once in ``recognition_requests``, whether or not it was
    sent again."""

    failures: tuple[RegionFailure, ...]
    """In reading order."""

    figure_line_lookalikes: int = 0
    """The places in recognised text that got a space in the Markdown, so that
    they cannot be taken for a figure's line. The elements' text is as read."""

    unseen_characters_shown: int = 0
    """The places in recognised text where a character that is not seen, or a
    reference to one, was written in the Markdown so that it shows. The elements'
    text is as read."""

    findings: tuple[Finding, ...] = ()
    """What the checks of the parse found, in reading order: of tables that may
    have lost a column, and of those that were not looked at for that. They
    change no element, nor the outcome."""

    checks: tuple[Check, ...] = ()
    """The checks that ran, or were to; none of a parse with no result."""

    triage: tuple[PageSignals, ...]
    """One for each page triaged, in page order."""


def described(config: PipelineConfig) -> dict[str, JsonValue]:
    """``config`` as the report holds it, without its secrets."""
    dumped: dict[str, JsonValue] = config.model_dump(mode="json")
    engine = config.engine.model_dump(mode="json")
    engine["base_url"] = _without_secrets(config.engine.base_url)
    dumped["engine"] = engine
    return dumped


def _without_secrets(url: str) -> str:
    """``url`` without a user and password, a query or a fragment."""
    url = re.split(r"[?#]", url, maxsplit=1)[0]
    return re.sub(r"^([A-Za-z][A-Za-z0-9+.-]*://)?[^/]*@", r"\1", url)
