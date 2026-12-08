"""Select the volatility range on calibration observations only."""
from dataclasses import asdict
from math import exp, floor

from .market import H4
from .research import MA_PERIOD, MAX_LEAD, Parameters, analyze, label_signals


def metrics(rows, events, start, stop, min_window):
    last = stop - 1
    eligible = {r["index"] for r in rows[start:stop]
                if r["crossover"] and r["index"] >= max(MA_PERIOD, start + MAX_LEAD, min_window)
                and r["index"] <= last - MAX_LEAD}
    score_events = [v for v in events if start + MAX_LEAD <= v["index"] <= last - 2 * MAX_LEAD
                    and v["index"] >= max(MA_PERIOD, min_window)]
    matched = {v["crossing_index"] for v in score_events if v["success"] and v["crossing_index"] in eligible}
    valid_hits = sum(v["success"] and v["crossing_index"] in eligible for v in score_events)
    return len(score_events), valid_hits, len(eligible), len(matched)


def evaluate(rows, segments, split, min_window, holdout):
    values = [0, 0, 0, 0]
    stored_events = []
    for segment_start, segment_stop in segments:
        start = max(split, segment_start) if holdout else segment_start
        stop = segment_stop if holdout else min(split, segment_stop)
        if start >= stop:
            continue
        events = label_signals(rows, start, stop)
        counts = metrics(rows, events, start, stop, min_window)
        values = [x + y for x, y in zip(values, counts)]
        for event in events:
            idx = event["crossing_index"]
            stored_events.append(dict(**event, crossing_utc=rows[idx]["timestamp"] if idx is not None else None))
    events, hits, crossings, matched = values
    precision = hits / events if events else 0.0
    recall = matched / crossings if crossings else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return dict(events=events, hits=hits, crossings=crossings, crossings_detected=matched,
                precision=precision, recall=recall, f1=f1), stored_events


def calibrate(segments, windows, multiples, split_fraction=0.7, min_events=10):
    if not 0 < split_fraction < 1 or min_events < 1:
        raise ValueError("Invalid calibration split or minimum event count")
    if not segments or sum(map(len, segments)) < MA_PERIOD + 4 * MAX_LEAD:
        raise ValueError("Insufficient H4 history for SMA200 calibration and evaluation")
    all_candles = [candle for segment in segments for candle in segment]
    split = floor(len(all_candles) * split_fraction)
    boundary = all_candles[split].timestamp
    intervals = []
    offset = 0
    for segment in segments:
        intervals.append((offset, offset + len(segment)))
        offset += len(segment)
    breaks = frozenset(start for start, _ in intervals[1:])
    min_window = max(windows)
    candidates = []
    for window in sorted(set(windows)):
        for multiple in sorted(set(multiples)):
            params = Parameters(window, multiple, 1)
            rows = analyze(all_candles, params, breaks)
            score, _ = evaluate(rows, intervals, split, min_window, False)
            candidates.append(dict(parameters=asdict(params), calibration=score))
    admissible = [x for x in candidates if x["calibration"]["events"] >= min_events and x["calibration"]["hits"]]
    if not admissible:
        return dict(status="no_calibration_signal", candidates=candidates, split_utc=boundary.isoformat())
    winner = max(admissible, key=lambda x: (x["calibration"]["f1"], x["calibration"]["precision"],
                                            x["calibration"]["hits"], -x["parameters"]["window"],
                                            -x["parameters"]["threshold"]))
    params = Parameters(**winner["parameters"])
    rows = analyze(all_candles, params, breaks)
    _, calibration_events = evaluate(rows, intervals, split, min_window, False)
    holdout, holdout_events = evaluate(rows, intervals, split, min_window, True)
    recent_returns = [r["log_return"] for r in rows if r["log_return"] is not None][-params.window:]
    interval = None
    if len(recent_returns) == params.window and None not in recent_returns:
        from statistics import mean, stdev
        center = mean(recent_returns)
        margin = params.threshold * stdev(recent_returns)
        interval = dict(lower_pct=100 * (exp(center - margin) - 1),
                        upper_pct=100 * (exp(center + margin) - 1),
                        last_close_utc=(segments[-1][-1].timestamp + H4).isoformat())
    return dict(status="selected", selected=winner, holdout=holdout, next_h4_range=interval,
                candidates=candidates, split_utc=boundary.isoformat(),
                calibration_events=calibration_events, holdout_events=holdout_events)
