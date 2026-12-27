# The calls that the maker of the app's samples makes, and nothing else.

def FPDFText_LoadStandardFont(  # noqa: N802
    document: object, font: bytes, /
) -> object: ...
def FPDFFont_GetGlyphWidth(  # noqa: N802
    font: object, glyph: int, font_size: float, width: object, /
) -> int: ...
