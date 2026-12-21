"""The PayPal history, and how it relates to the bank's entries.

PayPal entries are kept apart: the income and expenses of the bank account don't
include them, because PayPal collects most payments from there. Which debit
belongs to which payment is worked out whenever a page is shown, so it doesn't
matter in which order the exports were imported."""

import hashlib
import re
from datetime import timedelta
from decimal import Decimal

from .models import FinanceEntry

PAYMENT = "PayPal"
# Money moved between PayPal and the user's own bank account or card. As an
# income of the PayPal account it was collected from the bank.
TRANSFER = "PayPal-Umbuchung"
TRANSACTION_TYPES = (PAYMENT, TRANSFER)

MAX_BOOKING_DELAY = timedelta(days=10)  # the bank usually books after 2 to 4 days


def transfer_key(payment_key):
    """The import key of the transfer that belongs to the payment with this key."""
    return hashlib.sha256(f"{payment_key} transfer".encode()).hexdigest()


def _squash(text):
    """The bank breaks names with spaces at arbitrary places."""
    return re.sub(r"\s+", "", text).casefold()


def _is_booking_of(booking, transfer):
    return (
        booking.amount == transfer.amount
        # What is an income on one side is an expense on the other.
        and (booking.category == FinanceEntry.EINNAHMEN) != (transfer.category == FinanceEntry.EINNAHMEN)
        and timedelta(0) <= booking.booking_date - transfer.booking_date <= MAX_BOOKING_DELAY
    )


def link_entries(entries):
    """Sets `payment` and `bank_entry` on the transfers, `transfer` on the
    payments, and `paypal_transfer` on the bank's entries, each None if there
    is no counterpart."""
    payments, transfers, bookings = [], [], []
    for entry in sorted(entries, key=lambda e: (e.timestamp, e.pk)):
        entry.payment = entry.bank_entry = entry.transfer = entry.paypal_transfer = None
        if entry.transaction_type == PAYMENT:
            payments.append(entry)
        elif entry.transaction_type == TRANSFER:
            transfers.append(entry)
        elif entry.booking_date and "paypal" in entry.booking_text.casefold():
            bookings.append(entry)
    bookings.sort(key=lambda e: (e.booking_date, e.pk))

    by_key = {transfer.import_key: transfer for transfer in transfers}
    for payment in payments:
        payment.transfer = by_key.get(transfer_key(payment.import_key))
        if payment.transfer:
            payment.transfer.payment = payment

    # Those with the recipient in the bank's text first, so their booking can't
    # be taken by another payment of the same amount.
    remaining = [transfer for transfer in transfers if transfer.booking_date]
    for name_required in (True, False):
        unmatched = []
        for transfer in remaining:
            name = _squash((transfer.payment or transfer).name)
            for booking in bookings:
                if _is_booking_of(booking, transfer) and (
                    not name_required or name in _squash(booking.booking_text)
                ):
                    transfer.bank_entry = booking
                    booking.paypal_transfer = transfer
                    bookings.remove(booking)
                    break
            else:
                unmatched.append(transfer)
        remaining = unmatched


def _signed(entry):
    return entry.amount if entry.category == FinanceEntry.EINNAHMEN else -entry.amount


def build_history_context(user):
    entries = list(FinanceEntry.objects.filter(user=user))
    link_entries(entries)
    paypal = [e for e in entries if e.transaction_type in TRANSACTION_TYPES]
    payments = [e for e in paypal if e.transaction_type == PAYMENT]
    return {
        # Transfers are shown with their payment, if it is there.
        "entries": [e for e in paypal if not e.payment],
        "total_einnahmen": sum((e.amount for e in payments if e.category == FinanceEntry.EINNAHMEN), Decimal(0)),
        "total_ausgaben": sum((e.amount for e in payments if e.category != FinanceEntry.EINNAHMEN), Decimal(0)),
        "from_bank": sum((_signed(e) for e in paypal if e.transaction_type == TRANSFER), Decimal(0)),
        "balance_change": sum((_signed(e) for e in paypal), Decimal(0)),
    }
