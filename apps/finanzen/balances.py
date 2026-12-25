"""The cash, and how the balances of all accounts developed.

The bank only tells the current balance of an account. Earlier ones follow from
it by undoing the bookings since then. The cash works the same way: its known
balance is the amount the user last counted."""

import copy
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import AccountBalance, FinanceEntry

CASH_NUMBER = "bar"  # in place of an IBAN
# "… EINZAHLAUTOMAT 123456 EINZAHLUNG 07.02.2026 13:45 Musterstadt"
MACHINE_TIME_PATTERN = re.compile(r"\b\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}\b")


def _machine_time(entry):
    """When the money was withdrawn or deposited; the booking may be days later."""
    match = MACHINE_TIME_PATTERN.search(entry.booking_text)
    if match:
        try:
            return timezone.make_aware(datetime.strptime(match.group(), "%d.%m.%Y %H:%M"))
        except ValueError:
            pass
    return entry.timestamp


def _cash_side(entry):
    """The other side of a withdrawal or deposit. It isn't stored, so it can't
    get out of step with the bank's entry, whose pk it has."""
    side = copy.copy(entry)
    side.account = FinanceEntry.CASH
    side.category = (
        FinanceEntry.AUSGABEN if entry.category == FinanceEntry.EINNAHMEN else FinanceEntry.EINNAHMEN
    )
    side.timestamp = _machine_time(entry)
    side.mirrored_account = entry.get_account_display()
    return side


def cash_entries(entries):
    """The cash's own entries and the withdrawals and deposits, newest first."""
    own = [e for e in entries if e.account == FinanceEntry.CASH]
    mirrored = [_cash_side(e) for e in entries if e.is_cash_transfer]
    return sorted(own + mirrored, key=lambda e: e.timestamp, reverse=True)


def cash_count(user):
    """The amount the user last counted, or None."""
    return AccountBalance.objects.filter(user=user, account=FinanceEntry.CASH).first()


def cash_balance(entries, count):
    """The current balance; needs the result of cash_entries()."""
    if count:
        return count.balance + sum(
            (e.signed_amount for e in entries if e.timestamp > count.balance_at), Decimal(0)
        )
    # Nothing was counted. But whoever deposits or spends money must have had it
    # before, so there was at least enough for the balance to never be negative.
    total = lowest = Decimal(0)
    for entry in reversed(entries):
        total += entry.signed_amount
        lowest = min(lowest, total)
    return total - lowest


def _booking_day(entry):
    if entry.account != FinanceEntry.CASH and entry.booking_date:
        return entry.booking_date
    return timezone.localdate(entry.timestamp)


def balance_history(entries, balance, day):
    """[(day, balance at its end)] for each day with bookings, oldest first, after
    one for the day before them. `balance` is the known one at the end of `day`."""
    changes = defaultdict(Decimal)
    for entry in entries:
        changes[_booking_day(entry)] += entry.signed_amount
    if not changes:
        return [(day, balance)]
    current = balance - sum((change for d, change in changes.items() if d <= day), Decimal(0))
    history = [(min(changes) - timedelta(days=1), current)]
    for d in sorted(changes):
        current += changes[d]
        history.append((d, current))
    return history


def build_balance_histories(user):
    """{account: balance_history()} for the accounts whose balance is known."""
    entries = list(FinanceEntry.objects.filter(user=user))
    histories = {}
    for account in (FinanceEntry.GIRO, FinanceEntry.VISA):
        known = list(AccountBalance.objects.filter(user=user, account=account))
        # Entries don't tell which of several accounts of a kind they belong to.
        if len(known) == 1:
            histories[account] = balance_history(
                [e for e in entries if e.account == account],
                known[0].balance, timezone.localdate(known[0].balance_at),
            )
    cash, count = cash_entries(entries), cash_count(user)
    if cash or count:
        last_day = max([timezone.localdate(), *(_booking_day(e) for e in cash)])
        histories[FinanceEntry.CASH] = balance_history(cash, cash_balance(cash, count), last_day)
    return histories
