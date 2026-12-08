"""OpenBB extraction using its documented v4 Python interface."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .market import Candle, H4, UTC, aggregate_h4, continuous_sessions, h4_buckets, validated

H1 = timedelta(hours=1)
MARKETS = {
    "NVDA": ("equity", "NVDA", "NASDAQ"),
    "BTC-USD": ("crypto", "BTC-USD", None),
    "GC=F": ("futures", "GC", "CMEGlobex_Gold"),
    "SI=F": ("futures", "SI", "CMEGlobex_Silver"),
    "CL=F": ("futures", "CL", "CMEGlobex_Crude"),
}


def fetch(market, start, end):
    from openbb import obb

    group, symbol, _ = MARKETS[market]
    routes = {"equity": lambda: obb.equity.price.historical,
              "crypto": lambda: obb.crypto.price.historical,
              "futures": lambda: obb.derivatives.futures.historical}
    from openbb_core.provider.utils.errors import EmptyDataError
    from time import sleep

    opts = dict(provider="yfinance", symbol=symbol, interval="1h",
                start_date=start.date().isoformat(), end_date=end.date().isoformat())
    if group == "equity":
        opts.update(extended_hours=False, include_actions=False)
    for attempt in range(3):
        try:
            result = routes[group]()(**opts)
            break
        except EmptyDataError:
            if attempt == 2:
                raise
            sleep(1 + attempt)
    if not result.results:
        raise ValueError(f"OpenBB returned no observations for {market}")
    rows = []
    for item in result.results:
        data = item.model_dump()
        t = data["date"]
        if not isinstance(t, datetime):
            raise ValueError("OpenBB returned date-only data for an intraday request")
        if t.utcoffset() is None:
            # The pinned adapter strips the exchange time zone on intraday data.
            exchange_zone = UTC if group == "crypto" else ZoneInfo("America/New_York")
            t = t.replace(tzinfo=exchange_zone)
        candle = Candle(t, *(float(data[key]) for key in ("open", "high", "low", "close")),
                        None if data.get("volume") is None else float(data["volume"]))
        if start <= candle.timestamp < end:
            rows.append(candle)
    if not rows:
        raise ValueError(f"No {market} candles in the requested time span")
    return validated(rows, at=end, interval=H1)


def calendar_for(market, start, end):
    import pandas_market_calendars as calendars

    name = MARKETS[market][2]
    if name is None:
        return list(continuous_sessions(start, end))
    schedule = calendars.get_calendar(name).schedule(start.date() - timedelta(days=1), end.date() + timedelta(days=1))
    return [(row.market_open.to_pydatetime(), row.market_close.to_pydatetime())
            for row in schedule.itertuples()]


def build_h4(market, raw, start, end):
    sessions = calendar_for(market, start, end)
    candles, _ = aggregate_h4(raw, interval=H1, sessions=sessions, at=end)
    expected = [s for s in h4_buckets(sessions) if start <= s and s + H4 <= end]
    found = {c.timestamp: c for c in candles}
    segments, missing, last_missing = [], 0, True
    for slot in expected:
        if slot in found:
            if last_missing:
                segments.append([])
            segments[-1].append(found[slot])
            last_missing = False
        else:
            missing += 1
            last_missing = True
    return segments, missing
