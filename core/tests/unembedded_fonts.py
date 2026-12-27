"""PDFs that name fonts they do not embed, and what the pipeline makes of them
with and without a system font.

Devanagari text in a font that no system has, ``NoSuchFont``, is drawn by no
system font either: PDFium's fallback for it is a Latin one. So it is missing
from the page image wherever a test runs. Chinese text by a predefined CMap is
drawn where the system has a Chinese font, and nowhere else.

Run as a program, it takes the fonts away from PDFium, which only a process of
its own can do, and writes what ``Document.render`` says is undrawn of the PDF on its
standard input::

    python unembedded_fonts.py EMPTY_DIRECTORY < document.pdf
"""

# pypdfium2 ships no types for its raw bindings, nor for much of its helpers.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false

import ctypes
import json
import sys
from collections.abc import Sequence
from io import BytesIO

import pypdfium2.raw as pdfium_raw

from slm_ocr.pipeline.documents import open_document

HINDI = "\u0928\u092e\u0938\u094d\u0924\u0947"
CHINESE = "\u4e2d\u6587\u6d4b\u8bd5"

# The page, in points.
WIDTH, HEIGHT = 300, 200


def _file(objects: Sequence[bytes]) -> bytes:
    out = BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets: list[int] = []
    for number, content in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + content + b"\nendobj\n")
    table = out.tell()
    size = len(objects) + 1
    out.write(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode())
    out.write(f"trailer\n<< /Size {size} /Root 1 0 R >>\n".encode())
    out.write(f"startxref\n{table}\n%%EOF\n".encode())
    return out.getvalue()


def _stream(dictionary: str, data: bytes) -> bytes:
    head = f"<< {dictionary} /Length {len(data)} >>\nstream\n"
    return head.encode("latin-1") + data + b"\nendstream"


class Pdf:
    """One page of 300 x 200 points, with the fonts its content names."""

    def __init__(self) -> None:
        # The catalogue, the page tree and the page.
        self._objects: list[bytes] = [b""] * 3
        self._fonts: dict[str, int] = {}
        self._images: dict[str, int] = {}
        self._states: dict[str, int] = {}
        self._replacements: dict[str, int] = {}

    def _add(self, content: bytes | str) -> int:
        if isinstance(content, str):
            content = content.encode("latin-1")
        self._objects.append(content)
        return len(self._objects)

    def latin(self, name: str, base: str, subtype: str = "TrueType") -> None:
        """A simple font, ``name`` in the content, of Latin letters."""
        self._fonts[name] = self._add(
            f"<< /Type /Font /Subtype /{subtype} /BaseFont /{base} "
            "/Encoding /WinAnsiEncoding >>"
        )

    def identity(
        self, name: str, characters: str, base: str = "NoSuchFont", *, each: int = 1
    ) -> None:
        """A composite font of the glyph numbers 1 on, which its ``ToUnicode``
        maps to ``characters``, ``each`` of them that many times over. Write
        them with ``codes``."""
        bfchar = "".join(
            f"<{code:04X}> <{f'{ord(character):04X}' * each}>\n"
            for code, character in enumerate(characters, start=1)
        )
        cmap = (
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap "
            "/CMapName /Test def 1 begincodespacerange <0000> <FFFF> "
            f"endcodespacerange {len(characters)} beginbfchar\n{bfchar}"
            "endbfchar endcmap end end"
        )
        to_unicode = self._add(_stream("", cmap.encode("ascii")))
        self._fonts[name] = self._composite(
            base, "Identity-H", "CIDFontType2", "Identity", to_unicode
        )

    def chinese(self, name: str, encoding: str = "UniGB-UCS2-H") -> None:
        """A Chinese font by a predefined CMap. Write its text with ``ucs2``."""
        self._fonts[name] = self._composite(
            "STSong-Light", encoding, "CIDFontType0", "GB1", None
        )

    def picture(self, name: str) -> None:
        """A grey picture of one pixel. Draw it with ``placed``."""
        self._images[name] = self._add(
            _stream(
                "/Type /XObject /Subtype /Image /Width 1 /Height 1 "
                "/ColorSpace /DeviceGray /BitsPerComponent 8",
                b"\x80",
            )
        )

    def stamp(self, name: str, content: str) -> None:
        """A form XObject, ``name``, that the content may draw with ``/name Do``,
        any number of times or not at all. Give the fonts it names first."""
        fonts = " ".join(f"/{font} {n} 0 R" for font, n in self._fonts.items())
        self._images[name] = self._add(
            _stream(
                "/Type /XObject /Subtype /Form "
                f"/BBox [0 0 {WIDTH} {HEIGHT}] /Resources << /Font << {fonts} >> >>",
                content.encode("latin-1"),
            )
        )

    def see_through(self, name: str, opacity: float, blend: str = "Normal") -> None:
        """A graphics state, ``name``, under which paint is this opaque and is
        blended this way with what is under it."""
        self._states[name] = self._add(
            f"<< /Type /ExtGState /ca {opacity} /BM /{blend} >>"
        )

    def replacement(self, name: str, string: str) -> None:
        """Properties, ``name`` in the content, giving ``string`` as the text of
        what is marked with them: ``/Span /name BDC ... EMC``."""
        self._replacements[name] = self._add(f"<< /ActualText ({string}) >>")

    def _composite(
        self,
        base: str,
        encoding: str,
        subtype: str,
        ordering: str,
        to_unicode: int | None,
    ) -> int:
        descriptor = self._add(
            f"<< /Type /FontDescriptor /FontName /{base} /Flags 4 "
            "/FontBBox [0 -200 1000 900] /ItalicAngle 0 /Ascent 880 "
            "/Descent -120 /CapHeight 880 /StemV 80 >>"
        )
        child = self._add(
            f"<< /Type /Font /Subtype /{subtype} /BaseFont /{base} "
            f"/CIDSystemInfo << /Registry (Adobe) /Ordering ({ordering}) "
            f"/Supplement 0 >> /FontDescriptor {descriptor} 0 R /DW 1000 >>"
        )
        mapped = f" /ToUnicode {to_unicode} 0 R" if to_unicode else ""
        return self._add(
            f"<< /Type /Font /Subtype /Type0 /BaseFont /{base} "
            f"/Encoding /{encoding} /DescendantFonts [{child} 0 R]{mapped} >>"
        )

    def page(
        self,
        content: str,
        *,
        rotate: int = 0,
        crop: tuple[int, int, int, int] | None = None,
        form: str | None = None,
        depth: int = 1,
        filtering: str | None = None,
    ) -> bytes:
        """The PDF. ``form``, if given, is the content of a form XObject that
        the page's ``content`` draws with ``/Fm Do``, through ``depth`` forms
        one inside another. ``content`` is already encoded with ``filtering``,
        if that is given."""

        def named(objects: dict[str, int]) -> str:
            return " ".join(f"/{name} {n} 0 R" for name, n in objects.items())

        resources = f"/Font << {named(self._fonts)} >>"
        if self._states:
            resources += f" /ExtGState << {named(self._states)} >>"
        if self._replacements:
            resources += f" /Properties << {named(self._replacements)} >>"
        drawn = dict(self._images)
        if form is not None:
            inside, of = form, resources
            for _ in range(depth):
                number = self._add(
                    _stream(
                        "/Type /XObject /Subtype /Form "
                        f"/BBox [0 0 {WIDTH} {HEIGHT}] /Resources << {of} >>",
                        inside.encode("latin-1"),
                    )
                )
                inside, of = "/Fm Do", f"/XObject << /Fm {number} 0 R >>"
                drawn["Fm"] = number
        if drawn:
            resources += f" /XObject << {named(drawn)} >>"
        encoded = "" if filtering is None else f"/Filter {filtering}"
        stream = self._add(_stream(encoded, content.encode("latin-1")))
        box = "" if crop is None else f"/CropBox [{' '.join(map(str, crop))}] "
        self._objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        self._objects[1] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
        self._objects[2] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
            f"{box}/Rotate {rotate} /Resources << {resources} >> "
            f"/Contents {stream} 0 R >>"
        ).encode("ascii")
        return _file(self._objects)


def placed(name: str, x: float, y: float, width: float, height: float) -> str:
    """The picture ``name``, stretched over this box."""
    return f"q {width} 0 0 {height} {x} {y} cm /{name} Do Q\n"


def codes(characters: str, of: str) -> str:
    """``characters`` as the glyph numbers of a font made by
    ``identity(name, of)``."""
    return "<" + "".join(f"{of.index(c) + 1:04X}" for c in characters) + ">"


def ucs2(characters: str) -> str:
    return "<" + characters.encode("utf-16-be").hex() + ">"


def text(font: str, at: tuple[float, float], string: str, size: int = 20) -> str:
    x, y = at
    return f"BT /{font} {size} Tf 1 0 0 1 {x} {y} Tm {string} Tj ET\n"


def take_away_system_fonts(empty_directory: str) -> None:
    """Start PDFium again with ``empty_directory`` as the only place it looks
    for fonts, as in an image that has none. For a process of its own."""
    pdfium_raw.FPDF_DestroyLibrary()
    paths = (ctypes.c_char_p * 2)(empty_directory.encode(), None)
    config = pdfium_raw.FPDF_LIBRARY_CONFIG(
        version=2,
        m_pUserFontPaths=ctypes.cast(
            paths, ctypes.POINTER(ctypes.POINTER(ctypes.c_char))
        ),
    )
    pdfium_raw.FPDF_InitLibraryWithConfig(config)


def main() -> None:
    take_away_system_fonts(sys.argv[1])
    found = open_document(sys.stdin.buffer.read()).render(1).undrawn
    json.dump(
        None if found is None else {"box": found.box, "characters": found.characters},
        sys.stdout,
    )


if __name__ == "__main__":
    main()
