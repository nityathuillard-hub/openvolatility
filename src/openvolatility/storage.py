"""Local SQLite snapshots and reproducible research outputs."""
from datetime import datetime
from pathlib import Path
import json
import sqlite3

from .market import Candle

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, start_utc TEXT NOT NULL, end_utc TEXT NOT NULL, settings_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(id), market TEXT NOT NULL, provider TEXT NOT NULL,
    content_sha256 TEXT NOT NULL, missing_h4 INTEGER NOT NULL, PRIMARY KEY(run_id, market)
);
CREATE TABLE IF NOT EXISTS candles (
    run_id TEXT NOT NULL, market TEXT NOT NULL, timeframe TEXT NOT NULL CHECK(timeframe IN ('H1','H4')),
    timestamp_utc TEXT NOT NULL, open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
    close REAL NOT NULL, volume REAL, PRIMARY KEY(run_id, market, timeframe, timestamp_utc),
    FOREIGN KEY(run_id, market) REFERENCES market_snapshots(run_id, market)
);
CREATE TABLE IF NOT EXISTS calibration (
    run_id TEXT NOT NULL, market TEXT NOT NULL, estimation_window INTEGER NOT NULL,
    sigma_multiple REAL NOT NULL, calibration_score REAL NOT NULL, metrics_json TEXT NOT NULL,
    selected INTEGER NOT NULL CHECK(selected IN (0,1)),
    PRIMARY KEY(run_id, market, estimation_window, sigma_multiple),
    FOREIGN KEY(run_id, market) REFERENCES market_snapshots(run_id, market)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_winner ON calibration(run_id, market) WHERE selected=1;
CREATE TABLE IF NOT EXISTS selected_events (
    run_id TEXT NOT NULL, market TEXT NOT NULL, timestamp_utc TEXT NOT NULL,
    partition TEXT NOT NULL, direction INTEGER NOT NULL, next_crossing_utc TEXT, lead_h4 INTEGER,
    successful INTEGER NOT NULL, PRIMARY KEY(run_id, market, timestamp_utc),
    FOREIGN KEY(run_id, market) REFERENCES market_snapshots(run_id, market)
);
"""


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def store_candles(db, run, market, label, candles):
    db.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?,?,?)",
                   ((run, market, label, v.timestamp.isoformat(), v.open, v.high, v.low, v.close, v.volume)
                    for v in candles))


def read_h1(db, run, market):
    rows = db.execute("SELECT timestamp_utc, open, high, low, close, volume FROM candles "
                      "WHERE run_id=? AND market=? AND timeframe='H1' ORDER BY timestamp_utc", (run, market))
    return [Candle(datetime.fromisoformat(t), o, h, l, c, v) for t, o, h, l, c, v in rows]


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)
