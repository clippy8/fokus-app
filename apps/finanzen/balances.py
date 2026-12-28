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

MAX_TOP_UP_DELAY = timedelta(days=10)  # until money sent to the card is booked there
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


def _card_top_ups(entries):
    """[(entry of the bank account, its counterpart on the card or None)]"""
    received = sorted(
        (e for e in entries if e.account == FinanceEntry.VISA and e.is_card_transfer and e.signed_amount > 0),
        key=_booking_day,
    )
    pairs = []
    for sent in sorted(
        (e for e in entries if e.account == FinanceEntry.GIRO and e.is_card_transfer and e.signed_amount < 0),
        key=_booking_day,
    ):
        counterpart = next((
            e for e in received
            if e.amount == sent.amount and timedelta(0) <= _booking_day(e) - _booking_day(sent) <= MAX_TOP_UP_DELAY
        ), None)
        if counterpart:
            received.remove(counterpart)
        pairs.append((sent, counterpart))
    return pairs


def _missing_top_ups(entries, top_ups):
    """The card's side of top-ups that its export doesn't have yet. The known
    balance may already include them, so without them all earlier ones were wrong."""
    first_day = min((_booking_day(e) for e in entries if e.account == FinanceEntry.VISA), default=None)
    missing = []
    for sent, counterpart in top_ups:
        # Those before the card's first entry are not part of what was imported.
        if counterpart is None and first_day and _booking_day(sent) >= first_day:
            entry = copy.copy(sent)
            entry.account, entry.category = FinanceEntry.VISA, FinanceEntry.EINNAHMEN
            missing.append(entry)
    return missing


def build_balance_histories(user, entries=None):
    """{account: balance_history()} for the accounts whose balance is known."""
    if entries is None:
        entries = list(FinanceEntry.objects.filter(user=user))
    top_ups = _card_top_ups(entries)
    histories = {}
    for account in (FinanceEntry.GIRO, FinanceEntry.VISA):
        known = list(AccountBalance.objects.filter(user=user, account=account))
        # Entries don't tell which of several accounts of a kind they belong to.
        if len(known) == 1:
            own = [e for e in entries if e.account == account]
            if account == FinanceEntry.VISA:
                own += _missing_top_ups(entries, top_ups)
            histories[account] = balance_history(
                own, known[0].balance, timezone.localdate(known[0].balance_at),
            )
    cash, count = cash_entries(entries), cash_count(user)
    if cash or count:
        last_day = max([timezone.localdate(), *(_booking_day(e) for e in cash)])
        histories[FinanceEntry.CASH] = balance_history(cash, cash_balance(cash, count), last_day)
    return histories


def _total_history(histories, entries):
    """[(day, total, {account: balance})]"""
    # An account's balance is known from its first entry on, so the total is too
    # once all are. The cash's first balance is an assumption anyway.
    start = max(
        (history[0][0] for account, history in histories.items() if account != FinanceEntry.CASH),
        default=min(history[0][0] for history in histories.values()),
    )
    changes = defaultdict(dict)
    for account, history in histories.items():
        for day, balance in history:
            changes[max(day, start)][account] = balance
    # Money on its way to the card has left one account but not reached the other.
    in_transit = [
        (_booking_day(sent), _booking_day(received), sent.amount)
        for sent, received in _card_top_ups(entries) if received
    ]
    current = {account: history[0][1] for account, history in histories.items()}
    total = []
    for day in sorted(changes):
        current = {**current, **changes[day]}
        moving = sum((amount for sent, received, amount in in_transit if sent <= day < received), Decimal(0))
        total.append((day, sum(current.values(), Decimal(0)) + moving, current))
    return total


def build_chart(user, entries, account=None):
    """The data of _balance_chart.html for one account, or for all together.
    None if there is nothing to draw."""
    histories = build_balance_histories(user, entries)
    if account:
        rows = [(day, balance, {}) for day, balance in histories.get(account, [])]
    else:
        rows = _total_history(histories, entries) if histories else []
    if len(rows) < 2:
        return None
    # The last balance still holds.
    if rows[-1][0] < timezone.localdate():
        rows.append((timezone.localdate(), *rows[-1][1:]))

    labels = dict(FinanceEntry.ACCOUNT_CHOICES)
    months = {}
    for day, balance, _ in rows:
        months[day.replace(day=1)] = balance
    table, previous = [], None
    for month, balance in months.items():
        table.append({"month": month, "balance": balance, "change": None if previous is None else balance - previous})
        previous = balance
    known = AccountBalance.objects.filter(
        user=user, account__in=[account] if account else [a for a in histories if a != FinanceEntry.CASH],
    )
    return {
        "account": account or "gesamt",
        "points": [
            {
                "day": day.isoformat(), "balance": float(balance),
                "parts": [[labels[a], float(b)] for a, b in parts.items()] if len(parts) > 1 else [],
            }
            for day, balance, parts in rows
        ],
        "months": table[::-1],
        "has_cash": not account and FinanceEntry.CASH in histories,
        "known_at": max((b.balance_at for b in known), default=None),
    }
