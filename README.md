# OpenVolatility

OpenVolatility is a Python research program that calibrates a volatility band for each of five markets and evaluates whether a close outside that band precedes a same-direction SMA200 crossing by **2–15 complete H4 candles**, inclusive. It writes the OpenBB snapshots and analysis to SQLite. It simulates no trades.

| Market | Yahoo symbol | OpenBB Python route |
| --- | --- | --- |
| NVIDIA | NVDA | `obb.equity.price.historical` |
| Bitcoin in USD | BTC-USD | `obb.crypto.price.historical` |
| Gold futures | GC=F | `obb.derivatives.futures.historical` |
| Silver futures | SI=F | `obb.derivatives.futures.historical` |
| WTI crude oil futures | CL=F | `obb.derivatives.futures.historical` |

## Run the analysis

Use Python 3.12. The exact dependency constraints from the reference run are in `constraints-py312.txt`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints-py312.txt '.[openbb]'
openvolatility --start 2025-02-01 --end 2026-12-08
```

On Windows, activate with `.venv\Scripts\Activate.ps1`. Run with `--markets NVDA` to select one instrument. The end date is exclusive at midnight UTC. Yahoo's rolling intraday retention means a future fresh download may no longer cover this span. Use the original local snapshot for an exact repeat, or supply newer dates for a fresh analysis.

```sh
openvolatility --start 2025-02-01 --end 2026-12-08 --offline
PYTHONPATH=src python -m unittest discover -s tests
```

The offline option reads the same snapshots from `sql/openvolatility.sqlite` and reruns all calculations without contacting a data provider. Repeated extraction with the same settings also reuses stored market snapshots. Choose a new `--database` path when you deliberately want a fresh download.

## Method

1. Request hourly OHLCV through OpenBB v4 using its yfinance adapter. For this pinned adapter, naive timestamps use New York time for US equity and futures and UTC for Bitcoin. Python clips observations to the exact requested UTC span because the adapter can extend its intraday request upstream.
2. Anchor H4 intervals to each exchange session opening, or UTC midnight for Bitcoin. The program discards partial H4 slots and slots with missing input hours. OHLCV is aggregated from the four hourly bars. For NVIDIA's regular 6.5-hour session, this yields one full H4 bar per standard day and discards the last 2.5 hours. Futures calendars account for regular closures and their available holiday schedule. Missing expected slots break the event-matching interval. The moving average uses the last 200 observed full bars, and the volatility estimate uses valid one-period returns without treating a missing interval as a one-bar return; this can span more scheduled slots than the nominal window.
3. Calculate log close-to-close returns. For windows of 20, 40, 60 and 120 valid H4 returns, compare the next return to the historical mean plus or minus 1, 1.5, 2, 2.5 or 3 sample standard deviations. Exclude the tested return from its own estimate. A strict exceedance generates a directional event.
4. For each event, look for the next crossing of the SMA200 in the same direction after the event and within the contiguous segment and chronological partition. A lead of 1 or more than 15 fails the rule. Opposite-direction crossings do not qualify. Windows near partition edges and gaps are trimmed for scoring so that there is time to observe both events and crossings.
5. Select parameters by the harmonic mean of event precision and the fraction of distinct eligible SMA200 crossings detected. Require at least 10 scored calibration events and one hit. The earliest 70% of observed bars are used to select parameters independently for each market. Break ties by precision, hit count, then smaller window and sigma multiplier. Evaluate only the selected parameters on the final 30%. Test observations do not influence selection.
6. Compute the latest model interval as simple percentage returns using `100 × (exp(log_bound) − 1)`. The interval is a statistical estimate conditioned on the last stored observations. It is neither a forward price guarantee nor an estimate of the probability of a reversal.

## Outputs

- `sql/openvolatility.sqlite` stores run parameters, provider, H1 and H4 observations, a SHA-256 for each H1 snapshot, calibration grid and matched-event records. The schema is in `src/openvolatility/storage.py`.
- `results/results.csv` contains market-level ranges, sample counts and holdout metrics. `results/results.json` includes the calibration grid and individual event labels. Stored events include edge observations that the summary metrics exclude.
- Continuous futures can jump around contract rolls. Short holdout samples and multiple parameter trials limit the evidence. A moving-average cross is the explicit research target and is an imperfect proxy for a trend reversal.

## Data and licensing

This program is MIT-licensed. The pinned [OpenBB v4](https://pypi.org/project/openbb/4.5.0/) distribution and [provider adapter](https://pypi.org/project/openbb-yfinance/1.5.0/) are separate optional AGPL-3.0-only installations and retain their upstream terms. This project distributes only its own MIT source. If distributing a combined work that includes OpenBB, comply with the upstream AGPL terms. [yfinance](https://github.com/ranaroussi/yfinance) is Apache-2.0 and its maintainers describe the Yahoo Finance interface as intended for personal use. The [calendar library](https://github.com/rsheftel/pandas_market_calendars) is MIT. Package licenses do not grant rights to redistribute Yahoo data. This repository excludes downloaded prices, SQLite snapshots and generated experiment output. Consult [Yahoo's terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) before reusing provider data. No API key was required for the reference run. Provider availability and limits can change.

The equity, crypto and futures routes are documented by [OpenBB](https://docs.openbb.co/odp/v4/python/reference/derivatives/futures/historical).
