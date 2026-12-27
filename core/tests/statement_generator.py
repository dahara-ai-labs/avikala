"""Made-up statements in many layouts and number formats, sound and with a planted
fault, for measuring the statement check.

A statement is first a ledger: each account's lines and printed balances. It is
then written out as a recogniser would give it. A fault changes one figure or one
line of the ledger, or the column an amount is written in, and whether sums can
show it is worked out from the ledger alone, not from the check's rules.
"""

import copy
import random
from dataclasses import dataclass, field
from decimal import Decimal

from slm_ocr.result import Result
from statement_support import Block, result

CENT = Decimal("0.01")

KINDS = (
    "wrong_digit",
    "lost_line",
    "double_line",
    "swapped_columns",
    "lost_sign",
    "wrong_closing",
)


@dataclass(frozen=True)
class Locale:
    sign: str
    group: str
    point: str
    headings: tuple[str, str, str, str, str, str]
    """Date, description, money out, money in, amount, balance."""

    opening: str
    closing: str
    brought: str
    carried: str
    total: str
    total_out: str
    total_in: str
    date: str
    account: str
    number: str
    words: tuple[str, ...]


LOCALES = {
    "GB": Locale(
        "£",
        ",",
        ".",
        ("Date", "Details", "Paid out", "Paid in", "Amount", "Balance"),
        "Opening balance",
        "Closing balance",
        "Balance brought forward",
        "Balance carried forward",
        "Totals",
        "Total paid out",
        "Total paid in",
        "{day:02d} Mar",
        "Statement of account",
        "Account number:",
        ("Ostrander Bakery", "Harbour dues", "Wages", "Market takings", "Total Fuel"),
    ),
    "US": Locale(
        "$",
        ",",
        ".",
        ("Date", "Description", "Withdrawals", "Deposits", "Amount", "Balance"),
        "Beginning balance",
        "Ending balance",
        "Balance brought forward",
        "Balance carried forward",
        "Totals",
        "Total withdrawals",
        "Total deposits",
        "03/{day:02d}",
        "Checking account statement",
        "Account number:",
        ("Payroll", "Cedar Utilities", "Check 1042", "Mobile deposit", "Card purchase"),
    ),
    "DE": Locale(
        "€",
        ".",
        ",",
        ("Datum", "Verwendungszweck", "Soll", "Haben", "Betrag", "Saldo"),
        "Alter Kontostand",
        "Neuer Kontostand",
        "Übertrag",
        "Übertrag",
        "Summe",
        "Summe Ausgänge",
        "Summe Eingänge",
        "{day:02d}.03.",
        "Kontoauszug",
        "Kontonummer",
        ("Miete", "Stadtwerke", "Gehalt", "Überweisung Brandt", "Kartenzahlung"),
    ),
    "FR": Locale(
        "€",
        "\u00a0",
        ",",
        ("Date", "Libellé", "Débit", "Crédit", "Montant", "Solde"),
        "Solde précédent",
        "Nouveau solde",
        "Report",
        "À reporter",
        "Total des mouvements",
        "Total des débits",
        "Total des crédits",
        "{day:02d}/03",
        "Relevé de compte",
        "Numéro de compte :",
        ("Loyer", "Virement reçu", "Prélèvement eau", "Carte Lambert", "Chèque"),
    ),
    "IN": Locale(
        "₹",
        ",",
        ".",
        (
            "Txn Date",
            "Narration",
            "Withdrawal Amt.",
            "Deposit Amt.",
            "Amount",
            "Balance",
        ),
        "Opening balance",
        "Closing balance",
        "Balance brought forward",
        "Balance carried forward",
        "Total",
        "Total withdrawals",
        "Total deposits",
        "{day:02d}/03/2031",
        "Account statement",
        "A/c No:",
        ("UPI Sharma Stores", "NEFT salary", "EMI", "ATM cash", "IMPS Rao"),
    ),
}


def amount(value: Decimal, locale: str, *, sign: bool) -> str:
    """``abs(value)`` as the locale writes it."""
    style = LOCALES[locale]
    whole, _, cents = f"{abs(value):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    size = 2 if locale == "IN" else 3
    groups = [tail]
    while head:
        groups.insert(0, head[-size:])
        head = head[:-size]
    written = style.group.join(groups) + style.point + cents
    if not sign:
        return written
    if locale in ("DE", "FR"):
        return f"{written} {style.sign}"
    return f"{style.sign}{written}"


@dataclass
class Line:
    day: int
    what: str
    value: Decimal
    """Money in, or below zero for money out."""

    balance: Decimal | None = None
    column: int | None = None
    """Set by a fault: the amount written on this side whatever its sign."""

    written: Decimal | None = None
    """Set by a fault of the sign: what a signed column shows."""


@dataclass
class Account:
    number: str
    opening: Decimal
    closing: Decimal
    lines: list[Line] = field(default_factory=list[Line])


@dataclass(frozen=True)
class Layout:
    locale: str
    card: bool
    columns: str
    """``two``, ``signed``, ``marked`` (a CR or DR column) or ``suffix``."""

    balances: str
    """``every``, ``some`` or ``none``."""

    newest_first: bool
    pages: int
    carried: bool
    repeated_headings: bool
    opening_at: str
    """``row``, ``text``, ``box`` or ``nowhere``."""

    closing_at: str
    totals_at: str
    sign: bool
    negative: str
    """``minus``, ``brackets``, ``trailing`` or ``marks``."""


@dataclass
class Statement:
    layout: Layout
    accounts: list[Account]
    printed_closing: list[Decimal]
    printed_totals: list[tuple[Decimal, Decimal] | None]


@dataclass(frozen=True)
class Case:
    name: str
    result: Result
    fault: str | None
    places: frozenset[tuple[str, int | None]]
    """The elements, with a row of a table, where the fault is."""


def _money(rng: random.Random, locale: str) -> Decimal:
    top = 9_000_000 if locale == "IN" else 250_000
    return Decimal(rng.randint(101, top)) * CENT


def make(seed: int) -> Statement:
    rng = random.Random(seed)  # noqa: S311
    locale = list(LOCALES)[seed % len(LOCALES)]
    card = rng.random() < 0.15
    balances = "none" if card else rng.choice(["every", "every", "every", "some"])
    columns = "suffix" if card else rng.choice(["two", "two", "signed", "marked"])
    opening_at = rng.choice(["row", "row", "text", "box", "nowhere"])
    closing_at = rng.choice(["row", "text", "box", "nowhere"])
    if card:
        opening_at, closing_at = rng.choice([("text", "text"), ("box", "box")])
    negative = rng.choice(["minus", "brackets", "trailing", "marks"])
    if locale == "IN":
        negative = "marks"
    layout = Layout(
        locale=locale,
        card=card,
        columns=columns,
        balances=balances,
        newest_first=rng.random() < 0.3,
        pages=rng.choice([1, 1, 2, 3]),
        carried=rng.random() < 0.5,
        repeated_headings=rng.random() < 0.7,
        opening_at=opening_at,
        closing_at=closing_at,
        totals_at=rng.choice(["row", "text", "nowhere", "nowhere"]),
        sign=rng.random() < 0.5,
        negative=negative,
    )
    accounts: list[Account] = []
    for number in range(2 if rng.random() < 0.12 and not card else 1):
        opening = _money(rng, locale)
        if rng.random() < 0.2:
            opening = -opening
        held = opening
        lines: list[Line] = []
        day = 1
        for _ in range(rng.randint(5, 16)):
            day = min(day + rng.choice([0, 1, 2, 3]), 28)
            value = _money(rng, locale)
            if rng.random() < (0.75 if card else 0.6):
                value = -value
            held += value
            lines.append(Line(day, rng.choice(LOCALES[locale].words), value))
        running = opening
        for position, line in enumerate(lines):
            running += line.value
            last_of_day = (
                position + 1 == len(lines) or lines[position + 1].day != line.day
            )
            if balances == "every" or (balances == "some" and last_of_day):
                line.balance = running
        account = Account(f"{40 + number}{seed:06d}", opening, held, lines)
        accounts.append(account)
    return Statement(
        layout,
        accounts,
        [account.closing for account in accounts],
        [
            (
                -sum((ln.value for ln in a.lines if ln.value < 0), Decimal(0)),
                sum((ln.value for ln in a.lines if ln.value > 0), Decimal(0)),
            )
            for a in accounts
        ],
    )


def _balance(value: Decimal, layout: Layout) -> str:
    """A balance, ``value`` being what the holder has."""
    locale = layout.locale
    shown = -value if layout.card else value
    if layout.card:
        written = amount(shown, locale, sign=layout.sign)
        return f"{written} CR" if shown < 0 else written
    if locale == "IN":
        return (
            f"{amount(value, locale, sign=layout.sign)} {'Dr' if value < 0 else 'Cr'}"
        )
    if locale == "DE" and layout.negative == "marks":
        return f"{amount(value, locale, sign=layout.sign)} {'S' if value < 0 else 'H'}"
    written = amount(value, locale, sign=layout.sign)
    if value >= 0:
        return written
    return {
        "minus": f"-{written}",
        "brackets": f"({written})",
        "trailing": f"{written}-",
        "marks": f"{written} OD",
    }[layout.negative]


def _cells(line: Line, layout: Layout) -> list[str]:
    """The amount's cells of a line."""
    locale = layout.locale
    written = amount(line.value, locale, sign=layout.sign)
    if layout.columns == "two":
        side = line.column if line.column is not None else int(line.value > 0)
        return ["", written] if side else [written, ""]
    value = line.written if line.written is not None else line.value
    if layout.columns == "marked":
        return [written, "CR" if value > 0 else "DR"]
    if layout.columns == "suffix":
        return [f"{written} CR" if value > 0 else written]
    if value >= 0:
        return [written]
    return [
        {
            "brackets": f"({written})",
            "trailing": f"{written}-",
        }.get(layout.negative, f"-{written}")
    ]


def _headings(layout: Layout) -> list[str]:
    date, what, out, into, single, balance = LOCALES[layout.locale].headings
    middle = {
        "two": [out, into],
        "signed": [single],
        "marked": [single, "Dr/Cr"],
        "suffix": [single],
    }[layout.columns]
    last = [] if layout.balances == "none" else [balance]
    return [date, what, *middle, *last]


def _chunks(lines: list[Line], pages: int) -> list[list[Line]]:
    size = max(-(-len(lines) // pages), 2)
    return [lines[at : at + size] for at in range(0, len(lines), size)]


Rows = list[tuple[list[str], object]]
"""Each row's cells, and what of the ledger it shows."""


def write(
    statement: Statement,
) -> tuple[list[Block], list[tuple[int, int | None, object]]]:
    """The blocks of a statement, and for each thing shown its block and row."""
    layout = statement.layout
    style = LOCALES[layout.locale]
    blocks: list[Block] = []
    shown: list[tuple[int, int | None, object]] = []
    page = 1

    def say(words: str, what: object = None) -> None:
        if what is not None:
            shown.append((len(blocks), None, what))
        blocks.append(("paragraph", words, page))

    def show(rows: Rows) -> None:
        for number, (_, what) in enumerate(rows, start=1):
            if what is not None:
                shown.append((len(blocks), number, what))
        body = "".join(
            "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"
            for cells, _ in rows
        )
        blocks.append(("table", f"<table>{body}</table>", page))

    for index, account in enumerate(statement.accounts):
        if index:
            page += 1
        if layout.card:
            say(f"Credit card statement. Card ending {account.number}")
        else:
            say(f"{style.account}\n{style.number} {account.number}")
        closing = statement.printed_closing[index]
        opening_text = _balance(account.opening, layout)
        closing_text = _balance(closing, layout)
        totals = (
            statement.printed_totals[index] if layout.totals_at != "nowhere" else None
        )
        boxed: list[tuple[str, str, object]] = []
        if layout.opening_at == "box":
            boxed.append((style.opening, opening_text, ("opening", index)))
        if layout.closing_at == "box":
            boxed.append((style.closing, closing_text, ("closing", index)))
        if boxed:
            show([([label, value], what) for label, value, what in boxed])
        if layout.opening_at == "text":
            say(f"{style.opening}: {opening_text}", ("opening", index))
        headings = _headings(layout)
        width = len(headings)
        lines = account.lines[::-1] if layout.newest_first else account.lines
        chunks = _chunks(lines, layout.pages)

        def balance_row(label: str, value: str, width: int = width) -> list[str]:
            if layout.balances == "none":
                return ["", label, value] + [""] * (width - 3)
            return ["", label, *[""] * (width - 3), value]

        for at, chunk in enumerate(chunks):
            if at:
                page += 1
            rows: Rows = []
            if not at or layout.repeated_headings:
                rows.append((headings, None))
            first = not at
            last = at + 1 == len(chunks)
            # The row the page starts with, and the one it ends with.
            top: tuple[str, str, object] | None = None
            bottom: tuple[str, str, object] | None = None
            if layout.newest_first:
                if first and layout.closing_at == "row":
                    top = (style.closing, closing_text, ("closing", index))
                if last and layout.opening_at == "row":
                    bottom = (style.opening, opening_text, ("opening", index))
            else:
                if first and layout.opening_at == "row":
                    top = (style.opening, opening_text, ("opening", index))
                if last and layout.closing_at == "row":
                    bottom = (style.closing, closing_text, ("closing", index))
            if layout.carried and layout.balances != "none" and len(chunks) > 1:
                end = chunk[-1] if not layout.newest_first else chunks[at][-1]
                if not last and end.balance is not None and not layout.newest_first:
                    bottom = (
                        style.carried,
                        _balance(end.balance, layout),
                        ("carried", index, at),
                    )
                before = chunks[at - 1][-1] if at else None
                if before and before.balance is not None and not layout.newest_first:
                    top = (
                        style.brought,
                        _balance(before.balance, layout),
                        ("brought", index, at),
                    )
            if top:
                rows.append((balance_row(top[0], top[1]), top[2]))
            for line in chunk:
                date = style.date.format(day=line.day)
                cells = [date, line.what, *_cells(line, layout)]
                if layout.balances != "none":
                    cells.append(
                        "" if line.balance is None else _balance(line.balance, layout)
                    )
                rows.append((cells, line))
            if bottom:
                rows.append((balance_row(bottom[0], bottom[1]), bottom[2]))
            if (
                last
                and totals
                and layout.totals_at == "row"
                and layout.columns == "two"
            ):
                out, into = totals
                cells = [
                    "",
                    style.total,
                    amount(out, layout.locale, sign=layout.sign),
                    amount(into, layout.locale, sign=layout.sign),
                ]
                rows.append((cells + [""] * (width - 4), ("totals", index)))
            show(rows)
        if layout.closing_at == "text":
            say(f"{style.closing}: {closing_text}", ("closing", index))
        if totals and layout.totals_at == "text":
            out, into = totals
            say(
                f"{style.total_out}: {amount(out, layout.locale, sign=layout.sign)}\n"
                f"{style.total_in}: {amount(into, layout.locale, sign=layout.sign)}",
                ("totals", index),
            )
    return blocks, shown


def showable(statement: Statement) -> bool:
    """Whether some figures printed no longer agree with each other."""
    layout = statement.layout
    for index, account in enumerate(statement.accounts):
        lines = account.lines

        def moved(line: Line) -> Decimal:
            if line.column is not None and layout.columns == "two":
                return abs(line.value) if line.column else -abs(line.value)
            return line.value if line.written is None else line.written

        running = account.opening if layout.opening_at != "nowhere" else None
        for line in lines:
            if running is not None:
                running += moved(line)
            if line.balance is not None:
                if running is not None and running != line.balance:
                    return True
                running = line.balance
        closing = statement.printed_closing[index]
        if (
            layout.closing_at != "nowhere"
            and running is not None
            and running != closing
        ):
            return True
        totals = statement.printed_totals[index]
        stated = layout.totals_at == "text" or (
            layout.totals_at == "row" and layout.columns == "two"
        )
        if totals and stated:
            out = -sum((moved(ln) for ln in lines if moved(ln) < 0), Decimal(0))
            into = sum((moved(ln) for ln in lines if moved(ln) > 0), Decimal(0))
            if (out, into) != totals:
                return True
    return False


def _digit(value: Decimal, rng: random.Random) -> Decimal:
    digits = list(f"{abs(value):.2f}")
    at = rng.choice([n for n, ch in enumerate(digits) if ch.isdigit()])
    digits[at] = rng.choice(
        [d for d in "0123456789" if d != digits[at] and (at or d != "0")]
    )
    changed = Decimal("".join(digits))
    return -changed if value < 0 else changed


def plant(statement: Statement, kind: str, rng: random.Random) -> Case | None:
    """A copy of ``statement`` with one fault of ``kind``, if it allows one."""
    faulty = copy.deepcopy(statement)
    layout = faulty.layout
    index = rng.randrange(len(faulty.accounts))
    account = faulty.accounts[index]
    at = rng.randrange(len(account.lines))
    line = account.lines[at]
    marked: list[object] = [line]
    if kind == "wrong_digit":
        if line.balance is not None and rng.random() < 0.5:
            line.balance = _digit(line.balance, rng)
        else:
            line.value = _digit(line.value, rng)
    elif kind == "lost_line":
        del account.lines[at]
        neighbours = account.lines[max(at - 1, 0) : at + 1]
        marked = [*neighbours, ("closing", index), ("opening", index)]
        if at and at < len(account.lines):
            marked = [*neighbours, ("carried", index, 1), ("brought", index, 1)]
    elif kind == "double_line":
        twin = copy.copy(line)
        account.lines.insert(at + 1, twin)
        marked = [line, twin]
    elif kind == "swapped_columns":
        if layout.columns != "two":
            return None
        line.column = int(line.value < 0)
    elif kind == "lost_sign":
        negative = [
            ln for ln in account.lines if ln.balance is not None and ln.balance < 0
        ]
        if negative and rng.random() < 0.5:
            line = rng.choice(negative)
            line.balance = -(line.balance or Decimal(0))
            marked = [line]
        elif layout.columns == "two":
            return None
        else:
            turned = [ln for ln in account.lines if (ln.value > 0) == layout.card]
            if layout.columns in ("signed", "suffix"):
                turned = [
                    ln
                    for ln in account.lines
                    if (ln.value > 0 if layout.columns == "suffix" else ln.value < 0)
                ]
            if not turned:
                return None
            line = rng.choice(turned)
            line.written = -line.value
            marked = [line]
    else:
        if layout.closing_at == "nowhere":
            return None
        faulty.printed_closing[index] = _digit(faulty.printed_closing[index], rng)
        marked = [("closing", index)]
    if not showable(faulty):
        return None
    return _case(faulty, kind, marked)


def _case(statement: Statement, fault: str | None, marked: list[object]) -> Case:
    blocks, shown = write(statement)
    places = frozenset(
        (f"p{blocks[block][2]}-{block + 1}", row)
        for block, row, what in shown
        if any(
            what is each or (isinstance(each, tuple) and what == each)
            for each in marked
        )
    )
    layout = statement.layout
    name = f"{layout.locale} {layout.columns} {layout.balances}"
    return Case(name, result(*blocks), fault, places)


def cases(seeds: range) -> list[Case]:
    """For each seed a sound statement, and after it one of each kind of fault
    that it allows and that sums can show."""
    made: list[Case] = []
    for seed in seeds:
        statement = make(seed)
        made.append(_case(statement, None, []))
        for number, kind in enumerate(KINDS):
            rng = random.Random(seed * 10 + number)  # noqa: S311
            if case := plant(statement, kind, rng):
                made.append(case)
    return made
