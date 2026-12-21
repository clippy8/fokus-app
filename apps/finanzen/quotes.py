"""Lookup of securities by WKN, ISIN or name and their current price in euros.

Uses onvista's public JSON endpoints. They need no key, know the WKN of
shares, ETFs, funds, ETCs and bonds, and include realtime prices from German
exchanges. They are not an officially documented API, so everything that
depends on their format is kept in this module.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.utils import timezone

BASE_URL = "https://api.onvista.de/api/v1/instruments"
TIMEOUT_SECONDS = 6
USER_AGENT = "FokusApp/1.0 (personal finance tracker)"

TYPE_LABELS = {
    "STOCK": "Aktie",
    "FUND": "Fonds",
    "ETF": "ETF",
    "BOND": "Anleihe",
    "ETC_ETN_CERTIFICATE": "ETC/ETN",
    "DERIVATIVE": "Derivat",
}

# Tried in this order, so a security's price keeps coming from the same place
# instead of jumping to whichever market or bank happened to report last.
PREFERRED_EXCHANGES = ["LS Exchange", "Tradegate BSX", "gettex"]


class QuoteError(Exception):
    """The price service is unavailable or has no usable price in euros."""


class UnknownSecurity(Exception):
    """The price service finds nothing for this WKN, ISIN or name."""


class AmbiguousSecurity(Exception):
    """A name that fits several securities, or only part of one's name."""


@dataclass
class Instrument:
    wkn: str
    isin: str
    name: str
    type_label: str
    entity_type: str
    entity_id: str


@dataclass
class Quote:
    price: Decimal
    previous_price: Decimal | None
    price_at: datetime
    exchange: str
    is_percent: bool  # bonds are quoted in percent of their nominal value


def _get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read(), parse_float=Decimal)
    except (urllib.error.URLError, ValueError, OSError) as error:
        raise QuoteError(str(error)) from error


def search_instruments(query):
    """Securities matching a WKN, an ISIN or (part of) a name, best match first."""
    params = urllib.parse.urlencode({"searchValue": query, "perPage": 20})
    data = _get_json(f"{BASE_URL}/search?{params}")
    try:
        return [
            Instrument(
                wkn=item["wkn"],
                isin=item.get("isin") or "",
                name=item["name"],
                type_label=TYPE_LABELS.get(item.get("entitySubType")) or TYPE_LABELS[item["entityType"]],
                entity_type=item["entityType"],
                entity_id=str(item["entityValue"]),
            )
            for item in data.get("list") or []
            # Leaves out what can't be held in a depot, such as indices and futures.
            if item.get("wkn") and item.get("entityType") in TYPE_LABELS
        ]
    except (AttributeError, KeyError, TypeError) as error:
        raise QuoteError("unexpected search response") from error


def find_instrument(query):
    """The one security meant by a WKN, an ISIN or a full name."""
    query = " ".join(query.split())
    code = query.replace(" ", "").upper()
    instruments = search_instruments(query)
    if not instruments and code != query:
        instruments = search_instruments(code)  # e.g. an ISIN pasted in groups of four
    for instrument in instruments:
        if code in (instrument.wkn, instrument.isin):
            return instrument
    same_name = [i for i in instruments if i.name.casefold() == query.casefold()]
    if len(same_name) == 1:
        return same_name[0]
    if instruments:
        raise AmbiguousSecurity(query)
    raise UnknownSecurity(query)


def _exchange_name(raw):
    return (raw.get("market") or {}).get("name") or ""


def _quote_priority(candidate):
    """Latest trading day first, then realtime before delayed prices, then
    preferred exchanges, then the most recent trade."""
    price_at, raw = candidate
    exchange = _exchange_name(raw)
    rank = PREFERRED_EXCHANGES.index(exchange) if exchange in PREFERRED_EXCHANGES else len(PREFERRED_EXCHANGES)
    return timezone.localdate(price_at), raw.get("codeQualityPrice") == "RLT", -rank, price_at


def fetch_quote(entity_type, entity_id):
    path = f"{urllib.parse.quote(entity_type, safe='')}/{urllib.parse.quote(entity_id, safe='')}"
    data = _get_json(f"{BASE_URL}/{path}/snapshot")
    try:
        raw_quotes = [data.get("quote")] + ((data.get("quoteList") or {}).get("list") or [])
        candidates = [
            (datetime.fromisoformat(raw["datetimeLast"]), raw)
            for raw in raw_quotes
            if raw and raw.get("isoCurrency") == "EUR" and raw.get("last") and raw.get("datetimeLast")
        ]
        if not candidates:
            raise QuoteError("no price in EUR")
        price_at, best = max(candidates, key=_quote_priority)
        previous = best.get("previousLast")
        return Quote(
            price=Decimal(best["last"]),
            previous_price=Decimal(previous) if previous else None,
            price_at=price_at,
            exchange=_exchange_name(best),
            is_percent=best.get("unitType") == "PCT",
        )
    except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise QuoteError("unexpected quote response") from error
