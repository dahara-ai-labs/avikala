"""The languages a person can name for a document (#265), in one table: English,
the 22 languages of the Eighth Schedule of the Constitution of India and
Kokborok, each with the scripts it is written in.

Naming a language chooses no recogniser. It lets a part that came back in
another script be said to be doubtful (``language_check``).
"""

import unicodedata
from dataclasses import dataclass

from avikala.pipeline.scripts import LATIN


@dataclass(frozen=True, kw_only=True)
class Language:
    name: str
    """In English."""

    codes: tuple[str, ...]
    """ISO 639-1 where it has one, then 639-3."""

    own_names: tuple[str, ...]
    """What it calls itself."""

    scripts: tuple[str, ...]
    """The scripts it is written in, of ``scripts.SCRIPTS``. Latin letters in a
    part are taken in any language; they are listed for a language that whole
    documents are written in with them, which is then not told of them."""

    also: tuple[str, ...] = ()
    """Other English names."""

    usable: bool = True
    """``False`` where the documentation says that documents in it are not usable
    yet with the default recogniser (``docs/pipeline.md``)."""


_DEVANAGARI = ("Devanagari",)

LANGUAGES = (
    Language(
        name="Assamese",
        codes=("as", "asm"),
        own_names=("অসমীয়া",),
        scripts=("Bengali",),
    ),
    Language(
        name="Bengali",
        codes=("bn", "ben"),
        own_names=("বাংলা",),
        scripts=("Bengali",),
        also=("Bangla",),
    ),
    Language(
        name="Bodo", codes=("brx",), own_names=("बड़ो", "बर'"), scripts=_DEVANAGARI
    ),
    Language(
        name="Dogri",
        codes=("doi",),
        own_names=("डोगरी",),
        scripts=_DEVANAGARI,
    ),
    Language(
        name="English",
        codes=("en", "eng"),
        own_names=(),
        scripts=(LATIN,),
    ),
    Language(
        name="Gujarati",
        codes=("gu", "guj"),
        own_names=("ગુજરાતી",),
        scripts=("Gujarati",),
        usable=False,
    ),
    Language(
        name="Hindi",
        codes=("hi", "hin"),
        own_names=("हिन्दी", "हिंदी"),
        scripts=_DEVANAGARI,
    ),
    Language(
        name="Kannada",
        codes=("kn", "kan"),
        own_names=("ಕನ್ನಡ",),
        scripts=("Kannada",),
        usable=False,
    ),
    Language(
        name="Kashmiri",
        codes=("ks", "kas"),
        own_names=("کٲشُر", "कॉशुर"),
        scripts=("Arabic", "Devanagari"),
    ),
    # The names as Glottolog (kokb1239) and Wikipedia give them.
    Language(
        name="Kokborok",
        codes=("trp",),
        own_names=("ককবরক",),
        scripts=("Bengali", LATIN),
        also=("Kok Borok", "Tripuri", "Tiprakok"),
    ),
    Language(
        name="Konkani",
        codes=("kok",),
        own_names=("कोंकणी",),
        scripts=("Devanagari", "Kannada", "Malayalam", LATIN),
    ),
    Language(
        name="Maithili", codes=("mai",), own_names=("मैथिली",), scripts=_DEVANAGARI
    ),
    Language(
        name="Malayalam",
        codes=("ml", "mal"),
        own_names=("മലയാളം",),
        scripts=("Malayalam",),
    ),
    Language(
        name="Manipuri",
        codes=("mni",),
        own_names=("ꯃꯤꯇꯩꯂꯣꯟ", "মণিপুরী"),
        scripts=("Meitei Mayek", "Bengali"),
        also=("Meitei", "Meiteilon"),
        usable=False,
    ),
    Language(
        name="Marathi", codes=("mr", "mar"), own_names=("मराठी",), scripts=_DEVANAGARI
    ),
    Language(
        name="Nepali", codes=("ne", "nep"), own_names=("नेपाली",), scripts=_DEVANAGARI
    ),
    Language(
        name="Odia",
        codes=("or", "ori", "ory"),
        own_names=("ଓଡ଼ିଆ",),
        scripts=("Odia",),
        also=("Oriya",),
        usable=False,
    ),
    Language(
        name="Punjabi",
        codes=("pa", "pan"),
        own_names=("ਪੰਜਾਬੀ", "پنجابی"),
        scripts=("Gurmukhi", "Arabic"),
        also=("Panjabi",),
        usable=False,
    ),
    Language(
        name="Sanskrit",
        codes=("sa", "san"),
        own_names=("संस्कृतम्", "संस्कृत"),
        scripts=_DEVANAGARI,
    ),
    Language(
        name="Santali",
        codes=("sat",),
        own_names=("ᱥᱟᱱᱛᱟᱲᱤ",),
        scripts=("Ol Chiki", LATIN),
        usable=False,
    ),
    Language(
        name="Sindhi",
        codes=("sd", "snd"),
        own_names=("سنڌي", "सिन्धी", "सिंधी"),
        scripts=("Arabic", "Devanagari"),
    ),
    Language(
        name="Tamil", codes=("ta", "tam"), own_names=("தமிழ்",), scripts=("Tamil",)
    ),
    Language(
        name="Telugu", codes=("te", "tel"), own_names=("తెలుగు",), scripts=("Telugu",)
    ),
    Language(
        name="Urdu", codes=("ur", "urd"), own_names=("اردو",), scripts=("Arabic",)
    ),
)


def _key(name: str) -> str:
    """``name`` as it is looked up: letter case, the way a letter with a mark is
    written and the joiners make no difference."""
    joined = name.replace("\u200c", "").replace("\u200d", "")
    return unicodedata.normalize("NFC", joined.strip()).casefold()


_BY_KEY = {
    _key(given): language
    for language in LANGUAGES
    for given in (language.name, *language.codes, *language.own_names, *language.also)
}


def names_of_languages() -> str:
    """The English names, in a list."""
    return ", ".join(sorted(language.name for language in LANGUAGES))


def language_of(given: str) -> Language:
    """The language that ``given`` names, by its English name, own name or ISO
    code; ``ValueError``, which does not quote it, for any other."""
    if language := _BY_KEY.get(_key(given)):
        return language
    raise ValueError(
        "not a language that can be named. Give the English name, the language's "
        f"own name or its ISO 639 code, of one of: {names_of_languages()}"
    )


def not_usable_note(language: Language) -> str | None:
    """What to tell a person who names ``language``, if documents in it are not
    usable yet; ``None`` for any other."""
    if language.usable:
        return None
    return (
        f"documents in {language.name} are not usable yet with the default "
        "recogniser: the text can be wrong, and not all of that is marked "
        "(docs/pipeline.md, Languages)"
    )
