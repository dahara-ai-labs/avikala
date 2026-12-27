"""The words by which statements name their columns, balances and totals, in
English, German, French, Spanish, Italian and Dutch.

A list cannot be complete. A statement whose words are not in it is not judged,
or in part.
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
BALANCE_WORD = re.compile(
    r"\b(?:balance|[a-zäöü]*saldo|solde|report|übertrag|kontostand|forward"
    r"|[bc] ?/ ?f)\b"
)
# A label that names a total, so that its row may be one and not a transaction.
NAMES_A_TOTAL = re.compile(
    r"\b(?:sub[ -]?|sous[ -]?)?totals?\b|\btotaux\b|\btotale?s?\b|summe|total\b"
    r"|\bsum\b",
    re.IGNORECASE,
)
# A heading over transactions that no balance includes yet.
PENDING = re.compile(
    r"\bpending\b|not yet (?:billed|posted|charged)|\bupcoming\b|\bscheduled\b"
    r"|vorgemerkt|vormerk|noch nicht gebucht|en attente|\bà venir\b|pendientes?\b"
    r"|\bpróxim",
    re.IGNORECASE,
)
# A heading over a kind of transaction, or over the statement's own summary: the
# figures under it are still the account's.
OWN_HEADING = re.compile(
    r"\b(?:payments?|purchases?|credits?|debits?|deposits?|withdrawals?|fees?"
    r"|interest|charges?|checks?|transactions?|activity|history|details?"
    r"|summary|balances?|statement|account|overview|umsätze|zahlungen|entgelte"
    r"|übersicht|opérations|relevé|résumé|achats|movimientos|extracto)\b"
    r"|auszug\b",
    re.IGNORECASE,
)
# A heading over something else that a bank prints beside the account.
OTHER_HEADING = re.compile(
    r"\b(?:rewards?|points|miles|cashback|loyalty|savings? (?:pot|goal)|pot|isa|loan"
    r"|mortgage|invest\w*|pension|insurance|bonus)\b",
    re.IGNORECASE,
)
# A heading that names an account, and so no other thing.
NAMES_AN_ACCOUNT = re.compile(
    r"\b(?:account|statement|compte|cuenta|conta|conto|rekening)\b|konto",
    re.IGNORECASE,
)
# A heading that only goes on with the one before.
CONTINUED = re.compile(
    r"\bcontinued\b|\bcont(?:'d|\.)|\bcontinuation\b|\(suite\)|\bfortsetzung\b"
    r"|\bcontinuación\b|\bvervolg\b",
    re.IGNORECASE,
)
# Words that state a balance and do not say that it opens or closes the account.
VAGUE_BALANCE = re.compile(r"\bstatement balance\b|\btotal (?:amount )?dues?\b")
# A balance that is not the account's, so that its column is left alone.
NOT_THE_BALANCE = re.compile(r"\b(?:available|average|minimum|disponible|verfügbar)\b")
# Headings of tables whose balances do not follow from one amount a line.
NOT_A_STATEMENT = re.compile(
    r"\b(?:qty|quantity|unit price|units|menge|einzelpreis|quantité|stock"
    r"|principal|tilgung|amortisation|amortization|market value|shares)\b"
)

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

# Balances. Each is a whole label, or the whole of what stands before an amount.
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
CARRY = (
    r"(?:balance )?(?:brought|carried) forward|balance (?:b|c) ?/ ?f(?:wd)?"
    r"|(?:b|c) ?/ ?f(?:wd)?|balance (?:b|c)fwd|(?:b|c)fwd|balance forward|balance"
    r"|übertrag(?: (?:auf|von|vom) [a-zäöü ]{0,20}(?:blatt|seite) ?[0-9]*)?"
    r"|saldovortrag|(?:à )?reporter?(?: à la page suivante| de la page précédente)?"
    r"|solde (?:à reporter|reporté)|suma y sigue|(?:da )?riporto"
    r"|(?:zwischen)?saldo|solde"
)
CLOSING = (
    r"(?:closing|ending|end|new|final)(?: statement)? bal(?:ance)?"
    r"|statement balance|total (?:amount )?dues?"
    r"|balance at (?:the )?(?:end|close)(?: of (?:the )?period)?"
    r"|(?:(?:dein|ihr) )?(?:neuer|end|schluss) ?(?:konto)?(?:stand|saldo)"
    r"|(?:kontostand|saldo) neu"
    r"|nouveau solde(?: (?:créditeur|débiteur))?|solde (?:final|de clôture)"
    r"|nouveau montant dû|new balance to pay|zu zahlender betrag"
    r"|solde (?:en|à la) fin de (?:la )?période|endbestand"
    r"|saldo (?:final|finale)|(?:nieuw|eind) ?saldo"
)

TOTAL_IN = (
    r"total (?:money in|paid in|payments in|deposits|credits|receipts)"
    r"|money in|paid in|total (?:des )?crédits(?: du mois)?"
    r"|summe (?:eingänge|haben|gutschriften)|eingehende transaktionen"
)
TOTAL_OUT = (
    r"total (?:money out|paid out|payments out|withdrawals|debits)"
    r"|money out|paid out|total (?:des )?débits(?: du mois)?"
    r"|summe (?:ausgänge|soll|belastungen)|ausgehende transaktionen"
)

# A balance on a date, which by its words is neither the first nor the last: of two
# such, the earlier is the opening one.
DATED = (
    r"balance (?:on|at|as at|as of|as on)"
    r"|(?:konto)?(?:stand|saldo) (?:am|vom|zum|per)"
    r"|solde(?: (?:créditeur|débiteur|dû))? au|solde (?:créditeur|débiteur|dû)"
)

# Figures that a summary may state apart from the lines, which then do not give
# the closing balance by themselves.
CHARGES = (
    r"(?:total )?(?:fees|interest|charges)(?: charged| and charges| charges)?"
    r"|(?:fees|interest) and (?:interest|charges)"
    r"|(?:total )?(?:payments(?: and (?:other )?credits| received)?|credits"
    r"|cash advances|balance transfers)|entgelte|zahlungen|remboursements"
)

# The label of a row of totals: a word for a total, and then only these.
TOTAL_ROW = re.compile(
    r"(?:(?:page|daily|monthly|period|statement) )?"
    r"(?:(?:sub |sous )?totals?|grand total|summen?|zwischensummen?|gesamtsummen?"
    r"|umsatzsumme|umsätze|totaux|totale?|totales)"
    r"(?: (?:de|la|gesamt|mois|paid|money|in|out|and|withdrawals|deposits|debits"
    r"|credits|payments"
    r"|receipts|of|for|the|this|period|page|month|statement|transactions|carried"
    r"|forward|brought|des|der|mouvements|opérations|umsätze|movimientos"
    r"|movimenti))*"
)

# What may stand between a label and its date or amount.
FILLER = re.compile(
    r"(?: ?\b(?:on|as of|as at|as on|at|is|am|vom|zum|per|au|le|al|del|dated|for"
    r"|of|your|the|dein|ihr|auszug(?: nr)? [0-9]+)\b)*"
)

CARD = re.compile(
    r"\b(?:credit card|charge card|card statement|card ending|card number|credit limit"
    r"|minimum payment|kreditkarte[a-zäöü]*|carte de crédit|tarjeta"
    r"|carta di credito)\b",
    re.IGNORECASE,
)

ACCOUNT_NUMBER = re.compile(
    r"\b(?:account|a/c|acct|[a-zäöü]{0,12}konto(?:nummer)?|compte|cuenta|conto"
    r"|iban|livret|tagesgeld|sparbuch|deposit"
    r"|card(?: ending)?)"
    # A name between, then a word for "number": "compte courant n° 1234".
    r"(?:(?: [a-zà-ÿ]{1,20}){0,2}\s*(?:number\b|no\b|nr\b|num\b|n°|#)"
    r"|\s*(?:ending(?: in)?)?)"
    r"\s*[.:]?\s*"
    r"(?P<number>(?:[A-Z]{2})?(?=(?:[ -]?[0-9]){4})[0-9](?:[ -]?[0-9]){3,33})",
    re.IGNORECASE,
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
