from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from . import quotes
from .models import DepotPosition

PRICE_MAX_AGE = timedelta(seconds=50)  # just below the page's 60 s refresh interval
MAX_PARALLEL_REQUESTS = 8


def _quote_fields(quote):
    return {
        "price": quote.price,
        "previous_price": quote.previous_price,
        "price_at": quote.price_at,
        "exchange": quote.exchange,
        "is_percent": quote.is_percent,
        "price_fetched_at": timezone.now(),
    }


def identify_security(query):
    """All DepotPosition fields that follow from a WKN, ISIN or name. Raises
    quotes.UnknownSecurity, quotes.AmbiguousSecurity or quotes.QuoteError."""
    instrument = quotes.find_instrument(query)
    quote = quotes.fetch_quote(instrument.entity_type, instrument.entity_id)
    return {
        "wkn": instrument.wkn,
        "isin": instrument.isin,
        "name": instrument.name,
        "type_label": instrument.type_label,
        "entity_type": instrument.entity_type,
        "entity_id": instrument.entity_id,
        **_quote_fields(quote),
    }


def _fetch_or_none(position):
    try:
        return quotes.fetch_quote(position.entity_type, position.entity_id)
    except quotes.QuoteError:
        return None


def refresh_prices(positions):
    """Updates outdated prices in place and in the DB. A position whose price
    can't be fetched keeps its last known one and gets `price_failed = True`."""
    oldest_allowed = timezone.now() - PRICE_MAX_AGE
    outdated = [p for p in positions if p.price_fetched_at < oldest_allowed]
    if not outdated:
        return
    # Only the HTTP requests run in threads; DB access stays in this one.
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as executor:
        results = list(executor.map(_fetch_or_none, outdated))
    for position, quote in zip(outdated, results):
        if quote is None:
            position.price_failed = True
            continue
        fields = _quote_fields(quote)
        for name, value in fields.items():
            setattr(position, name, value)
        # update() rather than save(), so a simultaneous edit of the amount isn't overwritten.
        DepotPosition.objects.filter(pk=position.pk).update(**fields)


def build_depot_context(user, refresh):
    positions = list(DepotPosition.objects.filter(user=user))
    if refresh:
        refresh_prices(positions)
    positions.sort(key=lambda p: p.value, reverse=True)

    total = sum((p.value for p in positions), Decimal(0))
    day_change = sum((p.day_change or Decimal(0) for p in positions), Decimal(0))
    previous_total = total - day_change
    with_cost = [p for p in positions if p.cost is not None]
    total_cost = sum((p.cost for p in with_cost), Decimal(0))
    total_gain = sum((p.gain for p in with_cost), Decimal(0))
    return {
        "positions": positions,
        "total": total,
        "day_change": day_change,
        "day_change_pct": day_change / previous_total * 100 if previous_total else Decimal(0),
        # Only positions with a known purchase price count towards the gain.
        "has_gain": bool(with_cost),
        "gain": total_gain,
        "gain_pct": total_gain / total_cost * 100 if total_cost else None,
        "without_purchase_price": len(positions) - len(with_cost),
        "price_failed": any(p.price_failed for p in positions),
    }
