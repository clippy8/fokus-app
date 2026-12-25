"""Exports entries as CSV, in the form a German Excel or LibreOffice opens by
double-click: semicolons, decimal commas, and a BOM so umlauts are read right."""

import csv
import io

from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify

# Deliberately not the column names of the bank's exports (see importer.py), so
# this file can't be imported by mistake, which would duplicate everything.
COLUMNS = [
    "Datum", "Uhrzeit", "Quelle", "Name", "Kategorie", "Betrag (€)", "Tag", "Konto", "Art", "Beschreibung",
    "Gebucht am", "Ursprungsbetrag", "Ursprungswährung",
]


def _text(value):
    """Spreadsheets run cells that start like this as formulas, and the names
    and texts come from whoever sent the money."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _number(value):
    return "" if value is None else str(value).replace(".", ",")


def _row(entry, source):
    moment = timezone.localtime(entry.timestamp)
    # Banks often give only the day, which is stored as midnight.
    has_time = not entry.booking_date or (moment.hour, moment.minute) != (0, 0)
    return [
        f"{moment:%d.%m.%Y}",
        f"{moment:%H:%M}" if has_time else "",
        _text(source),
        _text(entry.name),
        "Umbuchung" if entry.is_transfer else entry.get_category_display(),
        _number(entry.signed_amount),
        _text(entry.tag),
        entry.get_account_display(),
        _text(entry.transaction_type),
        _text(entry.booking_text),
        f"{entry.booking_date:%d.%m.%Y}" if entry.booking_date else "",
        _number(entry.original_amount),
        entry.original_currency,
    ]


def csv_response(entries, sources, title, period=""):
    """`sources` maps the entries' pks to the names of their sources. The file is
    named after the title and the period, or today's date if there is none."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(COLUMNS)
    writer.writerows(_row(entry, sources[entry.pk]) for entry in entries)
    filename = f"{slugify(title) or 'quelle'}-{period or timezone.localdate()}.csv"
    return HttpResponse(
        buffer.getvalue().encode("utf-8-sig"),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
