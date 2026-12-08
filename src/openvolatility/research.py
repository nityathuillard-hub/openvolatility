"""Causal volatility research using closes and a 200-period simple average."""
from collections import deque
from dataclasses import dataclass
from math import isfinite, log
from statistics import mean, stdev

MA_PERIOD = 200
MIN_LEAD = 2
MAX_LEAD = 15


@dataclass(frozen=True, slots=True)
class Parameters:
    window: int
    threshold: float
    horizon: int

    def __post_init__(self):
        if self.window < 2 or not 1 <= self.horizon <= self.window:
            raise ValueError("Invalid estimation window or forecast horizon")
        if not isfinite(self.threshold) or self.threshold <= 0:
            raise ValueError("Threshold must be positive and finite")


def analyze(candles, params, breaks=frozenset()):
    """Monitor h-period returns against h-period predictions from one-period returns."""
    returns = deque(maxlen=params.window + params.horizon)
    closes = deque(maxlen=MA_PERIOD)
    close_history = deque(maxlen=params.horizon + 1)
    rows = []
    previous_distance = None
    for index, candle in enumerate(candles):
        if index and candle.timestamp <= candles[index - 1].timestamp:
            raise ValueError("Candles must be strictly ordered")
        if index in breaks:
            close_history.clear()
            previous_distance = None
        close_history.append(candle.close)
        closes.append(candle.close)
        sma = mean(closes) if len(closes) == MA_PERIOD else None
        distance = candle.close - sma if sma is not None else None
        crossover = 0
        if previous_distance is not None and distance is not None:
            crossover = int(previous_distance <= 0 < distance) - int(previous_distance >= 0 > distance)
        previous_distance = distance
        ret = log(candle.close) - log(candles[index - 1].close) if index and index not in breaks else None
        mu = sigma = lower = upper = observed = None
        breakout = 0
        if ret is not None:
            returns.append(ret)
        if ret is not None and len(close_history) == close_history.maxlen and len(returns) == returns.maxlen:
            training = list(returns)[:params.window]
            mu, sigma = mean(training), stdev(training)
            center = params.horizon * mu
            margin = params.threshold * sigma * params.horizon ** 0.5
            lower, upper = center - margin, center + margin
            observed = log(close_history[-1]) - log(close_history[0])
            breakout = int(observed > upper) - int(observed < lower)
        rows.append(dict(index=index, timestamp=candle.timestamp.isoformat(), close=candle.close,
                         log_return=ret, mean=mu, std=sigma, lower=lower, upper=upper,
                         observed=observed, sma200=sma, breakout=breakout, crossover=crossover))
    return rows


def label_signals(rows, start=0, stop=None):
    """Label breakouts ex post against the next crossing in the same direction."""
    stop = len(rows) if stop is None else stop
    next_crossing = {}
    signals = []
    for row in reversed(rows[start:stop]):
        i, direction = row["index"], row["breakout"]
        if direction and i + MAX_LEAD < stop:
            crossing = next_crossing.get(direction)
            lead = crossing - i if crossing is not None else None
            success = lead is not None and MIN_LEAD <= lead <= MAX_LEAD
            signals.append(dict(index=i, timestamp=row["timestamp"], direction=direction,
                                crossing_index=crossing, lead=lead, success=success))
        if row["crossover"]:
            next_crossing[row["crossover"]] = i
    return list(reversed(signals))

