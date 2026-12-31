"""The language of a document (#388).

A person can name it where a document is given, or at the document, also one that
was read before. **It is never handed to the parse**: the result is what it would
be without it, with the same hash and the same corrections. The check of the
script is the pipeline's own (``language_check``), run over the result that is
kept, and what it finds is laid beside what the other checks found.

``python -m avikala_app.language`` reads a result and runs it, in a process of its
own that is ended once it has answered, and counts the letters by script, also
where no language is named: by them the app asks which language a document is in,
and says of a document that is not in Latin letters that no check reads its words.

What is kept: ``language.json``, of a document, the choice made for it;
``facts.json``, of a result, what the process said of it; ``choices.json``, of the
app, the choice last made where documents are given.
"""

import asyncio
import hashlib
import heapq
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

from avikala.pipeline.figure_lines import LANGUAGE_CHECK, LATIN_ONLY, OTHER_SCRIPT
from avikala.pipeline.language_check import LEAST_LETTERS, check_language, letters_of
from avikala.pipeline.languages import LANGUAGES, Language, language_of
from avikala.pipeline.scripts import LATIN
from avikala.result import Check as ResultCheck
from avikala.result import Finding as ResultFinding
from avikala.result import Result
from avikala_app import findings
from avikala_app.content import uncollected
from avikala_app.keep import LANGUAGE
from avikala_app.processes import (
    DocumentProcess,
    DocumentProcessError,
    command_of,
    serve,
)
from avikala_app.shapes import (
    Caution,
    Check,
    Chosen,
    Finding,
    LanguageEntry,
    NamedLanguage,
    Question,
)

COMMAND = command_of("avikala_app.language")

TIME_LIMIT = 30.0
"""The seconds the check may take, the start of its process included."""

CHOICE = LANGUAGE
FACTS = "facts.json"
LAST = "choices.json"
MAX_CHOICE = 4 * 1024
MAX_FACTS = 16 * 1024**2

# The question is asked only where two scripts besides Latin each have this many
# letters in parts that are mostly of them.
_TO_ASK = 40

# Offered ahead of the others that are written in the same letters.
_FIRST = ("hi", "bn")

_HEAD = "Nothing was marked"
_CAUTION = (
    "The checks look for parts not read, at tables, and at the kind of letters if "
    "you named the language. No check reads the words: compare them with the page."
)
_FAILED = "It could not be run."
_CAUTION_WITH_SURE = (
    "The checks look for parts not read, at tables, at what the reader was not "
    "sure of, and at the kind of letters if you named the language. No check reads "
    "the words: compare them with the page."
)
_COUNTING = "Checking the letters…"

WAIT = 1.0
"""So long a document waits for its letters; past it, it is shown without them,
and they follow."""


# --- The choice ---


def code_of(given: str) -> str | None:
    """The code of the language that ``given`` names, ``None`` where it names
    none that is known."""
    try:
        return language_of(given).codes[0]
    except ValueError:
        return None


class Choice(BaseModel):
    """``language.json`` and ``choices.json``. Read leniently: a later app may
    write more, and a language that is not known counts as none."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    version: int = 1
    language: str | None = None
    several: bool = False
    asked: Literal["closed"] | None = None
    """There once the person has said something of it at the document, after
    which it is not asked about."""
    by: Literal["person", "given", "remembered"] = "person"
    """``person``: chosen at the document. ``given``: chosen for it where it was
    given. ``remembered``: the one last chosen, which nobody chose for it."""

    @field_validator("language")
    @classmethod
    def known(cls, value: str | None) -> str | None:
        return None if value is None else code_of(value)

    @property
    def says_something(self) -> bool:
        return self.language is not None or self.several

    def written(self) -> bytes:
        return self.model_dump_json(exclude_none=True).encode()


def choice_of(data: bytes | None) -> Choice | None:
    """The choice in ``data``; ``None`` for none and for what cannot be read."""
    if data is None or len(data) > MAX_CHOICE:
        return None
    try:
        return Choice.model_validate_json(data)
    except ValueError:
        return None


def made_at_the_document(chosen: Chosen) -> Choice:
    """What a person chose at a document; ``ValueError`` for a language that is
    not known."""
    code = None if chosen.language is None else language_of(chosen.language).codes[0]
    return Choice(language=code, several=bool(chosen.several), asked="closed")


def as_given(said: str | None, remembered: bool) -> Choice | None:
    """What the page said of the language of a document as it gave it: a code,
    ``several`` or ``none``; ``None`` where it said nothing."""
    if said is None:
        return None
    by: Literal["given", "remembered"] = "remembered" if remembered else "given"
    if said == "several":
        return Choice(several=True, asked="closed", by=by)
    return Choice(language=code_of(said), by=by)


# --- What can be named ---


def entries() -> list[LanguageEntry]:
    return [
        LanguageEntry(
            code=one.codes[0],
            codes=list(one.codes),
            name=one.name,
            own=list(one.own_names),
            also=list(one.also),
            note=_note(one),
        )
        for one in sorted(LANGUAGES, key=lambda one: one.name)
    ]


def _note(language: Language) -> str | None:
    if language.usable:
        return None
    return (
        f"{language.name} cannot be read well yet. Much of the text will be wrong, "
        "often in other letters, and not all of it will be marked."
    )


def named(choice: Choice | None, *, latin: bool = False) -> NamedLanguage:
    """What the line of a document's language says."""
    if latin:
        return NamedLanguage(latin=True)
    if choice is None or choice.language is None:
        return NamedLanguage(several=True if choice and choice.several else None)
    language = language_of(choice.language)
    return NamedLanguage(
        code=choice.language,
        name=language.name,
        own=next(iter(language.own_names), None),
        note=_note(language),
    )


# --- What the process says of a result ---


class Facts(BaseModel):
    """``facts.json``."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    version: str
    """The app's: another may count or check otherwise, and then this is made
    again."""
    language: str | None = None
    """The code of the language it was made for."""
    findings: list[Finding] = []
    check: Check | None = None
    letters: dict[str, int] = {}
    """By script, over the whole document."""
    parts: dict[str, int] = {}
    """By script, of the parts that are mostly of one, where they are long enough
    to be judged."""


def facts_of(result: Result, code: str | None, version: str) -> Facts:
    letters: Counter[str] = Counter()
    parts: Counter[str] = Counter()
    for element in result.elements:
        of = letters_of(element)
        letters.update(of)
        if of.total() >= LEAST_LETTERS:
            [(script, number)] = of.most_common(1)
            if 2 * number > of.total():
                parts[script] += number
    found: list[Finding] = []
    check = None
    if code is not None:
        said, ran = check_language(result.elements, language_of(code))
        found = findings.placed_findings(said, findings.pages_of(result))
        check = findings.check_of(ran.id, ran.state.value, ran.why)
    return Facts(
        version=version,
        language=code,
        findings=found,
        check=check,
        letters=dict(letters),
        parts=dict(parts),
    )


def failed(code: str | None, version: str) -> Facts:
    """What stands where the process gave no answer: the check did not run."""
    check = None
    if code is not None:
        check = findings.check_of(LANGUAGE_CHECK, "could_not_run", _FAILED)
    return Facts(version=version, language=code, check=check)


class LanguageCheck:
    """Runs the process. One for the app; ``close`` it."""

    def __init__(
        self,
        *,
        version: str,
        command: Sequence[str] = COMMAND,
        time_limit: float = TIME_LIMIT,
        wait: float = WAIT,
        how_sure: bool = False,
        say: Callable[[str], None] = lambda line: None,
    ) -> None:
        self.version = version
        self.wait = wait
        self.how_sure = how_sure
        """Whether the reader asks how sure it was (``findings.asks_how_sure``)."""
        self._say = say
        self._process = DocumentProcess(command, time_limit=time_limit)
        self._one_at_a_time = asyncio.Lock()

    async def close(self) -> None:
        await self._process.close()

    async def run(
        self, result: Path, sha256: str, size: int, code: str | None
    ) -> Facts | None:
        """What it says of the result in the file ``result``, in the language
        ``code``; ``None`` where it gave no answer."""
        asked = {
            "result": str(result),
            "sha256": sha256,
            "size": size,
            "language": code,
            "version": self.version,
        }
        try:
            async with self._one_at_a_time:
                try:
                    said = await self._process.ask(asked, document=str(result))
                finally:
                    await self._process.close()
            if said.data.get("changed"):
                raise ValueError("the result changed")
            return Facts.model_validate_json(json.dumps(said.data["facts"]))
        except (DocumentProcessError, ValueError, KeyError) as error:
            # A pydantic error could quote the document; its type alone.
            why = error if isinstance(error, DocumentProcessError) else None
            happened = str(why) if why else type(error).__name__
            self._say(f"avikala app: the letters were not counted: {happened}")
            return None


def still_counting(checks: Sequence[Mapping[str, object]]) -> bool:
    """Whether checks, as the writers of the files are given them, say that the
    letters are still being counted."""
    return any(one.get("why") == _COUNTING for one in checks)


def pending(code: str | None, version: str) -> Facts:
    """What stands while they are counted: the check has not run yet."""
    check = None
    if code is not None:
        check = findings.check_of(LANGUAGE_CHECK, "could_not_run", _COUNTING)
    return Facts(version=version, language=code, check=check)


# --- What the app says of a document ---


@dataclass(frozen=True)
class Told:
    """A document's marks, with what its language adds."""

    marked: findings.Marked
    code: str | None
    """Of the language the marks were made for."""
    line: NamedLanguage
    asks: Question | None = None
    caution: Caution | None = None
    unsure: str | None = None


def told(
    marked: findings.Marked,
    facts: Facts,
    choice: Choice | None,
    *,
    ran: bool = True,
    counting: bool = False,
    pages: int = 1,
    asked: bool = False,
    again: bool = False,
) -> Told:
    """``marked``, what the other checks found, with what ``facts``, made for the
    language of ``choice``, say. ``ran``: whether the process gave them.
    ``counting``: whether it is still to. ``pages``: how many the document has.
    ``asked``: whether the reader asks how sure it was. ``again``: whether the
    document can be read again."""
    code = facts.language
    latin = choice is not None and choice.by == "remembered" and _all_latin(facts)
    if latin:
        code = None
    if code is not None:
        marked = _with_language(marked, facts)
    line = named(choice, latin=latin)
    unsure = _unsure_head(marked, pages)
    if counting:
        caution = Caution(head=_COUNTING, text="", counting=True)
        marked = _with_how_sure(marked, asked, again, helps=False)
        return Told(marked, code, line, None, caution, unsure)
    asks = None
    open_ = choice is None or (not choice.says_something and choice.asked is None)
    # A result whose parse was given a language is not asked about.
    if open_ and not latin and not _checked_already(marked):
        asks = _question(facts.parts)
    # Several languages: the person has said that it is not simply English.
    other = (code is not None and code != "en") or bool(choice and choice.several)
    total = sum(facts.letters.values())
    mostly = total > 0 and 2 * (total - facts.letters.get(LATIN, 0)) >= total
    caution = None
    # Where the letters could not be counted, nothing more is claimed either.
    if other or mostly or not ran:
        text = _CAUTION_WITH_SURE if _sure_checked(marked) else _CAUTION
        caution = Caution(head=_HEAD, text=text)
    total_other = total - facts.letters.get(LATIN, 0)
    helps = caution is not None or total_other >= LEAST_LETTERS
    marked = _with_how_sure(marked, asked, again, helps=helps)
    return Told(marked, code, line, asks, caution, unsure)


def _sure_checked(marked: findings.Marked) -> bool:
    return any(
        one.id == findings.UNSURE_CHECK and one.state == "done" for one in marked.checks
    )


def _with_how_sure(
    marked: findings.Marked, asked: bool, again: bool, *, helps: bool
) -> findings.Marked:
    """``marked``, with that how sure the reader was is not known, where the
    reader asks it now and this reading does not hold it."""
    if not asked or any(one.id == findings.UNSURE_CHECK for one in marked.checks):
        return marked
    return replace(marked, checks=[*marked.checks, findings.not_asked(again, helps)])


def _unsure_head(marked: findings.Marked, pages: int) -> str | None:
    """What stands as the headline where the reader was not sure of much of a page
    or of the document."""
    mostly = [one for one in marked.findings if one.much]
    if not mostly:
        return None
    numbers = sorted({one.page for one in mostly})
    if any(one.whole_document for one in mostly):
        what = "this document"
    elif pages == 1:
        what = "this page"
    elif len(numbers) == 1:
        what = f"page {numbers[0]}"
    else:
        what = f"{len(numbers)} pages"
    return f"The reader was not sure of much of {what}"


def _all_latin(facts: Facts) -> bool:
    """Whether the check's finding of the whole document is among its own: nearly
    all of it is in Latin letters."""
    return any(
        one.whole_document and one.check == LANGUAGE_CHECK for one in facts.findings
    )


def _checked_already(marked: findings.Marked) -> bool:
    return any(one.id == LANGUAGE_CHECK for one in marked.checks)


def _place(finding: Finding) -> tuple[int, int, int, int, int]:
    """Where a finding stands in reading order: the number that an element's ID
    ends in is its place on its page, as the pipeline gives it."""
    number = (finding.element or "").rpartition("-")[2]
    return (
        finding.page,
        -2 if finding.whole_document else int(number) if number.isdigit() else -1,
        finding.block or 0,
        min(finding.rows or (0,)),
        min(finding.columns or (0,)),
    )


def _with_language(marked: findings.Marked, facts: Facts) -> findings.Marked:
    """``marked`` with the findings and check of ``facts`` in place of any it has
    of a language, so that nothing is marked twice: a part in other letters is not
    also marked as one the reader was not sure of."""
    lettered = {one.element for one in facts.findings if one.element is not None}
    others = [
        one
        for one in marked.findings
        if one.check != LANGUAGE_CHECK
        # One about a page or the document names no element, and stays.
        and not (one.check == findings.UNSURE_CHECK and one.element in lettered)
    ]
    checks = [one for one in marked.checks if one.id != LANGUAGE_CHECK]
    if facts.check is not None:
        checks.append(facts.check)
    merged = list(heapq.merge(others, facts.findings, key=_place))
    return replace(marked, findings=merged, checks=checks)


def _question(parts: dict[str, int]) -> Question | None:
    scripts = sorted(
        (
            script
            for script, number in parts.items()
            if script != LATIN and number >= _TO_ASK
        ),
        key=lambda script: (-parts[script], script),
    )
    if len(scripts) < 2:
        return None
    codes: list[str] = []
    likely: list[str] = []
    for script in scripts:
        of_it = sorted(
            (one for one in LANGUAGES if script in one.scripts),
            key=lambda one: (one.codes[0] not in _FIRST, one.name),
        )
        likely.append(of_it[0].codes[0])
        codes += (one.codes[0] for one in of_it if one.codes[0] not in codes)
    return Question(scripts=scripts, languages=codes, likely=likely)


def as_marked(
    result: Result,
    code: str | None,
    marks: Sequence[Finding],
    checks: Sequence[Check],
) -> Result:
    """``result``, for the writers of the files, with what the app's marks and
    checks say of the language ``code`` in place of any it has of a language, so
    that a file says what the screen does; itself where none is named."""
    if code is None:
        return result
    found = (
        ResultFinding.model_validate(
            {
                "check": LANGUAGE_CHECK,
                "rule": LATIN_ONLY if one.whole_document else OTHER_SCRIPT,
                "kind": one.kind,
                "page": None if one.whole_document else one.page,
                "element": one.element,
                "reason": one.reason,
            },
            strict=False,
        )
        for one in marks
        if one.check == LANGUAGE_CHECK
    )
    ran = (
        ResultCheck.model_validate(
            {"id": one.id, "state": one.state, "why": one.why}, strict=False
        )
        for one in checks
        if one.id == LANGUAGE_CHECK
    )
    lettered = {
        one.element
        for one in marks
        if one.check == LANGUAGE_CHECK and one.element is not None
    }
    others = (
        one
        for one in result.findings
        if one.check != LANGUAGE_CHECK
        and not (one.check == findings.UNSURE_CHECK and one.element in lettered)
    )
    rest = (one for one in result.checks if one.id != LANGUAGE_CHECK)
    return result.model_copy(
        update={"findings": (*others, *found), "checks": (*rest, *ran)}
    )


# --- The process's end ---


def handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """One request of the server's: the facts of one result."""
    with uncollected():
        sha256, size = request["sha256"], request["size"]
        try:
            with Path(request["result"]).open("rb") as file:
                data = file.read(size + 1)
        except OSError:
            return {"changed": True}, b""
        if hashlib.sha256(data).hexdigest() != sha256:
            return {"changed": True}, b""
        result = Result.model_validate_json(data)
        found = facts_of(result, request["language"], request["version"])
        return {"facts": found.model_dump(mode="json", exclude_none=True)}, b""


def main() -> None:
    serve(handle)


if __name__ == "__main__":
    main()
