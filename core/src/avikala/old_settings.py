"""Settings under the project's old name are not read, and a program says so as
it starts, as a setting that is ignored without a word would be taken to hold."""

from collections.abc import Mapping

OLD_PREFIX = "SLM_OCR_"
PREFIX = "AVIKALA_"


def old_settings_line(environ: Mapping[str, str]) -> str | None:
    """One line that names the variables of ``environ`` under the old name and
    what each is now called, or ``None`` if there is none. Only names are in it,
    as a value can be a secret. A variable that is empty counts as not set
    (C30)."""
    found = sorted(
        name for name, value in environ.items() if name.startswith(OLD_PREFIX) and value
    )
    if not found:
        return None
    named = ", ".join(
        f"{name} (now {PREFIX}{name.removeprefix(OLD_PREFIX)})" for name in found
    )
    return f"these settings are no longer read, under their old names: {named}"
