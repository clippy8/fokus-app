"""Imports the CSV exports of the bank (Commerzbank) and of PayPal (see paypal.py).

The columns tell what a file is:
- bank account (Girokonto): "Umsatzart", "Wertstellung", …
- credit card (Visakarte): "Belastete Kreditkarte"
- overview of all accounts (Finanzübersicht) with their balances: "Saldenwährung"
- PayPal: "Transaktionscode"
"""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, fields
from datetime import datetime, time
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from . import paypal
from .models import AccountBalance, FinanceEntry

ACCOUNT_COLUMNS = ["Buchungstag", "Wertstellung", "Umsatzart", "Buchungstext", "Betrag"]
CARD_COLUMNS = ["Buchungstag", "Umsatz", "Buchungstext", "Betrag"]
CARD_MARKER = "Belastete Kreditkarte"  # only card exports have this column
CARD_TRANSACTION_TYPE = "Kreditkarte"
OVERVIEW_COLUMNS = ["Produkt", "IBAN", "Kartennummer", "Saldo", "Saldenwährung", "Aktueller Stand"]
OVERVIEW_MARKER = "Saldenwährung"

# What a file contains. The first two are also the accounts of the entries.
GIRO = FinanceEntry.GIRO
VISA = FinanceEntry.VISA
OVERVIEW = "overview"
PAYPAL = "paypal"

# PayPal has two reports. The activity report has "Typ", "Status" and "Auswirkung
# auf Guthaben"; the statement has "Beschreibung" and lists only what changed the
# balance. Both use the same transaction codes, so they may overlap.
PAYPAL_STATEMENT_COLUMNS = [
    "Datum", "Uhrzeit", "Name", "Beschreibung", "Währung", "Netto", "Transaktionscode",
    "Zugehöriger Transaktionscode",
]
PAYPAL_ACTIVITY_COLUMNS = [
    "Datum", "Uhrzeit", "Name", "Typ", "Status", "Währung", "Netto", "Transaktionscode",
    "Zugehöriger Transaktionscode", "Auswirkung auf Guthaben",
]
PAYPAL_MARKER = "Transaktionscode"
# Money moved between PayPal and the user's own bank account or card.
PAYPAL_TRANSFER_PATTERN = re.compile(r"bankgutschrift|abbuchung|kreditkarte", re.IGNORECASE)
PAYPAL_CONVERSION_PATTERN = re.compile(r"währungsumrechnung", re.IGNORECASE)
PAYPAL_OPEN_STATUSES = {"Ausstehend", "Abgelehnt", "Storniert"}
AMOUNT_PATTERN = re.compile(r"[+-]?(\d+|\d{1,3}(\.\d{3})+)(,\d{1,2})?")
MAX_AMOUNT = Decimal("99999999.99")  # what FinanceEntry.amount can hold
# Card payments carry the time of the purchase in their booking text.
CARD_TIME_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\b")


class ImportFileError(Exception):
    """The file can't be imported; the message is meant for the user."""


@dataclass
class ImportResult:
    created: int = 0
    duplicates: int = 0
    pending: int = 0
    foreign_currency: int = 0
    unknown_accounts: int = 0  # in the overview: neither bank account nor card

    def add(self, other):
        for field in fields(self):
            setattr(self, field.name, getattr(self, field.name) + getattr(other, field.name))


def _detect_format(header):
    """Returns (format, required columns)."""
    if PAYPAL_MARKER in header:
        return PAYPAL, PAYPAL_ACTIVITY_COLUMNS if "Typ" in header else PAYPAL_STATEMENT_COLUMNS
    if OVERVIEW_MARKER in header:
        return OVERVIEW, OVERVIEW_COLUMNS
    if CARD_MARKER in header:
        return VISA, CARD_COLUMNS
    return GIRO, ACCOUNT_COLUMNS


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_rows(data):
    """Returns (format, [(line number, {column: value}) for each non-empty row])."""
    text = _decode(data)
    header_line = text.split("\n", 1)[0]
    delimiter = max(";,\t", key=header_line.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        header = [column.strip() for column in next(reader, [])]
        file_format, required = _detect_format(header)
        missing = [column for column in required if column not in header]
        if missing:
            raise ImportFileError(f"In der Datei fehlen diese Spalten: {', '.join(missing)}.")
        rows = []
        for values in reader:
            if any(value.strip() for value in values):
                padded = values + [""] * (len(header) - len(values))
                rows.append((reader.line_num, {k: v.strip() for k, v in zip(header, padded)}))
        return file_format, rows
    except csv.Error:
        raise ImportFileError("Die Datei ist keine lesbare CSV-Datei.")


def _parse_date(value, line):
    try:
        return datetime.strptime(value, "%d.%m.%Y").date()
    except ValueError:
        raise ImportFileError(f"Zeile {line}: „{value}“ ist kein gültiges Datum (TT.MM.JJJJ).")


def _parse_amount(value, line):
    if AMOUNT_PATTERN.fullmatch(value):
        amount = Decimal(value.replace(".", "").replace(",", "."))
        if abs(amount) <= MAX_AMOUNT:
            return amount.quantize(Decimal("0.01"))
    raise ImportFileError(f"Zeile {line}: „{value}“ ist kein gültiger Betrag.")


def _timestamp(booking_text, booking_date):
    moment = datetime.combine(booking_date, time.min)
    match = CARD_TIME_PATTERN.search(booking_text)
    if match:
        try:
            moment = datetime.fromisoformat(match.group())
        except ValueError:
            pass
    return timezone.make_aware(moment)


def _build_card_entry(user, row, line):
    booking_date = _parse_date(row["Buchungstag"], line)
    # "Umsatz" is the day of the purchase; the export has no time of day.
    purchase_date = _parse_date(row["Umsatz"], line) if row["Umsatz"] else booking_date
    amount = _parse_amount(row["Betrag"], line)
    text = row["Buchungstext"]
    entry = FinanceEntry(
        user=user,
        name=(text or CARD_TRANSACTION_TYPE)[:200],
        tag=row.get("Kategorie", "")[:100],
        amount=abs(amount),
        timestamp=timezone.make_aware(datetime.combine(purchase_date, time.min)),
        category=FinanceEntry.EINNAHMEN if amount > 0 else FinanceEntry.AUSGABEN,
        account=VISA,
        booking_date=booking_date,
        transaction_type=CARD_TRANSACTION_TYPE,
        booking_text=text,
    )
    original_currency = row.get("Währung Ursprung", "")
    if original_currency not in ("", "EUR") and row.get("Betrag Ursprung"):
        entry.original_amount = abs(_parse_amount(row["Betrag Ursprung"], line))
        entry.original_currency = original_currency[:3]
    return entry, (booking_date, purchase_date, CARD_TRANSACTION_TYPE, text, amount, row[CARD_MARKER])


def _build_account_entry(user, row, line):
    booking_date = _parse_date(row["Buchungstag"], line)
    value_date = _parse_date(row["Wertstellung"], line) if row["Wertstellung"] else None
    amount = _parse_amount(row["Betrag"], line)
    text = row["Buchungstext"]
    counterparty = row.get("Sender" if amount > 0 else "Empfänger", "")
    return FinanceEntry(
        user=user,
        name=(counterparty or text or row["Umsatzart"] or "Buchung")[:200],
        tag=row.get("Kategorie", "")[:100],
        amount=abs(amount),
        timestamp=_timestamp(text, booking_date),
        category=FinanceEntry.EINNAHMEN if amount > 0 else FinanceEntry.AUSGABEN,
        account=GIRO,
        booking_date=booking_date,
        value_date=value_date,
        transaction_type=row["Umsatzart"][:50],
        booking_text=text,
        purpose=row.get("Verwendungszweck", ""),
    ), (booking_date, value_date, row["Umsatzart"], text, amount, row.get("IBAN Kontoinhaber", ""))


def _import_key(identity, occurrence=1):
    key = repr([str(part) for part in identity] + [occurrence])
    return hashlib.sha256(key.encode()).hexdigest()


def _collect_paypal(user, rows, result):
    """Returns {import key: entry} for a PayPal export: one entry per payment,
    and one for the money moved from or to the bank for it."""
    for _, row in rows:
        row.setdefault("Typ", row.get("Beschreibung", ""))
    codes = {row["Transaktionscode"] for _, row in rows}
    payments = []
    transfers = Counter()  # euros moved from (+) or to (-) the bank, by payment
    conversions = Counter()  # euros exchanged, by payment
    for line, row in rows:
        if row.get("Auswirkung auf Guthaben") == "Memo":
            continue  # authorisations move no money
        parent = row["Zugehöriger Transaktionscode"]
        is_linked = parent in codes
        if is_linked and PAYPAL_CONVERSION_PATTERN.search(row["Typ"]):
            if row["Währung"] == "EUR":
                conversions[parent] += _parse_amount(row["Netto"], line)
        elif is_linked and PAYPAL_TRANSFER_PATTERN.search(row["Typ"]):
            # Stays "Ausstehend" for days, although the payment is completed.
            if row["Währung"] == "EUR":
                transfers[parent] += _parse_amount(row["Netto"], line)
        elif row.get("Status") in PAYPAL_OPEN_STATUSES:
            result.pending += 1
        else:
            payments.append((line, row))

    entries = {}

    def add(key, amount, **fields):
        entries[key] = FinanceEntry(
            user=user,
            import_key=key,
            amount=abs(amount),
            category=FinanceEntry.EINNAHMEN if amount > 0 else FinanceEntry.AUSGABEN,
            **fields,
        )

    for line, row in payments:
        code = row["Transaktionscode"]
        original = _parse_amount(row["Netto"], line)
        is_foreign = row["Währung"] != "EUR"
        if is_foreign and not conversions[code]:
            result.foreign_currency += 1
            continue
        booking_date = _parse_date(row["Datum"], line)
        try:
            moment = datetime.combine(booking_date, time.fromisoformat(row["Uhrzeit"]))
        except ValueError:
            raise ImportFileError(f"Zeile {line}: „{row['Uhrzeit']}“ ist keine gültige Uhrzeit.")
        details = dict.fromkeys([row["Typ"], row.get("Artikelbezeichnung", ""), row.get("Betreff", "")])
        common = {
            "name": (row["Name"] or row["Typ"] or paypal.PAYMENT)[:200],
            "timestamp": timezone.make_aware(moment),
            "booking_date": booking_date,
        }
        is_transfer = PAYPAL_TRANSFER_PATTERN.search(row["Typ"])
        key = _import_key((paypal.PAYMENT, code))
        add(
            key,
            conversions[code] if is_foreign else original,
            transaction_type=paypal.TRANSFER if is_transfer else paypal.PAYMENT,
            booking_text=" · ".join(detail for detail in details if detail),
            original_amount=abs(original) if is_foreign else None,
            original_currency=row["Währung"][:3] if is_foreign else "",
            **common,
        )
        if transfers[code]:
            add(
                paypal.transfer_key(key),
                transfers[code],
                transaction_type=paypal.TRANSFER,
                booking_text="Umbuchung zwischen PayPal und Konto",
                **common,
            )
    return entries


def _collect_bank(user, rows, result, build_entry):
    """Returns {import key: entry} for the export of a bank account or card."""
    entries = {}
    occurrences = Counter()
    for line, row in rows:
        if not row["Buchungstag"]:
            # Not booked yet: its text may still change, so a later export
            # couldn't be matched to it. It is imported once it is booked.
            result.pending += 1
            continue
        if row.get("Währung", "") not in ("", "EUR"):
            result.foreign_currency += 1
            continue
        # The identity must stay the same between versions, or known transactions are imported again.
        entry, identity = build_entry(user, row, line)
        # Numbering equal rows keeps bookings that really happened twice.
        occurrences[identity] += 1
        entry.import_key = _import_key(identity, occurrences[identity])
        entries[entry.import_key] = entry
    return entries


def _import_overview(user, rows, result):
    """Stores the balance of each account. An older overview changes nothing."""
    for line, row in rows:
        # A card names the bank account it is settled with, but has no IBAN of its own.
        account = VISA if row["Kartennummer"] else GIRO
        number = (row["Kartennummer"] or row["IBAN"]).replace(" ", "")
        if not number:
            result.unknown_accounts += 1
            continue
        if row["Saldenwährung"] != "EUR":
            result.foreign_currency += 1
            continue
        try:
            balance_at = timezone.make_aware(datetime.strptime(row["Aktueller Stand"], "%d.%m.%Y %H:%M"))
        except ValueError:
            raise ImportFileError(
                f"Zeile {line}: „{row['Aktueller Stand']}“ ist kein gültiger Zeitpunkt (TT.MM.JJJJ HH:MM)."
            )
        limit = row.get("Kartenkontolimit in EUR", "")
        values = {
            "account": account,
            "name": row["Produkt"][:100],
            "balance": _parse_amount(row["Saldo"], line),
            "credit_limit": _parse_amount(limit, line) if limit else None,
            "balance_at": balance_at,
        }
        known = AccountBalance.objects.filter(user=user, number=number[:34]).first()
        if known and known.balance_at >= balance_at:
            result.duplicates += 1
            continue
        AccountBalance.objects.update_or_create(user=user, number=number[:34], defaults=values)
        result.created += 1


def _complete_known_entries(user, entries):
    """Fills in what earlier versions of the import didn't store."""
    incomplete = []
    for known in FinanceEntry.objects.filter(user=user, purpose="").exclude(import_key=None):
        entry = entries.get(known.import_key)
        if entry and entry.purpose:
            known.purpose = entry.purpose
            incomplete.append(known)
    FinanceEntry.objects.bulk_update(incomplete, ["purpose"], batch_size=200)


def _import_file(user, data):
    """Returns (format, ImportResult)."""
    result = ImportResult()
    file_format, rows = _read_rows(data)
    if file_format == OVERVIEW:
        _import_overview(user, rows, result)
        return file_format, result
    if file_format == PAYPAL:
        entries = _collect_paypal(user, rows, result)
    else:
        build_entry = _build_card_entry if file_format == VISA else _build_account_entry
        entries = _collect_bank(user, rows, result, build_entry)

    known = set(
        FinanceEntry.objects.filter(user=user).exclude(import_key=None).values_list("import_key", flat=True)
    )
    new = [entry for key, entry in entries.items() if key not in known]
    # ignore_conflicts: the same file may be submitted twice at once.
    FinanceEntry.objects.bulk_create(new, ignore_conflicts=True)
    _complete_known_entries(user, entries)
    # A PayPal transfer that comes with a payment isn't a transaction of its own to the user.
    companions = {paypal.transfer_key(key) for key in entries}
    result.created = sum(entry.import_key not in companions for entry in new)
    result.duplicates = len(entries.keys() - companions) - result.created
    return file_format, result


@transaction.atomic
def import_files(user, files):
    """Imports what isn't known yet from (name, content) pairs of any format and
    returns {format: ImportResult}. Raises ImportFileError, in which case nothing
    is imported from any file."""
    results = {}
    for name, data in files:
        try:
            file_format, result = _import_file(user, data)
        except ImportFileError as error:
            raise ImportFileError(f"{name}: {error}" if len(files) > 1 else str(error))
        results.setdefault(file_format, ImportResult()).add(result)
    return results
