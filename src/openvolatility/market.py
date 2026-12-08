"""Validated candles and deterministic, session-aware H4 aggregation."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite

UTC = timezone.utc
H4 = timedelta(hours=4)


def timestamp(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required")
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None

    def __post_init__(self):
        object.__setattr__(self, "timestamp", timestamp(self.timestamp))
        if any(not isfinite(x) or x <= 0 for x in (self.open, self.high, self.low, self.close)):
            raise ValueError("OHLC prices must be finite and positive")
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close):
            raise ValueError("Invalid OHLC extrema")
        if self.volume is not None and (not isfinite(self.volume) or self.volume < 0):
            raise ValueError("Volume must be finite and nonnegative when available")

    @classmethod
    def from_row(cls, row):
        volume = row.get("volume")
        return cls(timestamp(row["timestamp"]), *(float(row[k]) for k in ("open", "high", "low", "close")),
                   None if volume in (None, "") else float(volume))


def validated(candles, *, at, interval):
    if interval <= timedelta(0):
        raise ValueError("Interval must be positive")
    at = timestamp(at)
    by_start = {}
    for candle in candles:
        if candle.timestamp + interval > at:
            continue
        previous = by_start.setdefault(candle.timestamp, candle)
        if previous != candle:
            raise ValueError(f"Conflicting duplicate candle at {candle.timestamp.isoformat()}")
    return sorted(by_start.values(), key=lambda c: c.timestamp)


def h4_buckets(sessions):
    """Yield full four-hour slots anchored to authoritative session openings."""
    previous_end = None
    for start, end in sorted((timestamp(a), timestamp(b)) for a, b in sessions):
        if end <= start or (previous_end is not None and start < previous_end):
            raise ValueError("Invalid or overlapping sessions")
        cursor = start
        while cursor + H4 <= end:
            yield cursor
            cursor += H4
        previous_end = end


def aggregate_h4(candles, *, interval, sessions, at):
    if interval <= timedelta(0) or H4 % interval:
        raise ValueError("Input interval must divide H4 exactly")
    at = timestamp(at)
    by_start = {c.timestamp: c for c in validated(candles, at=at, interval=interval)}
    result, missing = [], []
    for start in h4_buckets(sessions):
        if start + H4 > at:
            continue
        expected = [start + i * interval for i in range(H4 // interval)]
        absent = [t for t in expected if t not in by_start]
        if absent:
            missing.extend(absent)
            continue
        group = [by_start[t] for t in expected]
        volumes = [c.volume for c in group]
        result.append(Candle(start, group[0].open, max(c.high for c in group), min(c.low for c in group),
                             group[-1].close, None if None in volumes else sum(volumes)))
    return result, missing


def continuous_sessions(start, end):
    """UTC-midnight-anchored calendar for 24/7 instruments."""
    cursor = timestamp(start).replace(hour=0, minute=0, second=0, microsecond=0)
    end = timestamp(end)
    while cursor < end:
        yield cursor, cursor + timedelta(days=1)
        cursor += timedelta(days=1)
