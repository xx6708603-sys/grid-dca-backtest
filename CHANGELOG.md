# Changelog

All notable changes to this project are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-08

### Added

- `backtest.py`: `Candle`, validated `GridConfig`, and three strategies
  sharing one `BacktestResult` type — `run_grid` (buy on down-cross,
  sell one level up), `run_dca` (fixed USD per UTC day), and
  `run_buy_hold`.
- Per-side fee charging on every trade and a hysteresis circuit breaker
  (pause buys below 80% of initial equity, resume at 85%; configurable).
- Up-front input validation: empty candles, non-positive capital or
  prices, out-of-range fees, and inverted breaker ratios raise
  `ValueError`.
- `backtest_cli.py`: strategy comparison table from a CSV file or the
  built-in synthetic `--demo` series.
- `examples/sample_prices.csv`: 500 hourly synthetic candles (labeled,
  regenerable via `examples/generate_sample.py`).
- 24 unit tests covering flat/rising/falling/oscillating markets, fee
  sensitivity, breaker trip and resume, known-drawdown verification,
  equity-curve length, and boundary inputs.
