"""Daily quote changes never mix raw quotes with adjusted historical prices."""
from datetime import datetime, timezone
from math import isfinite
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


def positive_number(value):
    try:
        number = float(value) if not isinstance(value, bool) else 0
        return number if isfinite(number) and number > 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def quote_day_change(quote):
    price = positive_number((quote or {}).get("price"))
    previous = positive_number((quote or {}).get("prev_close"))
    if price is None or previous is None:
        return None, None
    return (price / previous - 1) * 100, price - previous


def current_quote_view(quote, now=None):
    """Require a fresh timestamp; return an explicit unavailable daily reading."""
    now = now or datetime.now(timezone.utc)
    unavailable = {
        "price": None, "label": "Today", "percent": None, "dollar": None,
        "context": "Current quote unavailable",
    }
    if positive_number((quote or {}).get("price")) is None:
        return unavailable
    try:
        stamp = datetime.fromisoformat(quote["observed_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return unavailable
        age = (now - stamp).total_seconds()
    except (KeyError, ValueError, TypeError, AttributeError):
        return unavailable
    if quote.get("stale") or not -60 <= age <= 900:
        return {**unavailable, "context": "Fresh quote unavailable"}
    local = stamp.astimezone(EASTERN)
    percent, dollar = quote_day_change(quote)
    context = local.strftime("%b %d, %I:%M:%S %p ET")
    if percent is None:
        context += " · Previous close unavailable"
    return {
        "price": positive_number(quote["price"]),
        "label": "Today" if local.date() == now.astimezone(EASTERN).date()
        else local.strftime("%b %d change"),
        "percent": percent, "dollar": dollar, "context": context,
    }


def period_returns(data, quote, now=None):
    """Preserve historical horizons, but never call an old daily gain 'Today'."""
    from datetime import timedelta
    view = current_quote_view(quote, now=now)
    current = view["price"] if view["price"] is not None else float(data["Close"].iloc[-1])
    rows = [(view["label"], view["percent"], view["dollar"])]
    for label, days in [("1W", 7), ("1M", 30), ("1Y", 365), ("5Y", 1825), ("All Time", None)]:
        if days is None:
            previous = positive_number(data["Close"].iloc[0])
        else:
            eligible = data.loc[data.index <= data.index[-1] - timedelta(days=days), "Close"]
            previous = positive_number(eligible.iloc[-1]) if len(eligible) else None
        rows.append((
            label, (current / previous - 1) * 100 if previous else None,
            current - previous if previous else None,
        ))
    return view, rows
