r"""Formulas in an HTML or Word file of a document (#386).

``inline`` finds the math in a piece of recognised text, and ``parse`` reads its
LaTeX. What is read is set as text with sub- and superscripts where it is as
simple as ``L_0`` or ``10^3`` (``simple``), and else, in HTML, as MathML
(``mathml``). A Word file keeps the rest as LaTeX: Word's own maths is dropped
without a trace by the readers of a Mac, and was not tried in Word.

A formula that looks right and is wrong would be worse than its LaTeX, so
``parse`` knows a short list of LaTeX and gives ``None`` for all else: the file
then shows the LaTeX as it was read. What it reads is checked too: its MathML,
read back, must say what the LaTeX says, each sign at its height, and each
element must have the parts it takes. Dollars are taken as delimiters of math
only where what they hold is surely math, so that no amount of money loses one.
"""

# Greek letters and the signs of maths are meant as written here.
# ruff: noqa: RUF001

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from html import escape
from xml.etree import ElementTree

from avikala.pipeline.normalisation import SPACED_SPAN, TIGHT_SPAN

_MAX_LENGTH = 2_000
_MAX_DEPTH = 20


@dataclass(frozen=True)
class Token:
    kind: str
    """``i`` a letter, ``v`` an upright letter or sign, ``n`` a number, ``o``
    an operator, ``f`` the name of a function, ``t`` words."""
    text: str


@dataclass(frozen=True)
class Space:
    width: float
    """In ems."""


@dataclass(frozen=True)
class Row:
    items: "tuple[Node, ...]"


@dataclass(frozen=True)
class Script:
    base: "Node | None"
    lower: "Node | None"
    upper: "Node | None"


@dataclass(frozen=True)
class Fraction:
    top: "Node"
    bottom: "Node"


@dataclass(frozen=True)
class Root:
    body: "Node"
    degree: "Node | None"


@dataclass(frozen=True)
class Accent:
    mark: str
    body: "Node"


@dataclass(frozen=True)
class Fenced:
    opening: str
    closing: str
    """Either is empty for a fence that is not printed."""
    body: "Node"


@dataclass(frozen=True)
class Big:
    """A sum, product or integral with its limits and what follows it."""

    sign: str
    lower: "Node | None" = None
    upper: "Node | None" = None
    rest: "Node | None" = None


type Node = Token | Space | Row | Script | Fraction | Root | Accent | Fenced | Big


def _names(listed: str) -> dict[str, str]:
    """``name=sign`` pairs, parted by spaces."""
    return dict(pair.split("=", 1) for pair in listed.split())


_SMALL_GREEK = _names(
    "alpha=α beta=β gamma=γ delta=δ epsilon=ϵ varepsilon=ε zeta=ζ eta=η theta=θ "
    "vartheta=ϑ iota=ι kappa=κ lambda=λ mu=μ nu=ν xi=ξ pi=π rho=ρ sigma=σ "
    "varsigma=ς tau=τ upsilon=υ phi=ϕ varphi=φ chi=χ psi=ψ omega=ω"
)
_LARGE_GREEK = _names(
    "Gamma=Γ Delta=Δ Theta=Θ Lambda=Λ Xi=Ξ Pi=Π Sigma=Σ Upsilon=Υ Phi=Φ Psi=Ψ "
    "Omega=Ω infty=∞ partial=∂ nabla=∇ emptyset=∅ hbar=ℏ ell=ℓ angle=∠ "
    "triangle=△ degree=°"
)
_OPERATORS = _names(
    "times=× div=÷ cdot=⋅ pm=± mp=∓ le=≤ leq=≤ ge=≥ geq=≥ ne=≠ neq=≠ approx=≈ "
    "sim=∼ simeq=≃ equiv=≡ cong=≅ propto=∝ to=→ rightarrow=→ leftarrow=← "
    "Rightarrow=⇒ Leftarrow=⇐ leftrightarrow=↔ Leftrightarrow=⇔ mapsto=↦ in=∈ "
    "notin=∉ subset=⊂ subseteq=⊆ supset=⊃ supseteq=⊇ cup=∪ cap=∩ setminus=∖ "
    "forall=∀ exists=∃ neg=¬ land=∧ wedge=∧ lor=∨ vee=∨ ll=≪ gg=≫ circ=∘ ast=∗ "
    "star=⋆ oplus=⊕ otimes=⊗ perp=⊥ parallel=∥ mid=∣ ldots=… dots=… cdots=⋯ "
    "prime=′ langle=⟨ rangle=⟩"
)
_BIG = _names("sum=∑ prod=∏ int=∫ iint=∬ oint=∮ bigcup=⋃ bigcap=⋂")
_ACCENTS = _names(
    "bar=bar overline=bar hat=hat widehat=hat tilde=tilde widetilde=tilde "
    "vec=vec dot=dot ddot=ddot"
)
_FUNCTIONS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "log",
        "ln",
        "lg",
        "exp",
        "max",
        "min",
        "det",
        "gcd",
        "dim",
        "ker",
        "deg",
        "arg",
        "Pr",
        "lim",
    }
)
_SPACES = {",": 0.167, ":": 0.222, ">": 0.222, ";": 0.278, " ": 0.333}
_WIDE_SPACES = {"quad": 1.0, "qquad": 2.0}
_IGNORED = frozenset({"limits", "nolimits", "displaystyle", "textstyle", "!"})
_WORDS = frozenset({"text", "textrm", "mathrm", "operatorname"})
_NOT_WORDS = frozenset("{_^$&#%~")
_LITERAL = _names("%=% $=$ &=& #=# _=_ {={ }=} |=‖")
_FENCES = {
    "(": "(",
    ")": ")",
    "[": "[",
    "]": "]",
    "|": "|",
    ".": "",
    "\\{": "{",
    "\\}": "}",
    "\\|": "‖",
    "\\langle": "⟨",
    "\\rangle": "⟩",
    "\\lfloor": "⌊",
    "\\rfloor": "⌋",
    "\\lceil": "⌈",
    "\\rceil": "⌉",
}
# A character of LaTeX that stands for another sign, and those that stand for
# themselves. Not ``%``, which starts a comment in LaTeX, nor ``&``, ``#``, ``$``.
_SIGNS = {"-": "−", "'": "′", "*": "∗"}
_PLAIN_SIGNS = "+=<>()[]|,.;:!?/"
_UNICODE_SIGNS = frozenset(_OPERATORS.values()) | frozenset("−·≤≥×÷±°")
_UNICODE_LETTERS = frozenset(_SMALL_GREEK.values()) | frozenset(_LARGE_GREEK.values())

# A number keeps the commas that part its groups, of three or, as in a lakh, two.
_TOKEN = re.compile(
    r"\\[A-Za-z]+|\\.|[0-9]+(?:,[0-9]{2,3}(?![0-9]))*(?:\.[0-9]+)?|\s+|.",
    re.DOTALL,
)
# Two letters or numbers with only space between them: LaTeX sets them with
# none, which can join two words or two figures.
_JOINED_BY_LATEX = re.compile(r"[A-Za-z0-9]\s+[A-Za-z0-9]")
# A sign raised or lowered with no braces: the space after it joins nothing.
_BARE_SCRIPT = re.compile(r"[_^]\s*[A-Za-z0-9]")
# A number between two dollars and nothing else: money has its dollar on one side.
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_WORDS_COMMAND = re.compile(rf"\\(?:{'|'.join(sorted(_WORDS))})\s*\{{[^{{}}]*\}}")
_COMMAND = re.compile(r"\\[A-Za-z]+|\\.")


class _UnknownError(Exception):
    """What is not among the LaTeX that is read."""


class _Parser:
    def __init__(self, latex: str) -> None:
        self._tokens = _TOKEN.findall(latex)
        self._at = 0
        self._depth = 0

    def peek(self) -> str | None:
        while self._at < len(self._tokens) and self._tokens[self._at].isspace():
            self._at += 1
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def take(self) -> str:
        sign = self.peek()
        if sign is None:
            raise _UnknownError
        self._at += 1
        return sign

    def row(self, end: str | None) -> Row:
        """The items up to ``end``, which is taken."""
        self._depth += 1
        if self._depth > _MAX_DEPTH:
            raise _UnknownError
        items: list[Node] = []
        while (sign := self.peek()) != end:
            if sign is None or sign in ("}", "\\right"):
                raise _UnknownError
            atom = None if sign in ("_", "^") else self.atom()
            if atom is None and sign not in ("_", "^"):
                continue  # A command that sets nothing.
            item = self.scripts(atom)
            if isinstance(item, Big):
                items.append(replace(item, rest=self.row(end)))
                self._depth -= 1
                return Row(tuple(items))
            items.append(item)
        if end is not None:
            self._at += 1
        self._depth -= 1
        return Row(tuple(items))

    def scripts(self, base: "Node | None") -> "Node":
        """``base`` with the sub- and superscript that follow it."""
        lower: Node | None = None
        upper: Node | None = None
        while (mark := self.peek()) in ("_", "^"):
            self._at += 1
            argument = self.argument()
            if mark == "_" and lower is None:
                lower = argument
            elif mark == "^" and upper is None:
                upper = argument
            else:
                raise _UnknownError
        if lower is None and upper is None:
            if base is None:
                raise _UnknownError
            return base
        if isinstance(base, Big):
            return replace(base, lower=lower, upper=upper)
        if upper == Token("o", "∘") and lower is None:  # ``90^\circ``.
            degrees = Token("o", "°")
            return degrees if base is None else Row((base, degrees))
        return Script(base, lower, upper)

    def argument(self) -> "Node":
        """What a command or a mark takes: a group, or one sign."""
        sign = self.peek()
        if sign is not None and sign[0].isdigit() and len(sign) > 1:
            # Without braces only the first digit is taken.
            self._tokens[self._at : self._at + 1] = _TOKEN.findall(sign[1:])
            return Token("n", sign[0])
        # Commands that take commands, with no braces, nest as groups do.
        self._depth += 1
        if self._depth > _MAX_DEPTH:
            raise _UnknownError
        atom = self.atom()
        self._depth -= 1
        if atom is None or isinstance(atom, Big):
            raise _UnknownError
        return atom

    def atom(self) -> "Node | None":
        sign = self.take()
        if sign == "{":
            return self.row("}")
        if sign.startswith("\\"):
            return self.command(sign[1:])
        if sign[0] in "0123456789":
            return Token("n", sign)
        if (sign.isascii() and sign.isalpha()) or sign in _UNICODE_LETTERS:
            return Token("i", sign)
        if sign in _SIGNS or sign in _PLAIN_SIGNS or sign in _UNICODE_SIGNS:
            return Token("o", _SIGNS.get(sign, sign))
        if sign == "~":
            return Space(_SPACES[" "])
        raise _UnknownError

    def command(self, name: str) -> "Node | None":
        if name in _SMALL_GREEK:
            return Token("i", _SMALL_GREEK[name])
        if name in _LARGE_GREEK:
            return Token("v", _LARGE_GREEK[name])
        if name in _OPERATORS:
            return Token("o", _OPERATORS[name])
        if name in _LITERAL:
            return Token("o", _LITERAL[name])
        if name in _SPACES:
            return Space(_SPACES[name])
        if name in _WIDE_SPACES:
            return Space(_WIDE_SPACES[name])
        if name in _IGNORED:
            return None
        if name in _FUNCTIONS:
            if name == "lim" and self.peek() == "_":
                raise _UnknownError  # Its limit stands under it.
            return Token("f", name)
        if name in _BIG:
            return Big(_BIG[name])
        if name in _ACCENTS:
            return Accent(_ACCENTS[name], self.argument())
        if name in ("frac", "dfrac", "tfrac"):
            top = self.argument()
            return Fraction(top, self.argument())
        if name == "sqrt":
            degree = None
            if self.peek() == "[":
                self._at += 1
                degree = self.row("]")
            return Root(self.argument(), degree)
        if name in _WORDS:
            return Token("t", self.words())
        if name == "left":
            opening = self.fence()
            body = self.row("\\right")
            return Fenced(opening, self.fence(), body)
        raise _UnknownError

    def fence(self) -> str:
        sign = self.take()
        if sign not in _FENCES:
            raise _UnknownError
        return _FENCES[sign]

    def words(self) -> str:
        """The words of ``\\text{…}``, their spaces kept."""
        if self.take() != "{":
            raise _UnknownError
        made: list[str] = []
        while self._at < len(self._tokens):
            sign = self._tokens[self._at]
            self._at += 1
            if sign == "}":
                return "".join(made)
            # Marks of LaTeX's own are not words: as in ``\mathrm{H_2O}``.
            if sign.startswith("\\") or sign in _NOT_WORDS:
                break
            made.append(" " if sign.isspace() else sign)
        raise _UnknownError


def parse(latex: str) -> Node | None:
    """``latex``, without its delimiters, or ``None`` if anything in it is not
    known."""
    latex = latex.strip()
    if not latex or len(latex) > _MAX_LENGTH:
        return None
    bare = _COMMAND.sub(";", _WORDS_COMMAND.sub(";", latex))
    if _JOINED_BY_LATEX.search(_BARE_SCRIPT.sub(";", bare)):
        return None
    try:
        node = _Parser(latex).row(None)
    except _UnknownError:
        return None
    return node if _reads_back(node, latex) else None


# The check that what is set says what was read. It reads the LaTeX for itself,
# as a sequence of signs, each after ``_`` or ``^`` for each time it is lowered
# or raised, and the MathML back into the same.


def _reads_back(node: Node, latex: str) -> bool:
    try:
        element = ElementTree.fromstring(mathml(node, block=False))  # noqa: S314 - ours
        return _from_mathml(element) == _Reader(latex).run(None)
    except (_UnknownError, ElementTree.ParseError):
        return False


# How many parts an element of MathML takes; any number where it is not here.
_PARTS = {
    "msub": 2,
    "msup": 2,
    "munder": 2,
    "mover": 2,
    "mfrac": 2,
    "mroot": 2,
    "msubsup": 3,
    "munderover": 3,
}


def _lowered(signs: list[str]) -> list[str]:
    return [f"_{sign}" for sign in signs]


def _raised(signs: list[str]) -> list[str]:
    return [f"^{sign}" for sign in signs]


def _from_mathml(element: ElementTree.Element) -> list[str]:
    if element.tag in ("mi", "mn", "mo", "mtext"):
        text = element.text or ""
        return [] if text == "\u2061" else [text]
    parts = [_from_mathml(part) for part in element]
    if element.tag in _PARTS and len(parts) != _PARTS[element.tag]:
        raise _UnknownError
    match element.tag:
        case "math" | "mrow":
            return [sign for part in parts for sign in part]
        case "mspace":
            return []
        case "mover" if element.get("accent") == "true":
            mark = next(n for n, s in _ACCENT_SIGNS.items() if s == parts[1][0])
            return [f"{mark}(", *parts[0], ")"]
        case "msub" | "munder":
            return parts[0] + _lowered(parts[1])
        case "msup" | "mover":
            return parts[0] + _raised(parts[1])
        case "msubsup" | "munderover":
            return parts[0] + _lowered(parts[1]) + _raised(parts[2])
        case "mfrac":
            return ["frac(", *parts[0], "|", *parts[1], ")"]
        case "msqrt":
            return ["root[", "](", *(s for part in parts for s in part), ")"]
        case "mroot":
            return ["root[", *parts[1], "](", *parts[0], ")"]
        case _:
            raise _UnknownError


class _Reader:
    """The signs of a formula's LaTeX, apart from the parser."""

    def __init__(self, latex: str) -> None:
        self._tokens: list[str] = _TOKEN.findall(latex)
        self._at = 0
        self._depth = 0

    def peek(self) -> str | None:
        while self._at < len(self._tokens) and self._tokens[self._at].isspace():
            self._at += 1
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def take(self) -> str:
        sign = self.peek()
        if sign is None:
            raise _UnknownError
        self._at += 1
        return sign

    def run(self, end: str | None) -> list[str]:
        made: list[str] = []
        while (sign := self.peek()) != end:
            body = [] if sign in ("_", "^") else self.item()
            lower: list[str] = []
            upper: list[str] = []
            while (mark := self.peek()) in ("_", "^"):
                self._at += 1
                degrees = mark == "^" and self.peek() == "\\circ"
                held = self.one()
                if mark == "_":
                    lower = held
                elif degrees and not lower and self.peek() not in ("_", "^"):
                    body = [*body, "°"]
                else:
                    upper = held
            made += body + _lowered(lower) + _raised(upper)
        if end is not None:
            self._at += 1
        return made

    def one(self) -> list[str]:
        """What a mark or a command takes."""
        sign = self.peek()
        if sign is not None and sign[0].isdigit() and len(sign) > 1:
            self._tokens[self._at : self._at + 1] = [
                sign[0],
                *_TOKEN.findall(sign[1:]),
            ]
        return self.item()

    def item(self) -> list[str]:
        self._depth += 1
        if self._depth > 3 * _MAX_DEPTH:
            raise _UnknownError
        sign = self.take()
        if sign == "{":
            made = self.run("}")
        elif sign.startswith("\\"):
            made = self.command(sign[1:])
        else:
            made = [] if sign == "~" else [_SIGNS.get(sign, sign)]
        self._depth -= 1
        return made

    def command(self, name: str) -> list[str]:
        for table in (_SMALL_GREEK, _LARGE_GREEK, _OPERATORS, _LITERAL, _BIG):
            if name in table:
                return [table[name]]
        if name in _SPACES or name in _WIDE_SPACES or name in _IGNORED:
            return []
        if name in _FUNCTIONS:
            return [name]
        if name in _ACCENTS:
            return [f"{_ACCENTS[name]}(", *self.one(), ")"]
        if name in ("frac", "dfrac", "tfrac"):
            top = self.one()
            return ["frac(", *top, "|", *self.one(), ")"]
        if name == "sqrt":
            degree: list[str] = []
            if self.peek() == "[":
                self._at += 1
                degree = self.run("]")
            return ["root[", *degree, "](", *self.one(), ")"]
        if name in _WORDS and self.take() == "{":
            end = self._tokens.index("}", self._at)
            words = "".join(
                " " if sign.isspace() else sign for sign in self._tokens[self._at : end]
            )
            self._at = end + 1
            return [words]
        if name == "left":
            opening = _FENCES.get(self.take(), "")
            body = self.run("\\right")
            closing = _FENCES.get(self.take(), "")
            return [*filter(None, [opening]), *body, *filter(None, [closing])]
        raise _UnknownError


# Set as text.

type Piece = tuple[str, str | None]
"""Text, and whether it is ``raised``, ``lowered`` or neither."""

# The signs that take a space on each side where they stand between two things.
_BETWEEN = frozenset("+−=<>≤≥≠≈±∓×÷⋅→←⇒⇐↔⇔∼≃≡≅∝∈∉⊂⊆⊃⊇∪∩∖∧∨≪≫↦")


def simple(node: Node) -> list[Piece] | None:
    """``node`` as text with sub- and superscripts, or ``None`` if it needs more
    than that, as a fraction does."""
    pieces: list[Piece] = []
    after_thing = False  # Whether what was last set can have a sign after it.
    for item in _spread(node):
        match item:
            case Token("o", text) if text in _BETWEEN and after_thing:
                pieces.append((f" {text} ", None))
                after_thing = False
            case Token("o", text):
                pieces.append((text, None))
                after_thing = text in ")]}⟩°%′"
            case Token("f", text):
                pieces.append((f"{text} ", None))
                after_thing = False
            case Token(_, text):
                pieces.append((text, None))
                after_thing = True
            case Space(width):
                pieces.append(("\u2009" if width < 0.3 else " ", None))
            case Script(base, lower, upper):
                made = [
                    ("" if part is None else _flat(part), position)
                    for part, position in (
                        (base, None),
                        (lower, "lowered"),
                        (upper, "raised"),
                    )
                ]
                if any(text is None for text, _ in made):
                    return None
                pieces += [(text, position) for text, position in made if text]
                after_thing = True
                if isinstance(base, Token) and base.kind == "f":
                    pieces.append((" ", None))
                    after_thing = False
            case _:
                return None
    return pieces


def _spread(node: Node) -> Iterator[Node]:
    """``node``, or for a group each of its items: braces group, and print
    nothing."""
    if isinstance(node, Row):
        for item in node.items:
            yield from _spread(item)
    else:
        yield node


def _flat(node: Node) -> str | None:
    """``node`` as text with no space in it, as a sub- or superscript; ``None``
    if it is more than signs."""
    made: list[str] = []
    for item in _spread(node):
        if not isinstance(item, Token):
            return None
        made.append(f"{item.text} " if item.kind == "f" else item.text)
    return "".join(made).rstrip()


# MathML.

_ACCENT_SIGNS = {
    "bar": "‾",
    "hat": "^",
    "tilde": "~",
    "vec": "→",
    "dot": "˙",
    "ddot": "¨",
}
_UNDER_AND_OVER = frozenset("∑∏⋃⋂")


def mathml(node: Node, *, block: bool) -> str:
    """``node`` as a ``math`` element of HTML."""
    shown = ' display="block"' if block else ""
    return f"<math{shown}>{_ml(node, block=block)}</math>"


def _ml(node: Node | None, *, block: bool) -> str:
    def of(part: Node | None) -> str:
        return _ml(part, block=block)

    match node:
        case None:
            return "<mrow></mrow>"
        case Token(kind, text):
            text = escape(text)
            if kind == "n":
                return f"<mn>{text}</mn>"
            if kind == "o":
                return f"<mo>{text}</mo>"
            if kind == "t":
                return f"<mtext>{text}</mtext>"
            if kind == "f":  # One element, with what applies it.
                named = f'<mi mathvariant="normal">{text}</mi>'
                return f"<mrow>{named}<mo>\u2061</mo></mrow>"
            upright = ' mathvariant="normal"' if kind == "v" else ""
            return f"<mi{upright}>{text}</mi>"
        case Space(width):
            return f'<mspace width="{width}em"/>'
        case Row(items):
            return f"<mrow>{''.join(map(of, items))}</mrow>"
        case Script(base, None, upper):
            return f"<msup>{of(base)}{of(upper)}</msup>"
        case Script(base, lower, None):
            return f"<msub>{of(base)}{of(lower)}</msub>"
        case Script(base, lower, upper):
            return f"<msubsup>{of(base)}{of(lower)}{of(upper)}</msubsup>"
        case Fraction(top, bottom):
            return f"<mfrac>{of(top)}{of(bottom)}</mfrac>"
        case Root(body, None):
            return f"<msqrt>{of(body)}</msqrt>"
        case Root(body, degree):
            return f"<mroot>{of(body)}{of(degree)}</mroot>"
        case Accent(mark, body):
            stretchy = "true" if mark == "bar" else "false"
            return (
                f'<mover accent="true">{of(body)}'
                f'<mo stretchy="{stretchy}">{_ACCENT_SIGNS[mark]}</mo></mover>'
            )
        case Fenced(opening, closing, body):
            first, last = (
                f'<mo fence="true" stretchy="true">{escape(sign)}</mo>' if sign else ""
                for sign in (opening, closing)
            )
            return f"<mrow>{first}{of(body)}{last}</mrow>"
        case Big(sign, lower, upper, rest):
            return f"<mrow>{_ml_big(sign, lower, upper, block=block)}{of(rest)}</mrow>"


def _ml_big(sign: str, lower: Node | None, upper: Node | None, *, block: bool) -> str:
    symbol = f"<mo>{sign}</mo>"
    stacked = block and sign in _UNDER_AND_OVER
    low, high = (_ml(part, block=block) for part in (lower, upper))
    if lower is not None and upper is not None:
        tag = "munderover" if stacked else "msubsup"
        return f"<{tag}>{symbol}{low}{high}</{tag}>"
    if lower is not None:
        tag = "munder" if stacked else "msub"
        return f"<{tag}>{symbol}{low}</{tag}>"
    if upper is not None:
        tag = "mover" if stacked else "msup"
        return f"<{tag}>{symbol}{high}</{tag}>"
    return symbol


# Math within a text.


@dataclass(frozen=True)
class Words:
    text: str


@dataclass(frozen=True)
class Simple:
    pieces: tuple[Piece, ...]


@dataclass(frozen=True)
class Math:
    node: Node
    latex: str


@dataclass(frozen=True)
class Latex:
    """A formula that is shown as it was read, without its delimiters."""

    text: str


type Segment = Words | Simple | Math | Latex

_SPANS = re.compile(
    rf"""
    (?P<pair>
        \$\$ (?: \\. | [^\\$] )+? \$\$
      | \\\[ (?: (?!\\\[) . )+? \\\]
      | \\\( (?: (?!\\\() . )+? \\\)
    )
    | \\ .  # An escaped character is no delimiter.
    | (?P<dollar> {TIGHT_SPAN} | {SPACED_SPAN} )
    """,
    re.VERBOSE | re.DOTALL,
)


def inline(text: str) -> list[Segment]:
    """``text`` in its words and its formulas, in order."""
    if "$" not in text and "\\(" not in text and "\\[" not in text:
        return [Words(text)]
    made: list[Segment] = []
    done = 0
    for found in _SPANS.finditer(text):
        if found["pair"]:
            latex = found[0][2:-2]
        elif found["dollar"] and _is_math(text, found.start(), found.end()):
            latex = found[0][1:-1]
        else:
            continue
        if found.start() > done:
            made.append(Words(text[done : found.start()]))
        made.append(_formula(latex.strip()))
        done = found.end()
    if done < len(text):
        made.append(Words(text[done:]))
    return made


def _formula(latex: str) -> Segment:
    node = parse(latex)
    if node is None:
        return Latex(latex)
    pieces = simple(node)
    return Math(node, latex) if pieces is None else Simple(tuple(pieces))


def _is_math(text: str, start: int, end: int) -> bool:
    """Whether the dollars at ``start`` and before ``end`` surely hold math."""
    before = text[start - 1] if start else " "
    after = text[end] if end < len(text) else " "
    if before.isalnum() or before in "$\\" or after.isalnum() or after == "$":
        return False
    held = text[start + 1 : end - 1]
    if _NUMBER.fullmatch(held):
        return True
    latex = held.strip()
    # Three letters together outside a command are taken for words.
    bare = _COMMAND.sub(" ", _WORDS_COMMAND.sub(" ", latex))
    if re.search(r"[A-Za-z]{3}", bare):
        return False
    if any(sign in latex for sign in "\\^_"):
        return True
    if len(latex) == 1:
        return latex.isalpha()
    return (
        parse(latex) is not None
        and re.search(r"[A-Za-zα-ω]", latex) is not None
        and re.search(r"[=<>+≤≥≠≈±×]", latex) is not None
        and re.search(r"[A-Za-z]{2}", latex) is None
    )
