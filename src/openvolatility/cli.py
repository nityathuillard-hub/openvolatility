"""Fetch, persist and calibrate the five markets from the command line."""
import argparse
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import sys
from time import sleep

from .calibrate import calibrate
from .market import UTC
from .source import MARKETS, build_h4, fetch
from .storage import connect, encode, read_h1, store_candles

WINDOWS = (20, 40, 60, 120)
MULTIPLES = (1.0, 1.5, 2.0, 2.5, 3.0)


def date_bound(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected YYYY-MM-DD") from error


def digest(rows):
    encoded = encode([[c.timestamp.isoformat(), c.open, c.high, c.low, c.close, c.volume] for c in rows])
    return sha256(encoded.encode()).hexdigest()


def followup(market, start, end):
    # Retry transport failures only. A provider rejection is reported to the operator.
    for attempt in range(3):
        try:
            return fetch(market, start, end)
        except (TimeoutError, ConnectionError):
            if attempt == 2:
                raise
            sleep(2 ** attempt)


def persist_calibration(db, run, market, result):
    db.execute("DELETE FROM selected_events WHERE run_id=? AND market=?", (run, market))
    db.execute("DELETE FROM calibration WHERE run_id=? AND market=?", (run, market))
    for row in result.get("candidates", []):
        params = row["parameters"]
        db.execute("INSERT INTO calibration VALUES (?,?,?,?,?,?,?)",
                   (run, market, params["window"], params["threshold"], row["calibration"]["f1"],
                    encode(row["calibration"]), int(row is result.get("selected"))))
    for partition in ("calibration", "holdout"):
        for event in result.get(partition + "_events", []):
            db.execute("INSERT INTO selected_events VALUES (?,?,?,?,?,?,?,?)",
                       (run, market, event["timestamp"], partition, event["direction"],
                        event["crossing_utc"], event["lead"], int(event["success"])))


def rows_for_report(reports):
    for market, report in reports.items():
        selected = report.get("selected") or {}
        bound = report.get("next_h4_range") or {}
        cal = selected.get("calibration", {})
        hold = report.get("holdout", {})
        yield dict(market=market, status=report["status"], h1_rows=report.get("h1_rows"),
                   h4_rows=report.get("h4_rows"), missing_h4=report.get("missing_h4"),
                   split_utc=report.get("split_utc"), window_h4=selected.get("parameters", {}).get("window"),
                   sigma_multiple=selected.get("parameters", {}).get("threshold"),
                   lower_return_pct=bound.get("lower_pct"), upper_return_pct=bound.get("upper_pct"),
                   last_close_utc=bound.get("last_close_utc"), calibration_f1=cal.get("f1"),
                   holdout_f1=hold.get("f1"), holdout_precision=hold.get("precision"),
                   holdout_crossover_coverage=hold.get("recall"), holdout_events=hold.get("events"),
                   holdout_hits=hold.get("hits"), holdout_crossings=hold.get("crossings"),
                   holdout_crossings_detected=hold.get("crossings_detected"), error=report.get("error"))


def save_outputs(folder, results):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        rows = list(rows_for_report(results))
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (folder / "results.json").write_text(encode(results) + "\n", encoding="utf-8")


def run(args):
    if args.start >= args.end or args.end > datetime.now(UTC):
        raise ValueError("Dates must be ordered and the observation end must be in the past")
    if args.end - args.start > timedelta(days=729):
        raise ValueError("Choose a range under 730 days for Yahoo hourly data")
    settings = dict(windows=WINDOWS, multiples=MULTIPLES, split=0.7, min_events=10,
                    version="0.1.0", openbb=version("openbb"), adapter=version("openbb-yfinance"),
                    calendar=version("pandas-market-calendars"), yfinance=version("yfinance"))
    run_id = sha256(encode([args.start.isoformat(), args.end.isoformat(), settings]).encode()).hexdigest()[:20]
    reports = {}
    with connect(args.database) as db:
        db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?)",
                   (run_id, args.start.isoformat(), args.end.isoformat(), encode(settings)))
        db.commit()
        for market in args.markets:
            report = {}
            try:
                raw = read_h1(db, run_id, market)
                if not raw:
                    if args.offline:
                        raise ValueError("No stored snapshot for this market and date range")
                    raw = followup(market, args.start, args.end)
                segments, missing = build_h4(market, raw, args.start, args.end)
                flattened = [c for segment in segments for c in segment]
                report.update(h1_rows=len(raw), h4_rows=len(flattened), missing_h4=missing,
                              content_sha256=digest(raw), run_id=run_id)
                with db:
                    if not db.execute("SELECT 1 FROM market_snapshots WHERE run_id=? AND market=?",
                                      (run_id, market)).fetchone():
                        db.execute("INSERT INTO market_snapshots VALUES (?,?,?,?,?)",
                                   (run_id, market, "OpenBB/yfinance", report["content_sha256"], missing))
                        store_candles(db, run_id, market, "H1", raw)
                        store_candles(db, run_id, market, "H4", flattened)
                result = calibrate(segments, WINDOWS, MULTIPLES)
                with db:
                    persist_calibration(db, run_id, market, result)
                report.update(result)
            except Exception as error:
                report.update(status="error", error=f"{type(error).__name__}: {error}")
            reports[market] = report
            print(f"{market}: {report['status']} ({report.get('h4_rows', 0)} H4 candles)", flush=True)
    save_outputs(args.output, reports)
    return int(any(r["status"] == "error" for r in reports.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date_bound, required=True)
    parser.add_argument("--end", type=date_bound, required=True, help="Exclusive UTC date")
    parser.add_argument("--markets", nargs="+", choices=MARKETS, default=list(MARKETS))
    parser.add_argument("--database", type=Path, default=Path("sql/openvolatility.sqlite"))
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--offline", action="store_true", help="Reanalyse the stored OpenBB data")
    args = parser.parse_args()
    try:
        sys.exit(run(args))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
