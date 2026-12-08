import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from openvolatility.market import Candle, H4, UTC, aggregate_h4
from openvolatility.research import Parameters, analyze, label_signals
from openvolatility.storage import connect, read_h1, store_candles

START = datetime(2025, 1, 1, tzinfo=UTC)
H1 = timedelta(hours=1)


def candle(index, close=100, step=H4):
    return Candle(START + index * step, close, close, close, close, 1)


class SignalTests(unittest.TestCase):
    def test_two_and_fifteen_are_inclusive(self):
        for delay in (1, 2, 15, 16):
            rows = [dict(index=i, timestamp=str(i), breakout=int(i == 1),
                         crossover=1 if i == 1 + delay else (-1 if i == 3 else 0))
                    for i in range(40)]
            signal, = label_signals(rows)
            self.assertEqual(signal["lead"], delay)
            self.assertEqual(signal["success"], delay in (2, 15))

    def test_earliest_same_direction_crossing_and_split(self):
        rows = [dict(index=i, timestamp=str(i), breakout=int(i in (1, 28)),
                     crossover=int(i in (2, 6, 33))) for i in range(55)]
        first, second = label_signals(rows)
        self.assertFalse(first["success"])
        self.assertTrue(second["success"])
        self.assertEqual(len(label_signals(rows, 0, 32)), 1)

    def test_sigma_leakage_and_gap(self):
        candles = [candle(i, price) for i, price in enumerate([100, 102, 101, 110, 112, 114])]
        rows = analyze(candles, Parameters(2, 1, 1))
        expected_mean = (math.log(102 / 100) + math.log(101 / 102)) / 2
        self.assertAlmostEqual(rows[3]["mean"], expected_mean)
        changed = candles[:3] + [candle(3, 150)] + candles[4:]
        self.assertEqual(rows[3]["upper"], analyze(changed, Parameters(2, 1, 1))[3]["upper"])
        self.assertIsNone(analyze(candles, Parameters(2, 1, 1), {3})[3]["log_return"])

    def test_sma_accuracy(self):
        rows = analyze([candle(i, i + 1) for i in range(201)], Parameters(20, 1, 1))
        self.assertIsNone(rows[198]["sma200"])
        self.assertEqual(rows[199]["sma200"], 100.5)
        self.assertEqual(rows[200]["sma200"], 101.5)


class DataTests(unittest.TestCase):
    def test_h4_aggregation_and_missing_input(self):
        candles = [candle(i, i + 100, H1) for i in range(7)]
        output, missing = aggregate_h4(candles, interval=H1, sessions=[(START, START + 2 * H4)],
                                       at=START + 2 * H4)
        self.assertEqual((output[0].open, output[0].close, output[0].volume), (100, 103, 4))
        self.assertEqual(missing, [START + 7 * H1])
        output, missing = aggregate_h4(candles, interval=H1, sessions=[(START, START + 2 * H4)],
                                       at=START + 3 * H1)
        self.assertEqual((output, missing), ([], []))

    def test_sqlite_snapshot_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            with connect(Path(folder) / "sql" / "test.sqlite") as db:
                db.execute("INSERT INTO runs VALUES ('run','a','b','{}')")
                db.execute("INSERT INTO market_snapshots VALUES ('run','M','test','hash',0)")
                source = [candle(i, i + 100, H1) for i in range(4)]
                store_candles(db, "run", "M", "H1", source)
                self.assertEqual(source, read_h1(db, "run", "M"))


if __name__ == "__main__":
    unittest.main()
