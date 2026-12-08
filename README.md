# grid-dca-backtest

A minimal, dependency-free backtester that compares grid trading, DCA,
and buy-and-hold on the same candle series — with per-side fees and a
drawdown circuit breaker.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)
![Tests](https://img.shields.io/badge/tests-24%20passing-brightgreen)

> ⚠️ **Paper trading only — not investment advice.** Backtest results
> describe the past under optimistic fill assumptions; they do not
> predict future returns.

## Highlights

- **Three strategies, one interface** — `run_grid`, `run_dca`, and
  `run_buy_hold` all return the same `BacktestResult` (final equity,
  return %, max drawdown %, trades, fees paid, breaker events, equity
  curve).
- **Realistic cost & risk controls** — per-side fees on every trade and
  a hysteresis circuit breaker (pauses buys below 80% of initial
  equity, resumes at 85%; both ratios configurable).
- **Zero dependencies** — Python 3.10+ standard library only.
- **CLI included** — compare all three strategies on a CSV file or the
  built-in demo series in one command.
- **24 tests** across flat, rising, falling, and oscillating markets,
  fee sensitivity, breaker trip/resume, known-drawdown verification,
  and input validation.

## Install

Requires Python 3.10+. There is nothing to install:

```bash
git clone https://github.com/<your-username>/grid-dca-backtest.git
cd grid-dca-backtest
python3 -m unittest discover -s tests -v   # optional sanity check
```

## Usage

Run the built-in demo (a **synthetic** seeded price series — not real
market data):

```bash
$ python3 -m backtest_cli --demo
data: SYNTHETIC demo series (seeded random walk, not real market data)
capital: $10,000.00   candles: 500
strategy                        final $  return %  max DD %  trades   fees $  breaker
-------------------------------------------------------------------------------------
grid ±40% / 20 grids           10062.38      0.62     -0.41      27    10.30        0
DCA $50/day                    10078.48      0.78     -1.14      21     2.62        0
buy & hold                     11549.12     15.49    -13.56       1    25.00        0
```

Or backtest your own candles from CSV (`ts,open,high,low,close,volume`,
`ts` in unix seconds; `#` lines are comments):

```bash
python3 -m backtest_cli --csv examples/sample_prices.csv \
    --capital 10000 --band 0.4 --grids 20 --per-grid 150 --fee 0.0025 --daily 50
```

`examples/sample_prices.csv` is a 500-row hourly **synthetic** sample
(regenerate it with `python3 examples/generate_sample.py`).

As a library:

```python
from backtest import Candle, GridConfig, run_grid, run_dca, run_buy_hold

candles = [Candle(ts=1759276800, open=100, high=101, low=99, close=100.5), ...]
result = run_grid(candles, capital=10_000, cfg=GridConfig(band_pct=0.4, grids=20))
print(result.total_return_pct, result.max_drawdown_pct, result.trades)
```

## API reference

| Function | Description |
| --- | --- |
| `run_grid(candles, capital, cfg, breaker_ratio=0.80, resume_ratio=0.85)` | Buy a lot when price crosses down through a grid level; sell it one level up. Grid spans `anchor × (1 ± band_pct)` around the first close. |
| `run_dca(candles, capital, daily_usd=50, fee_rate=0.0025, ...)` | Buy a fixed USD amount once per UTC day at the day's first close. |
| `run_buy_hold(candles, capital, fee_rate=0.0025, ...)` | Buy once at the first close, hold. Breaker params accepted for API uniformity (no later buys to pause). |
| `GridConfig(band_pct, grids, per_grid_usd, fee_rate)` | Validated grid parameters; invalid values raise `ValueError`. |
| `Candle(ts, open, high, low, close, volume=0)` | One OHLCV bar; `ts` in unix seconds. |

`BacktestResult` fields: `strategy`, `initial_usd`, `final_equity`,
`total_return_pct`, `max_drawdown_pct`, `trades`, `fees_paid`,
`breaker_events`, `equity_curve` (one `[ts, equity]` per candle), plus
`buys`/`sells` counts.

All inputs are validated up front: empty candle lists, non-positive
capital or prices, out-of-range fees, and inverted breaker ratios raise
`ValueError` instead of producing meaningless curves.

## Limitations

- **Paper trading only — not investment advice.** Past performance in a
  backtest does not guarantee future results.
- **Optimistic fills.** A grid level fills whenever a candle's range
  touches it, at exactly the level price. Slippage, partial fills,
  liquidity depth, and exchange downtime are **not modeled**, so live
  results would be worse.
- **Synthetic example data.** The `--demo` series and
  `examples/sample_prices.csv` are seeded random walks, labeled
  synthetic. Bring your own CSV for meaningful analysis.
- **Spot, long-only, single asset.** No leverage, shorting, funding
  rates, or portfolio effects.
- **DCA day boundary is UTC** (`ts // 86400`); candle timestamps are
  assumed to be unix seconds.
- Grid lots still open at the end are marked to market at the last
  close, not force-sold.

## Roadmap

- Slippage model (fixed bps or volume-based) for less optimistic fills.
- Short-side and symmetric grid variants.
- Walk-forward / parameter-sweep helpers with overfitting warnings.
- Equity-curve export (CSV/JSON) from the CLI.
- Additional metrics: Sharpe ratio, win rate, average holding time.

## License

MIT — see [LICENSE](LICENSE).
