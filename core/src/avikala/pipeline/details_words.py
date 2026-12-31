"""The words by which details are found: month names, labels, and the words that
say a number is no date. Data alone, so that a reader of a language can check it.

Hindi and Bengali: a best list with common spellings, not yet checked by a
reader of either language, and not claimed in ``docs/details.md``. Marathi,
Nepali and Assamese share the scripts, not every word, and are not listed.

Letters that Unicode can write in two ways are written here in parts: a letter
with a dot below (nukta) as the letter and the dot, and the Bengali vowel signs
o and au each as one sign. The text that is searched is brought to the same form.
"""

# By month: the English name and its short forms, then Hindi, then Bengali.
ENGLISH_MONTHS: tuple[tuple[str, ...], ...] = (
    ("january", "jan"),
    ("february", "feb"),
    ("march", "mar"),
    ("april", "apr"),
    ("may",),
    ("june", "jun"),
    ("july", "jul"),
    ("august", "aug"),
    ("september", "sep", "sept"),
    ("october", "oct"),
    ("november", "nov"),
    ("december", "dec"),
)

HINDI_MONTHS: tuple[tuple[str, ...], ...] = (
    ("जनवरी",),
    ("फरवरी", "फ़रवरी"),
    ("मार्च",),
    ("अप्रैल", "अप्रेल"),
    ("मई",),
    ("जून",),
    ("जुलाई",),
    ("अगस्त",),
    ("सितंबर", "सितम्बर"),
    ("अक्टूबर", "अक्तूबर"),
    ("नवंबर", "नवम्बर"),
    ("दिसंबर", "दिसम्बर"),
)

BENGALI_MONTHS: tuple[tuple[str, ...], ...] = (
    ("জানুয়ারি", "জানুয়ারী"),
    ("ফেব্রুয়ারি", "ফেব্রুয়ারী"),
    ("মার্চ",),
    ("এপ্রিল",),
    ("মে",),
    ("জুন",),
    ("জুলাই",),
    ("আগস্ট", "অগাস্ট", "অগস্ট", "আগষ্ট"),
    ("সেপ্টেম্বর",),
    ("অক্টোবর",),
    ("নভেম্বর",),
    ("ডিসেম্বর",),
)

# Endings that Bengali joins to a month's name.
BENGALI_ENDINGS = ("ে", "ের", "এর", "র", "তে")

# Months of other calendars. A date with one is quoted and never converted.
OTHER_CALENDAR_MONTHS = (
    # Bengali.
    "বৈশাখ",
    "জ্যৈষ্ঠ",
    "আষাঢ়",
    "শ্রাবণ",
    "ভাদ্র",
    "আশ্বিন",
    "কার্তিক",
    "অগ্রহায়ণ",
    "পৌষ",
    "মাঘ",
    "ফাল্গুন",
    "চৈত্র",
    # Saka and Vikram, as Hindi writes them.
    "चैत्र",
    "वैशाख",
    "ज्येष्ठ",
    "आषाढ़",
    "श्रावण",
    "भाद्रपद",
    "आश्विन",
    "कार्तिक",
    "अग्रहायण",
    "मार्गशीर्ष",
    "पौष",
    "माघ",
    "फाल्गुन",
)

# What can stand between a year and the rest of its date: a word for the era or
# for a year, ``२६ मार्च सन् १९७१``, ``২৬শে মার্চ, ইং ১৯৭১``.
ERA_WORDS = (
    "सन्",
    "सन",
    "वर्ष",
    "साल",
    "ईसवी",
    "ईस्वी",
    "ई०",
    "ई",
    "সন",
    "সাল",
    "ইং",
    "ইংরেজি",
    "ইংরেজী",
    "খ্রিস্টাব্দ",
    "খ্রিষ্টাব্দ",
    "খ্রীষ্টাব্দ",
    "খ্রীস্টাব্দ",
    "খৃষ্টাব্দ",
)
# And, where the year comes first, the word that joins it to what follows.
YEAR_JOINERS = (
    "সালের",
    "সনের",
    "খ্রিস্টাব্দের",
    "খ্রিষ্টাব্দের",
    "খ্রীষ্টাব্দের",
    "খ্রীস্টাব্দের",
    "খৃষ্টাব্দের",
    "की",
    "के",
)

# What a day's number can carry: 1st, 2nd, 1ला and the like.
DAY_ENDINGS = (
    "st",
    "nd",
    "rd",
    "th",
    "वीं",
    "वां",
    "ला",
    "रा",
    "था",
    "লা",
    "রা",
    "ঠা",
    "ই",
    "শে",
)

# Labels of a date, as they stand before it; those of a birth are apart below.
# First those that name what the date is, so that a date after one is not taken
# for a birth date that stands earlier on the line.
NAMED_DATE_LABELS = (
    "date of issue",
    "issue date",
    "date of invoice",
    "invoice date",
    "bill date",
    "statement date",
    "due date",
    "date of expiry",
    "expiry date",
    "valid from",
    "valid till",
    "valid until",
    "value date",
    "transaction date",
    "txn date",
    "जारी करने की तिथि",
    "जारी करने की तारीख",
    "जारी दिनांक",
    "জারির তারিখ",
    "প্রদানের তারিখ",
    "ইস্যুর তারিখ",
    "ইস্যু তারিখ",
)

# And those that say no more than that a date follows.
DATE_LABELS = (
    *NAMED_DATE_LABELS,
    "dated",
    "date",
    "दिनांक",
    "दिनाँक",
    "तारीख",
    "तिथि",
    "তারিখ",
)

# A label of a birth, as a regular expression read without regard to case. The
# title of a birth certificate or register is none.
BIRTH_LABEL = (
    r"dates?\s+of\s+birth|birth\s*date|birthday|(?<![a-z])d\s?[./\-]?\s?o\s?[./\-]?\s?b(?![a-z])"
    r"|(?<![a-z])born(?![a-z])|(?<![a-z])birth\s*:"
    r"|जन्म(?!\s*(?:-\s*)?(?:प्रमाण|पंजीकरण\s+प्रमाण|(?:एवं|और|व)\s+मृत्यु|मृत्यु))"
    r"|জন্ম(?!\s*(?:-\s*)?(?:সনদ|নিবন্ধন\s+সনদ|(?:ও|এবং)\s+মৃত্যু|মৃত্যু))"
)

# A word before a number that says it is a section: written with points, with a
# short year and no part of it with a nought in front, it is no date.
SECTION_WORDS = (
    "section",
    "sections",
    "sec",
    "clause",
    "clauses",
    "article",
    "articles",
    "para",
    "paragraph",
    "paragraphs",
    "chapter",
    "chapters",
    "schedule",
    "rule",
    "rules",
    "figure",
    "fig",
    "table",
    "धारा",
    "अनुच्छेद",
    "खंड",
    "ধারা",
    "অনুচ্ছেদ",
)

# And one that says it is a version, whose year can be written in full.
VERSION_WORDS = (
    "version",
    "versions",
    "ver",
    "build",
    "release",
    "revision",
    "firmware",
    "software",
    "driver",
    "patch",
)

# A word right after which numbers written as a date, with points or dashes, are
# the number of a paragraph, a figure or a page, whatever their year; ``no.`` and
# ``§`` are two more. Their plurals count too.
REFERENCE_WORDS = (
    "paragraph",
    "section",
    "sec",
    "clause",
    "para",
    "rule",
    "article",
    "annex",
    "item",
    "version",
    "figure",
    "table",
    "chapter",
    "part",
    "appendix",
    "appendices",
    "schedule",
    "exhibit",
    "drawing",
    "plate",
    "equation",
    "page",
    "sheet",
    "step",
    "release",
    "build",
    "firmware",
    "अनुच्छेद",
    "धारा",
    "नियम",
    "खंड",
    "चित्र",
    "सारणी",
    "तालिका",
    "अध्याय",
    "परिशिष्ट",
    "पृष्ठ",
    "অনুচ্ছেদ",
    "ধারা",
    "বিধি",
    "চিত্র",
    "সারণি",
    "সারণী",
    "অধ্যায়",
    "পরিশিষ্ট",
    "পৃষ্ঠা",
)
# Short forms of them, taken only with their point.
SHORT_REFERENCES = (
    "fig",
    "figs",
    "tab",
    "ch",
    "chap",
    "sect",
    "secs",
    "sch",
    "app",
    "appx",
    "eq",
    "eqn",
    "dwg",
    "pg",
    "pp",
    "cl",
    "art",
)

# A word after which a number counts something: it is no day of a list.
COUNTING_WORDS = (
    # A schedule is as often followed by the days that it names.
    *(word for word in REFERENCE_WORDS if word != "schedule"),
    "room",
    "rooms",
    "ward",
    "flat",
    "house",
    "floor",
    "block",
    "sector",
    "plot",
    "door",
    "gate",
    "shop",
    "unit",
    "class",
    "batch",
    "group",
    "counter",
    "seat",
    "bed",
    "cabin",
    "platform",
    "lot",
    "lots",
    "no",
    "nos",
    "form",
    "grade",
    "level",
    "phase",
    "zone",
    "type",
    "sl",
    "sr",
    "serial",
    "ref",
    "volume",
    "vol",
    "rs",
    "invoice",
    "bill",
    "order",
    "receipt",
    "voucher",
    "ticket",
    "token",
    "cheque",
    "chq",
    "policy",
    "case",
    "कमरा",
    "कक्ष",
    "वार्ड",
    "पृष्ठ",
    "मकान",
    "क्रमांक",
    "संख्या",
    "কক্ষ",
    "ওয়ার্ড",
    "পৃষ্ঠা",
    "বাড়ি",
    "ফ্ল্যাট",
    "ক্রমিক",
    "সংখ্যা",
)

# A word that joins the days of a list or the ends of a span.
LINK_WORDS = (
    "and",
    "or",
    "to",
    "till",
    "until",
    "से",
    "और",
    "व",
    "तथा",
    "एवं",
    "या",
    "থেকে",
    "ও",
    "এবং",
    "আর",
    "অথবা",
    "বা",
)

# A word before a number that says it is a part's: it is no date at all.
PART_WORDS = ("part", "parts", "p/n", "sku", "model", "serial", "s/n", "catalogue")

# A word that names a date: after one, a number with a short year and points is a
# date, as ``3.4.26`` alone is more often a version.
NAMING_A_DATE = (
    "date",
    "dated",
    "dt",
    "dtd",
    "दि",
    "दिनांक",
    "दिनाँक",
    "तारीख",
    "তারিখ",
    "তাং",
)

# A word after which a number written with points is a date, though the document
# numbers a section as it begins.
BEFORE_A_DATE = (
    "date",
    "dated",
    "on",
    "from",
    "till",
    "until",
    "by",
    "effective",
    "am",
    "vom",
    "due",
    "dt",
    "dtd",
    "दि",
    "दिनांक",
    "दिनाँक",
    "तारीख",
    "তারিখ",
)

# A word that may be joined to a date, by a dash, a point or nothing, as in
# ``Date-12/03`` and ``dated12/03``.
DATE_WORDS = (
    "dob",
    "d.o.b",
    "d/o/b",
    "d-o-b",
    "date",
    "dated",
    "dt",
    "dtd",
    "on",
    "दिनांक",
    "दिनाँक",
    "तारीख",
    "তারিখ",
    "তাং",
)

# Labels of numbers, as regular expressions read without regard to case. A form
# of Hindi or Bengali writes the Latin short forms in its own letters.
NUMBER_LABELS: dict[str, str] = {
    "gstin": r"gstin(?:\s*/\s*uin)?|gst\s+(?:no|number|identification\s+(?:no|number)"
    r"|reg(?:istration|n)?\.?\s*(?:no|number))|जीएसटीआईएन|জিএসটিআইএন",
    "iban": r"iban|आईबीएएन|আইবিএএন",
    "isbn": r"e-?isbn|isbn(?:-1[03])?|आईएसबीएन|আইএসবিএন",
    "issn": r"[ep]-?issn|issn(?:-l)?|आईएसएसएन|আইএসএসএন",
    "aadhaar": r"uid|aadhaa?r(?:\s+card)?|आधार(?:\s+कार्ड)?|আধার(?:\s+কার্ড)?",
    "pan": r"permanent\s+account\s+number|pan(?:\s+card)?|पैन|প্যান",
    "card": r"(?:credit|debit)\s+card|card|visa|master\s?card|rupay|amex"
    r"|american\s+express|maestro|(?:क्रेडिट\s+|डेबिट\s+)?कार्ड"
    r"|(?:ক্রেডিট\s+|ডেবিট\s+)?কার্ড",
}

# What may stand between such a label and its number.
NUMBER_WORDS = r"no|number|num|संख्या|क्रमांक|नंबर|সংখ্যা|নম্বর|নং"

# A card of these kinds is no payment card.
OTHER_CARDS = (
    r"(?:ration|pan|aadhaa?r|id|identity|sim|sd|memory|graphics|job|health|voter"
    r"|member(?:ship)?|library|gift|store|loyalty|insurance|business|score|time"
    r"|report|smart|labour|आधार|पैन|राशन|पहचान|मतदाता|जॉब|स्वास्थ्य"
    r"|আধার|প্যান|রেশন|পরিচয়|ভোটার|স্বাস্থ্য)\s+$"
)

# What a document says somewhere before an unlabelled number is taken for one.
AADHAAR_MENTIONS = r"aadhaa?r|(?-i:\bUID\b)|uidai|unique\s+identification|आधार|আধার"
PAN_MENTIONS = r"permanent\s+account\s+number|income\s+tax\s+department|(?-i:\bPAN\b)"
CARD_MENTIONS = r"\bcard\b|\bvisa\b|master\s?card|rupay|कार्ड|কার্ড"
