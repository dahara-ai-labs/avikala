"""The words by which statements name their columns and their opening and closing
balances, in English, German, French, Spanish, Italian and Dutch.

A list cannot be complete. A statement whose columns are not found is not judged,
and nothing that may be marked depends on a word of a row.
"""

import re

# Column headings, tried in this order.
BALANCE_COLUMN = re.compile(r"\b(?:balance|[a-zäöü]*saldo|kontostand|solde|bal)\b")
DATE_COLUMN = re.compile(
    r"\b(?:date|[a-zäöü]*datum|fecha|data|buchungstag|buchung|valuta|wertstellung"
    r"|posted)\b|\bvalue dt\b"
)
MARK_COLUMN = re.compile(
    r"\b(?:dr ?/ ?cr|cr ?/ ?dr|d ?/ ?c|s ?/ ?h|dr or cr|af ?/ ?bij|bij ?/ ?af)\b"
    r"|\Asens\Z"
)
# The column that says which side each balance is on.
BALANCE_MARK_COLUMN = re.compile(
    r"\bbal(?:ance)? (?:type|dr ?/ ?cr|cr ?/ ?dr)\b|\bsens du solde\b"
)
TWO_SIDES = re.compile(r"debits? ?/ ?credits?|credits? ?/ ?debits?|soll ?/ ?haben")
OUT_COLUMN = re.compile(
    r"\b(?:paid out|money out|payments? out|withdrawals?|withdrawn|debits?|débits?"
    r"|soll|belastung(?:en)?|lastschrift(?:en)?|ausgang|ausgänge|ausgaben|sorties?"
    r"|cargos?|addebiti|uscite|dare|debet|outgoings?|spent|charges|purchases"
    r"|retraits?|subtractions)\b"
    r"|\A(?:out|payments|af)\Z"
)
IN_COLUMN = re.compile(
    r"\b(?:paid in|money in|payments? in|deposits?|credits?|crédits?|haben"
    r"|gutschrift(?:en)?|eingang|eingänge|einnahmen|entrées?|abonos?|accrediti"
    r"|entrate|avere|receipts?|incomings?|versements?|additions)\b|\A(?:in|bij)\Z"
)
AMOUNT_COLUMN = re.compile(
    r"\b(?:amount|betrag|montant|importe|importo|bedrag|umsatz)\b|\Avalue\Z"
)
# A column that numbers or names, whatever else its heading says.
REFERENCE_COLUMN = re.compile(
    r"\b(?:no|number|nr|ref|reference|details|description|narration|particulars"
    r"|type|libellé|concepto|verwendungszweck|buchungstext)\b"
)
# A balance that is not the account's, so that its column is left alone.
NOT_THE_BALANCE = re.compile(r"\b(?:available|average|minimum|disponible|verfügbar)\b")
_DATE_WORDS = (
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|mär|mai|okt|dez|janv|févr"
    r"|fév|mars|avr|juin|juil|août|ene|abr|ago|dic|gen|mag|giu|lug|set|ott|mrt|mei)"
    r"[a-zéûä]*\.?"
)
_DAY = r"(?<![0-9.,])(?:0?[1-9]|[12][0-9]|3[01])"
_MONTH_NUMBER = r"(?:0?[1-9]|1[0-2])"
DATES = re.compile(
    rf"""
    (?<![0-9]) (?:19|20)[0-9]{{2}} - [01]?[0-9] - [0-3]?[0-9]
    | {_DAY} [./-] (?:0?[1-9]|[12][0-9]|3[01]) [./-] (?:(?:19|20)?[0-9]{{2}})
      (?![0-9]|[.,][0-9])
    | {_DAY} \.? {_MONTH_NUMBER} \. (?![0-9])
    | {_DAY} / {_MONTH_NUMBER} (?![0-9/.,])
    | (?<![0-9.,]) {_MONTH_NUMBER} / (?:0?[1-9]|[12][0-9]|3[01]) (?![0-9/.,])
    | {_DAY} (?:st|nd|rd|th|er|\.)? [ -]? (?<![a-z]) {_DATE_WORDS}
      (?:,? [ -]? (?:19|20)?[0-9]{{2}} (?![0-9]|[.,][0-9]))?
    | (?<![a-z]) {_DATE_WORDS} [ ]? (?:0?[1-9]|[12][0-9]|3[01]) (?![0-9]|[.,][0-9])
      (?:st|nd|rd|th)? (?:,? [ ]? (?:19|20)[0-9]{{2}})?
    | (?<![a-z]) {_DATE_WORDS} [ ] (?:19|20)[0-9]{{2}}
    """,
    re.IGNORECASE | re.VERBOSE,
)

# The balances that are compared. Each is a whole label, or the whole of what
# stands before an amount.
OPENING = (
    r"(?:opening|previous|starting|start|beginning|initial)(?: statement)? bal(?:ance)?"
    r"(?: brought forward)?"
    r"|balance (?:at (?:the )?(?:start|beginning)(?: of (?:the )?period)?"
    r"|from (?:your )?(?:last|previous) statement)"
    r"|(?:(?:dein|ihr) )?(?:alter|anfangs) ?(?:konto)?(?:stand|saldo)"
    r"|(?:kontostand|saldo) alt"
    r"|saldo (?:der )?letzten? abrechnung|montant dû au relevé précédent"
    r"|anfangsbestand"
    r"|vortrag aus (?:dem )?vormonat"
    r"|solde (?:précédent|initial|d'ouverture)"
    r"|ancien solde(?: (?:créditeur|débiteur))?"
    r"|saldo (?:anterior|inicial|iniziale|precedente)|(?:begin|vorig) ?saldo"
    r"|vorige saldo"
)
CLOSING = (
    r"(?:closing|ending|end|new|final)(?: statement)? bal(?:ance)?"
    r"|balance at (?:the )?(?:end|close)(?: of (?:the )?period)?"
    r"|(?:(?:dein|ihr) )?(?:neuer|end|schluss) ?(?:konto)?(?:stand|saldo)"
    r"|(?:kontostand|saldo) neu"
    r"|nouveau solde(?: (?:créditeur|débiteur))?|solde (?:final|de clôture)"
    r"|nouveau montant dû|new balance to pay|zu zahlender betrag"
    r"|solde (?:en|à la) fin de (?:la )?période|endbestand"
    r"|saldo (?:final|finale)|(?:nieuw|eind) ?saldo"
)

# What may stand between a label and its date or amount.
FILLER = re.compile(
    r"(?: ?\b(?:on|as of|as at|as on|at|is|am|vom|zum|per|au|le|al|del|dated|for"
    r"|of|your|the|dein|ihr|auszug(?: nr)? [0-9]+)\b)*"
)

# A longer text is a description or prose, not a heading or a label.
_MAX_LABEL = 200


def normalised(label: str) -> str:
    """``label`` as it is compared: small letters, without dates, brackets,
    currencies or punctuation; empty if it is too long to be a label."""
    if len(label) > _MAX_LABEL:
        return ""
    words = DATES.sub(" ", label.lower())
    words = re.sub(r"\([^()]*\)|[$€£₹¥]|\b(?:usd|eur|gbp|inr|chf|rs)\b\.?", " ", words)
    words = re.sub(r"[*:;=_|.,\-\u2013\u2014]+", " ", words)
    return " ".join(words.split())
