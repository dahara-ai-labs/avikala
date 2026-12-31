"""The language of a document (#388).

A person can name it, before a document is read or after. **It is never handed to
the parse**: the result is what it would be without it, with the same hash and the
same corrections. The check of the script is the pipeline's own
(``language_check``), run over the result that is kept.
"""

from avikala.pipeline.figure_lines import LANGUAGE_CHECK
from avikala.pipeline.language_check import check_language
from avikala.pipeline.languages import language_of
from avikala.result import Result


def with_language(result: Result, code: str | None) -> Result:
    """``result`` with what the pipeline's check says of it in the language
    ``code``, in place of any findings and check of a language that it has; itself
    where none is named."""
    if code is None:
        return result
    found, check = check_language(result.elements, language_of(code))
    others = (one for one in result.findings if one.check != LANGUAGE_CHECK)
    checks = (one for one in result.checks if one.id != LANGUAGE_CHECK)
    return result.model_copy(
        update={"findings": (*others, *found), "checks": (*checks, check)}
    )
