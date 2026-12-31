"""The numbers and addresses that ``find_details`` takes out. All are made up."""

import pytest

from avikala.pipeline import check_digits
from avikala.pipeline.details import PERSONAL_KINDS, find_details
from details_support import dates_said, details_of, fits, result_of, said, stated

GSTIN = "27AAPFU0939F1ZV"
IBAN = "GB82 WEST 1234 5698 7654 32"
ISBN = "978-0-306-40615-7"
AADHAAR = fits("verhoeff", "23456789012")
CARD = "4111 1111 1111 1111"
PAN = "ABCPE1234F"


@pytest.mark.parametrize(
    ("check", "good", "bad"),
    [
        ("gstin", GSTIN, "27AAPFU0939F1ZW"),
        ("iban", "GB82WEST12345698765432", "GB82WEST12345698765433"),
        ("isbn13", "9780306406157", "9780306406158"),
        ("isbn10", "080442957X", "0804429571"),
        ("issn", "03785955", "03785954"),
        ("verhoeff", "2363", "2364"),
        ("luhn", "4111111111111111", "4111111111111112"),
    ],
)
def test_a_check_digit_fits_or_not(check: str, good: str, bad: str) -> None:
    taken = getattr(check_digits, f"{check}_fits")

    assert taken(good)
    assert not taken(bad)


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        (f"GSTIN: {GSTIN}", "gstin", GSTIN),
        (f"Our number is {GSTIN}.", "gstin", GSTIN),
        (f"GSTIN/UIN : {GSTIN}", "gstin", GSTIN),
        (f"जीएसटीआईएन: {GSTIN}", "gstin", GSTIN),
        (f"Pay to {IBAN} today", "iban", IBAN.replace(" ", "")),
        (f"IBAN: {IBAN.replace(' ', '')}", "iban", IBAN.replace(" ", "")),
        (f"ISBN {ISBN}", "isbn", "9780306406157"),
        (f"{ISBN}", "isbn", "9780306406157"),
        ("ISSN 0378-5955", "issn", "0378-5955"),
        ("e-ISSN: 03785955", "issn", "0378-5955"),
    ],
)
def test_a_number_of_its_shape_whose_check_digit_fits_is_proved(
    text: str, kind: str, value: str
) -> None:
    assert said(text) == [(kind, "proved", value)]


@pytest.mark.parametrize(
    ("text", "kind", "why"),
    [
        ("GSTIN: 27AAPFU0939F1ZW", "gstin", "check digit does not fit"),
        ("27AAPFU0939F1ZW", "gstin", "check digit does not fit"),
        ("GSTIN: 27AAPFUO939F1ZV", "gstin", "does not have the shape"),
        (f"GSTIN {GSTIN[:-1]}", "gstin", "does not have the shape"),
        ("GSTIN: 55AAPFU0939F1ZV", "gstin", "state code"),
        (f"IBAN {IBAN[:-1]}3", "iban", "check digit does not fit"),
        ("IBAN: GB82WEST1234569876543", "iban", "does not have the shape"),
        ("ISBN 978-0-306-40615-8", "isbn", "check digit does not fit"),
        ("ISBN 0-8044-2957-1", "isbn", "check digit does not fit"),
        ("ISSN 0378-5954", "issn", "check digit does not fit"),
        ("GSTIN of Supplier: 27AAPFUO939F1ZV", "gstin", "does not have the shape"),
        ("GST Reg. No. 27AAPFUO939F1ZV", "gstin", "does not have the shape"),
        ("ISBN 978-0-3O6-40615-7", "isbn", "does not have the shape"),
        ("ISSN 0378-595O", "issn", "does not have the shape"),
        ("Aadhaar No: 2345 6789 O123", "aadhaar", "does not have the shape"),
        ("Card No: 4111 11I1 1111 1111", "card", "does not have the shape"),
    ],
)
def test_a_labelled_number_that_does_not_fit_is_unsure_with_why(
    text: str, kind: str, why: str
) -> None:
    [one] = stated(find_details(result_of(text), personal=("aadhaar", "card")))

    assert (one.kind, one.mark) == (kind, "unsure")
    assert why in (one.why or "")


def test_an_isbn_of_ten_digits_is_only_as_read() -> None:
    assert said("ISBN: 080442957X") == [("isbn", "as_read", "080442957X")]


def test_a_bare_isbn_of_13_digits_is_only_as_read() -> None:
    assert said("9780306406157") == [("isbn", "as_read", "9780306406157")]


def test_a_number_is_found_under_its_label() -> None:
    [one] = details_of("GSTIN\n27AAPFU0939F1ZW")

    assert (one.kind, one.mark, one.label) == ("gstin", "unsure", "GSTIN")


def test_a_number_is_found_beside_its_label_in_a_table() -> None:
    table = (
        "<table><tr><td>ISSN</td><td>0378-5955</td></tr>"
        "<tr><td>GSTIN No.</td><td>27AAPFUO939F1ZV</td></tr></table>"
    )

    found = details_of(("table", table))

    assert [(one.kind, one.mark.value, one.row, one.column) for one in found] == [
        ("issn", "proved", 1, 2),
        ("gstin", "unsure", 2, 2),
    ]


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("aadhaar", f"Aadhaar No: {AADHAAR}"),
        ("aadhaar", f"आधार संख्या {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}"),
        ("aadhaar", f"आधार\n{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}"),
        ("card", f"Card No: {CARD}"),
        ("card", f"Visa {CARD.replace(' ', '-')}"),
        ("card", f"Keep your card safe.\n{CARD}"),
        ("pan", f"PAN: {PAN}"),
        ("pan", f"Permanent Account Number Card\n{PAN}"),
        ("email", "Write to someone@example.com today"),
    ],
)
def test_a_personal_value_is_left_out_and_counted(kind: str, text: str) -> None:
    found = find_details(result_of(text))

    assert stated(found) == []
    assert [(left.kind, left.count) for left in found.left_out] == [(kind, 1)]
    written = found.model_dump_json()
    for part in (AADHAAR[:8], AADHAAR[-4:], CARD[-9:], PAN, "someone"):
        assert part not in written


@pytest.mark.parametrize("label", ["Card No", "Card number:", "Credit Card", "RuPay"])
def test_a_card_number_needs_no_more_than_its_label(label: str) -> None:
    number = "4111111111111111"

    assert [
        left.kind for left in find_details(result_of(f"{label} {number}")).left_out
    ] == ["card"]


@pytest.mark.parametrize(
    ("kind", "text", "value", "printed"),
    [
        ("aadhaar", f"Aadhaar: {AADHAAR}", AADHAAR[-4:], f"XXXX {AADHAAR[-4:]}"),
        ("card", f"Card number {CARD}", "1111", "XXXX 1111"),
        ("pan", f"PAN: {PAN}", PAN, PAN),
        ("email", "a.b@example.co.in", "a.b@example.co.in", "a.b@example.co.in"),
    ],
)
def test_a_personal_value_is_given_when_its_kind_is_named(
    kind: str, text: str, value: str, printed: str
) -> None:
    found = find_details(result_of(text), personal=(kind,))

    [one] = stated(found)
    assert (one.kind, one.mark, one.value) == (kind, "as_read", value)
    assert (one.text, one.personal) == (printed, True)
    assert found.left_out == ()
    assert AADHAAR not in found.model_dump_json()
    assert CARD not in found.model_dump_json()


def test_naming_one_kind_gives_no_other() -> None:
    found = find_details(result_of(f"PAN {PAN}, a@example.com"), personal=("pan",))

    assert [one.kind for one in stated(found)] == ["pan"]
    assert [left.kind for left in found.left_out] == ["email"]


@pytest.mark.parametrize("kinds", [("all",), ("pan", "phone")])
def test_a_personal_kind_that_is_none_is_refused_without_quoting_it(
    kinds: tuple[str, ...],
) -> None:
    with pytest.raises(ValueError, match="personal kind") as error:
        find_details(result_of("x"), personal=kinds)

    assert "phone" not in str(error.value)


def test_a_web_address_with_an_e_mail_address_is_personal() -> None:
    text = "https://example.com/r?to=someone@example.com"

    assert stated(find_details(result_of(text))) == []
    [one] = stated(find_details(result_of(text), personal=("email",)))
    assert (one.kind, one.personal) == ("web_address", True)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("see https://example.com/a?b=1.", "https://example.com/a?b=1"),
        ("(www.example.org)", "www.example.org"),
        ("[here](http://example.org/x_y)", "http://example.org/x_y"),
    ],
)
def test_a_web_address_is_as_read(text: str, value: str) -> None:
    assert said(text) == [("web_address", "as_read", value)]


@pytest.mark.parametrize(
    "text",
    [
        "report.pdf and version.py",
        "Order 4111111111111111",
        "4111 1111 1111 1111",
        f"Ref {AADHAAR}",
        f"{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}",
        f"Aadhaar linked mobile: {AADHAAR}",
        "Ration Card No: 4111111111111111",
        f"Item {PAN}",
        "pan 12 inches",
        "2019-2020",
        "0378-5955",
        "9780306406158",
        "080442957X",
        "GSTIN: not applicable",
        "IBAN: ask your bank",
        "Part ABCDE1234FGH567Z",
        "AB12 3456 7890",
        "@handle and a@b",
    ],
)
def test_what_is_no_number_of_a_kind_gives_no_detail(text: str) -> None:
    found = find_details(result_of(text))

    assert stated(found) == []
    assert found.left_out == ()


def test_random_numbers_give_no_proved_value() -> None:
    import random

    seeded = random.Random(373)  # noqa: S311
    lines = [str(seeded.randrange(10**9, 10**16)) for _ in range(2000)]
    lines += [
        " ".join(f"{seeded.randrange(10000):04}" for _ in range(4)) for _ in range(500)
    ]

    found = find_details(result_of("\n".join(lines)))

    assert found.left_out == ()
    assert [one for one in stated(found) if one.mark == "proved"] == []
    # A book's barcode can turn up by luck, once in thousands.
    assert len(stated(found)) <= 1


# Labels as Hindi and Bengali forms write them.


@pytest.mark.parametrize(
    ("label", "kind", "good", "bad"),
    [
        ("आईएसएसएन", "issn", "0378-5955", "0378-5954"),
        ("আইএসএসএন:", "issn", "0378-5955", "0378-5954"),
        ("आईएसबीएन:", "isbn", "978-0-306-40615-7", "9780306406158"),
        ("আইএসবিএন", "isbn", "0-8044-2957-X", "0-8044-2957-1"),
        ("कार्ड संख्या:", "card", "4111111111111111", "4111111111111112"),
        ("कार्ड नंबर:", "card", "4111 1111 1111 1111", "4111 1111 1111 1112"),
        ("কার্ড সংখ্যা:", "card", "4111111111111111", "4111111111111112"),
        ("কার্ড নম্বর", "card", "4111 1111 1111 1111", "4111 1111 1111 1112"),
        ("Paid by card", "card", "4111111111111111", "4111111111111112"),
        ("Paid by card:", "card", "4111111111111111", "4111111111111112"),
        ("আধার সংখ্যা:", "aadhaar", AADHAAR, AADHAAR[:-1] + "0"),
        ("UID (Aadhaar):", "aadhaar", AADHAAR, AADHAAR[:-1] + "0"),
        ("UID (Aadhaar)", "aadhaar", AADHAAR, AADHAAR[:-1] + "0"),
    ],
)
def test_a_label_of_a_form_finds_its_number_whole_or_broken(
    label: str, kind: str, good: str, bad: str
) -> None:
    for number, unsure in ((good, False), (bad, True)):
        table = f"<table><tr><td>{label}</td><td>{number}</td></tr></table>"
        for block in (f"{label} {number}", ("table", table)):
            found = find_details(result_of(block), personal=PERSONAL_KINDS)

            [one] = stated(found)
            assert (one.kind, one.mark == "unsure") == (kind, unsure), block


@pytest.mark.parametrize(
    "label",
    [
        "SIM card",
        "SD card",
        "Ration Card No:",
        "राशन कार्ड संख्या",
        "পরিচয় কার্ড নম্বর",
        "Business card",
    ],
)
def test_a_card_that_pays_for_nothing_has_no_card_number(label: str) -> None:
    found = find_details(result_of(f"{label} 4111111111111111"))

    assert (stated(found), found.left_out) == ([], ())


def test_the_number_of_an_aadhaar_card_is_no_card_number() -> None:
    text = f"আধার কার্ড নম্বর {AADHAAR}"

    [one] = stated(find_details(result_of(text), personal=PERSONAL_KINDS))

    assert one.kind == "aadhaar"


# A number that has the shape of a personal one, whatever its label says.

_SECRETS = {
    "aadhaar": AADHAAR,
    "card": "4111111111111111",
    "pan": PAN,
}
_LABELS = [
    "GSTIN",
    "GSTIN:",
    "PAN/GSTIN:",
    "GSTIN/PAN:",
    "GSTIN No.",
    "IBAN:",
    "ISBN",
    "ISBN-13:",
    "ISSN",
    "Date",
    "DOB",
    "Ref:",
    "",
]


def _shows(written: str, secret: str) -> bool:
    """Whether ``written`` holds ``secret``, or more of it than its last four
    digits, however it is spaced."""
    bare = written.replace(" ", "").replace("-", "").replace(".", "")
    if secret.isalpha() or not secret.isdigit():
        return secret.lower() in bare.lower()
    return any(secret[at : at + 5] in bare for at in range(len(secret) - 4))


def _grouped(secret: str) -> list[str]:
    if not secret.isdigit():
        return [secret, secret.lower()]
    fours = [secret[at : at + 4] for at in range(0, len(secret), 4)]
    native = secret.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return [secret, " ".join(fours), "-".join(fours), f"X{secret}", native]


@pytest.mark.parametrize("kind", _SECRETS)
def test_no_label_makes_a_personal_number_go_out(kind: str) -> None:
    secret = _SECRETS[kind]
    for label in _LABELS:
        for written in _grouped(secret):
            table = (
                f"<table><tr><th>{label}</th></tr><tr><td>{written}</td></tr></table>"
            )
            for blocks in (
                [f"{label} {written}"],
                [label or "x", written],
                [("table", table)],
                [f"https://x.example/kyc?n={written.replace(' ', '')}&x=1"],
                [f"www.example.com/u/{written.replace(' ', '')}"],
                [f"pay.{written.replace(' ', '')}@example.com"],
            ):
                found = find_details(result_of(blocks))

                out = found.model_dump_json()
                assert not _shows(out, secret), (blocks, out)


# Web and e-mail addresses that hold a long number.

_LEFT_OUT_WHY = "the rest holds a long number and is left out"


@pytest.mark.parametrize(
    ("address", "given"),
    [
        ("https://x.example/p/7531/8642/0974", "https://x.example"),
        ("https://x.example/?c=5555,5555,5555,4444", "https://x.example"),
        ("https://x.example/a/2341%2D2341%2D2346", "https://x.example"),
        ("https://x.example/a/%32%33%34%31%32%33%34%31", "https://x.example"),
        ("https://x.example/a/%25323412341", "https://x.example"),
        ("https://x.example/o/402312345678", "https://x.example"),
        ("https://x.example:8080/a#1234-5678", "https://x.example"),
        ("www.example.com/u/12345678", "www.example.com"),
        ("https://402312345678.example.com/a", "https://XXXX.example.com"),
    ],
)
def test_an_address_with_a_long_number_is_given_as_its_host(
    address: str, given: str
) -> None:
    found = find_details(result_of(f"See {address} for it."))

    [one] = stated(found)
    assert (one.kind, one.value, one.text) == ("web_address", given, given)
    assert one.why == _LEFT_OUT_WHY
    assert found.left_out == ()


@pytest.mark.parametrize(
    "address",
    [
        "https://example.com/item/1234567",
        "https://example.com/%2D%2D%2D%2D%2D%2D%2D%2D",
        "http://192.168.100.200/status",
        f"https://example.com/?gstin={GSTIN}",
    ],
)
def test_an_address_with_no_long_number_is_given_whole(address: str) -> None:
    [one] = details_of(address)

    assert (one.value, one.why) == (address, None)


def test_an_address_that_holds_a_pan_is_cut_and_the_pan_counted() -> None:
    text = f"https://x.example/kyc?pan={PAN}"

    found = find_details(result_of(text))

    [one] = stated(found)
    assert (one.value, one.why) == (
        "https://x.example",
        "the rest holds a PAN and is left out",
    )
    assert [(left.kind, left.count) for left in found.left_out] == [("pan", 1)]
    [asked] = stated(find_details(result_of(text), personal=("pan",)))
    assert asked.value == text


@pytest.mark.parametrize(
    "name", ["pay.4111111111111111", "2341-2341-2346", "a.23%2D41.234123"]
)
def test_an_email_name_with_a_long_number_is_masked_whole(name: str) -> None:
    result = result_of(f"Write to {name}@example.com today.")

    found = find_details(result, personal=("email",))

    [one] = stated(found)
    assert (one.kind, one.value, one.text) == (
        "email",
        "XXXX@example.com",
        "XXXX@example.com",
    )
    assert [(left.kind, left.count) for left in find_details(result).left_out] == [
        ("email", 1)
    ]


def test_an_email_name_with_few_digits_is_given_as_printed() -> None:
    result = result_of("a.1990@example.com")

    [one] = stated(find_details(result, personal=("email",)))

    assert (one.value, one.why) == ("a.1990@example.com", None)


# A labelled number that fails.


@pytest.mark.parametrize(
    ("text", "kind", "last"),
    [
        ("GSTIN: XBQKPS7281M", "gstin", "281M"),
        (f"PAN/GSTIN: {PAN}", "gstin", PAN[-4:]),
        (f"GSTIN 99{AADHAAR}", "gstin", AADHAAR[-4:]),
        (f"GSTIN 99{AADHAAR}X", "gstin", f"{AADHAAR[-3:]}X"),
        ("GSTIN 4111111111111111", "gstin", "1111"),
        (f"ISBN {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}", "isbn", AADHAAR[-4:]),
        (f"ISBN 9{AADHAAR}", "isbn", AADHAAR[-4:]),
        (f"ISSN {AADHAAR[:4]}-{AADHAAR[4:8]}-{AADHAAR[8:]}", "issn", AADHAAR[-4:]),
        ("IBAN: GB82WEST1234569876543", "iban", "6543"),
        ("GSTIN: 27AAPFU0939F1", "gstin", "39F1"),
    ],
)
def test_a_failed_number_of_another_length_is_given_by_its_last_four(
    text: str, kind: str, last: str
) -> None:
    [one] = stated(find_details(result_of(text)))

    assert (one.kind, one.mark, one.value) == (kind, "unsure", last)
    assert one.text == f"XXXX {last}"
    assert "only its last four characters are given" in (one.why or "")


@pytest.mark.parametrize("number", ["27BQKPS7281M9X9", "19AAAAA0000A1ZA"])
def test_a_failed_number_of_the_right_length_is_given_whole(number: str) -> None:
    [one] = stated(find_details(result_of(f"GSTIN: {number}")))

    assert (one.mark, one.value, one.text) == ("unsure", number, number)


def test_numbers_of_other_kinds_are_not_taken_for_personal_ones() -> None:
    text = f"{ISBN} {IBAN} GSTIN {GSTIN} https://x.example/item/978-03"

    found = find_details(result_of(text))

    assert found.left_out == ()
    assert [one.kind for one in stated(found)] == [
        "isbn",
        "iban",
        "gstin",
        "web_address",
    ]


# A number broken over a line, spaced out, listed or whole.

_CARD_16 = "4111111111111111"


@pytest.mark.parametrize(
    ("blocks", "kind", "last"),
    [
        (f"আধার {AADHAAR[:4]} {AADHAAR[4:8]}\n{AADHAAR[8:]}", "aadhaar", AADHAAR),
        (
            f"Aadhaar No.: {AADHAAR[:4]} {AADHAAR[4:8]}\n{AADHAAR[8:]}",
            "aadhaar",
            AADHAAR,
        ),
        ("Card No: 4111 1111 1111\n1111", "card", _CARD_16),
        ("Card No: 4111-1111-1111-\n1111", "card", _CARD_16),
        (["कार्ड संख्या", "4111 111111\n11111"], "card", _CARD_16),
        (f"आधार संख्या ........ {' '.join(AADHAAR)}", "aadhaar", AADHAAR),
        (f"কার্ড নম্বর ........ {' '.join(_CARD_16)}", "card", _CARD_16),
        (f"UID:{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}/OK", "aadhaar", AADHAAR),
        (f"Card purchase {_CARD_16} at the shop", "card", _CARD_16),
        (
            (
                "table",
                "<table><tr><th>Aadhaar No. / Card No.</th></tr>"
                f"<tr><td>{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}</td></tr></table>",
            ),
            "aadhaar",
            AADHAAR,
        ),
    ],
)
def test_a_personal_number_is_found_however_it_is_laid_out(
    blocks: object, kind: str, last: str
) -> None:
    result = result_of(blocks)  # pyright: ignore[reportArgumentType]

    [one] = stated(find_details(result, personal=("aadhaar", "card")))

    assert (one.kind, one.value) == (kind, last[-4:])
    left = find_details(result).left_out
    assert [(entry.kind, entry.count) for entry in left] == [(kind, 1)]


@pytest.mark.parametrize(
    "text",
    [
        f"Aadhaar No.: {AADHAAR}, {AADHAAR}",
        f"Aadhaar: {AADHAAR}; {AADHAAR[:-1]}0",
    ],
)
def test_each_number_listed_after_one_label_is_found(text: str) -> None:
    left = find_details(result_of(text)).left_out

    assert [(entry.kind, entry.count) for entry in left] == [("aadhaar", 2)]


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        (f"IBAN {IBAN[:14]}\n{IBAN[14:]}", "iban", IBAN.replace(" ", "")),
        (f"IBAN: {IBAN[:9]}\n{IBAN[9:]}", "iban", IBAN.replace(" ", "")),
        (f"ISBN {ISBN[:-1]}\n{ISBN[-1]}", "isbn", ISBN.replace("-", "")),
        (f"GSTIN ........ {' '.join(GSTIN)}", "gstin", GSTIN),
    ],
)
def test_a_number_of_another_kind_is_found_broken_or_spaced(
    text: str, kind: str, value: str
) -> None:
    [one] = stated(find_details(result_of(text)))

    assert (one.kind, one.value) == (kind, value)


@pytest.mark.parametrize(
    "text",
    [
        f"{AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}\n4111 1111 1111 1111",
        f"Aadhaar {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]}\n4111 1111 1111 1111 card",
    ],
)
def test_two_whole_numbers_on_two_lines_stay_two(text: str) -> None:
    found = find_details(result_of(f"Aadhaar and card:\n{text}"))

    assert sorted(entry.kind for entry in found.left_out) == ["aadhaar", "card"]


@pytest.mark.parametrize(
    "number",
    [f"{ISBN[:-1]}<br>{ISBN[-1]}", "4111-1111-1111-<br>1111"],
)
def test_a_number_wrapped_at_a_hyphen_in_a_table_cell_is_found(number: str) -> None:
    table = (
        f"<table><tr><th>ISBN / Card No.</th></tr><tr><td>{number}</td></tr></table>"
    )

    found = find_details(result_of(("table", table)))

    assert len(stated(found)) + len(found.left_out) == 1


def test_dates_on_both_sides_of_a_spaced_hyphen_stay_two() -> None:
    assert dates_said("2026-03-12- 2026-03-14") == ["2026-03-12", "2026-03-14"]
