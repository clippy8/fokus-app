"""Who an entry's money went to or came from.

Banks write the same shop in many ways ("NETTO MARKEN-DISCOU NAUMBURGER STR.",
"NETTO MARKEN-DISCOU JENA DE"), so entries are grouped by a cleaned-up name."""

import re
from collections import Counter, defaultdict
from decimal import Decimal

from . import paypal
from .importer import CARD_TIME_PATTERN, CARD_TRANSACTION_TYPE
from .models import FinanceEntry

BANK_FEES = "Zinsen/Entgelte"
UNKNOWN_PAYPAL = "PayPal (Empfänger unbekannt)"


def _spaced(text):
    """A pattern for the text with spaces at arbitrary places, as in the bank's texts."""
    return r"\s*".join(re.escape(char) for char in text if char != " ")


# "… /. Google P ayment, Ihr Einkauf  bei Google Pay ment End-to-End-Ref.: …"
PAYPAL_RECIPIENT_PATTERN = re.compile(
    rf"[\s/]\.\s(?P<first>.*?)\s*,\s*{_spaced('Ihr Einkauf bei')}\s*(?P<second>.*?)\s*"
    rf"(?:/\s*{_spaced('ABBUCHUNG')}|End-to-End|$)"
)
# "REWE SAGT DANKE. 42659011", "DANKE 1468 NAH+GUT RICHTER", "00782 MCDONALDS"
THANKS_PATTERN = re.compile(r"\s+sagt\s+(vielen\s+)?dank.*$", re.IGNORECASE)
SHOP_NUMBER_PATTERN = re.compile(r"^(danke\s+)?\d+\s+(?=\S)", re.IGNORECASE)
LEGAL_FORM_PATTERN = re.compile(r"[\s,]+(ltd|limited|gmbh|ag|inc|llc|b\.?v|corporation|corp)\.?$", re.IGNORECASE)
# Payment providers put their own name before the shop's: "PAYPAL *STEAM"
PROVIDER_PATTERN = re.compile(r"^(paypal|sumup|sq)\s*[*.]\s*", re.IGNORECASE)


def _merge_spacing(first, second):
    """Both are the same name, broken at different places: only the spaces they
    share are real."""

    def breaks(text):
        positions, length = set(), 0
        for char in text:
            if char.isspace():
                positions.add(length)
            else:
                length += 1
        return positions

    letters = re.sub(r"\s", "", first)
    if letters != re.sub(r"\s", "", second):
        return first
    shared = breaks(first) & breaks(second)
    return "".join(f" {char}" if i in shared else char for i, char in enumerate(letters)).strip()


def _clean_shop(name):
    name = THANKS_PATTERN.sub("", name)
    return SHOP_NUMBER_PATTERN.sub("", name).strip() or name


def source_name(entry):
    """Needs entries prepared by paypal.link_entries()."""
    if entry.paypal_transfer and entry.paypal_transfer.payment:
        return entry.paypal_transfer.payment.name
    if entry.transaction_type in paypal.TRANSACTION_TYPES:
        return entry.name
    if entry.transaction_type == BANK_FEES:
        return BANK_FEES
    if entry.transaction_type == CARD_TRANSACTION_TYPE:
        # "OPENAI *CHATGPT SUBSCR, OPENAI.COM, USA"
        name = PROVIDER_PATTERN.sub("", entry.booking_text.split(",")[0])
        return name.split("*")[0].strip() or entry.name
    if entry.booking_text and CARD_TIME_PATTERN.search(entry.booking_text):
        # "Kaufland Jena-Loebstedt//Jena/DE 2026-12-18T10:11:59 KFN 2"
        shop = CARD_TIME_PATTERN.split(entry.booking_text)[0].split("/")[0].strip()
        return _clean_shop(PROVIDER_PATTERN.sub("", shop)) or entry.name
    if entry.name.casefold().startswith("paypal"):
        match = PAYPAL_RECIPIENT_PATTERN.search(entry.booking_text)
        if match and match["first"]:
            return _merge_spacing(match["first"], match["second"])
        return UNKNOWN_PAYPAL
    return THANKS_PATTERN.sub("", entry.name)


def source_key(name):
    name = LEGAL_FORM_PATTERN.sub("", name.strip()) or name
    return re.sub(r"\s+", "", name).casefold()


def source_names(entries):
    """{pk: name of the source}, with one spelling per source: its most common one."""
    names = {entry.pk: source_name(entry) for entry in entries}
    spellings = defaultdict(Counter)
    for name in names.values():
        spellings[source_key(name)][name] += 1
    return {pk: spellings[source_key(name)].most_common(1)[0][0] for pk, name in names.items()}


def build_source_context(user, pk):
    """All entries with the same source as the given one; None if there is no such entry."""
    entries = list(FinanceEntry.objects.filter(user=user))
    paypal.link_entries(entries)
    selected = next((e for e in entries if e.pk == pk), None)
    if selected is None:
        return None

    key = source_key(source_name(selected))
    names = Counter()
    matching = []
    for entry in entries:
        name = source_name(entry)
        if source_key(name) != key:
            continue
        names[name] += 1
        # A PayPal payment and its booking on the account are the same money.
        # The payment is shown, as only it has the full amount.
        is_shown_as_payment = entry.paypal_transfer and entry.paypal_transfer.payment
        is_part_of_other = entry.transaction_type == paypal.TRANSFER and (entry.payment or entry.bank_entry)
        if not is_shown_as_payment and not is_part_of_other:
            matching.append(entry)
    return {
        "selected": selected,
        "name": names.most_common(1)[0][0],
        "entries": matching,
        "total_einnahmen": sum((e.amount for e in matching if e.category == FinanceEntry.EINNAHMEN), Decimal(0)),
        "total_ausgaben": sum((e.amount for e in matching if e.category != FinanceEntry.EINNAHMEN), Decimal(0)),
    }
