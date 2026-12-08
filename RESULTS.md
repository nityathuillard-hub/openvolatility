# H4 volatility calibration results

The reference run covers 1 February 2025 through 8 December 2026 at 00:00 UTC, with an exclusive end date. The last 30% of observations per instrument were reserved for holdout evaluation. A hit is a volatility breakout followed by the next same-direction crossing of the 200-period simple moving average within 2–15 complete H4 bars.

| Market | H4 bars | Estimation window | Standard deviations | Latest estimated H4 return range | Holdout hits / alerts |
| --- | ---: | ---: | ---: | ---: | ---: |
| NVIDIA (NVDA) | 459 | 120 | 1.5 | −5.17% to +4.83% | 3 / 8 |
| Bitcoin (BTC-USD) | 3,999 | 60 | 2.0 | −4.80% to +4.23% | 6 / 73 |
| Gold futures (GC=F) | 2,295 | 20 | 1.0 | −0.71% to +1.12% | 15 / 144 |
| Silver futures (SI=F) | 2,295 | 40 | 1.0 | −1.80% to +1.81% | 9 / 122 |
| WTI crude oil futures (CL=F) | 2,253 | 40 | 1.0 | −1.03% to +1.15% | 31 / 127 |

The reported bands are model estimates at the last available observation, not live forecasts. NVIDIA's holdout has only eight evaluated alerts and two eligible crossings. The results describe a historical association under the chosen model and calendar. No trades were simulated.

See the [README](README.md) for commands to download data through OpenBB, run the analysis and recreate the local SQLite database. Provider price histories and individual event records are outside this public summary. Yahoo's rolling retention can limit retrieval of the original dates. Six unit tests passed against the published source. An offline rerun using the original local snapshot reproduced the exported results byte for byte.
