# What is used of PDFium's own API: a constant (`__init__.pyi`), and the calls that
# the maker of the app's samples makes.

FPDF_PAGEOBJ_TEXT: int

def FPDFText_LoadStandardFont(  # noqa: N802
    document: object, font: bytes, /
) -> object: ...
def FPDFFont_GetGlyphWidth(  # noqa: N802
    font: object, glyph: int, font_size: float, width: object, /
) -> int: ...
