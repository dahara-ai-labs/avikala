import time

import pytest

from avikala.pipeline.code_language import language_of
from avikala.pipeline.details import count_contents
from avikala.result import Result
from code_samples import CODE, NOT_CODE, NOT_TOLD
from details_support import result_of


@pytest.mark.parametrize(
    ("language", "text"),
    [(language, text) for language, texts in CODE.items() for text in texts],
)
def test_the_language_is_told(language: str, text: str) -> None:
    assert language_of(text) == language


@pytest.mark.parametrize("text", NOT_TOLD + NOT_CODE)
def test_no_name_is_given_where_none_is_certain(text: str) -> None:
    assert language_of(text) is None


def test_a_name_survives_lost_indents() -> None:
    for language, texts in CODE.items():
        for text in texts:
            flat = "\n".join(line.strip() for line in text.split("\n"))

            assert language_of(flat) == language, flat


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("Python", "1 def area(r):\n2     return 3 * r\n3\n4 print(area(2))"),
        ("Go", "12: type Shop struct {\n13:     open bool\n14: }"),
        ("Java", "1List<String> a = names.stream()\n2.co1lect(Co1lectors.toList());"),
        ("SQL", "1 | select name\n2 | FR0M shops\n3 | where open = 1;"),
        ("JSON", "{\u201cname\u201d: \u201dshop'', \u201copen\u201d: 10}"),
        ("CSS", "h1 { text-transform:\nuppercase; 1etter-spacing: 0.1em; }"),
        ("Ruby", "7names = shops.map(&:name).sort"),
        ("YAML", "note: |\n  Two lines of words\n  that are kept as they are."),
        ("C++", "Shop::Shop(int size) : size_(size) {}\nShop::~Shop() {}"),
        ("HTML", '<meta name="theme-color" content="#000000">'),
    ],
)
def test_the_reader_s_slips_and_line_numbers_are_looked_past(
    language: str, text: str
) -> None:
    assert language_of(text) == language


def test_the_language_of_a_code_part_and_of_fenced_blocks_is_said() -> None:
    python, sql = CODE["Python"][0], CODE["SQL"][0]
    one = count_contents(result_of([("code", python), ("code", "x = 1")]))

    assert (one.code_blocks, one.code_language, one.code_languages) == (
        2,
        "Python",
        "Python",
    )
    two = count_contents(result_of([("code", sql), ("code", python)]))
    assert (two.code_language, two.code_languages) == (None, "Python, SQL")
    assert "code_language" not in two.model_dump()


def test_the_name_after_a_fence_is_not_taken_on_trust() -> None:
    page = f"```cobol\n{CODE['SQL'][0]}\n```\n```python\nx = 1\n```"
    data = result_of("x").model_dump(mode="json")
    data["elements"][0] |= {"type": "other", "text": page, "text_format": "markdown"}

    counts = count_contents(Result.model_validate(data, strict=False))

    assert (counts.code_blocks, counts.code_languages) == (2, "SQL")


def test_text_that_is_not_code_has_no_language_field() -> None:
    counts = count_contents(result_of(CODE["Python"][0]))

    assert (counts.code_language, counts.code_languages) == (None, None)


@pytest.mark.parametrize(
    "text",
    ["a(" * 50_000, "x " * 200_000, "<" * 100_000, "{\n" * 30_000, "$" * 100_000],
)
def test_a_long_or_strange_text_takes_little_time(text: str) -> None:
    started = time.process_time()

    language_of(text)

    assert time.process_time() - started < 1
