"""Command-line comparison of grid, DCA and buy-and-hold strategies.

Examples:
    python3 -m backtest_cli --demo
    python3 -m backtest_cli --csv examples/sample_prices.csv --capital 10000

CSV format: ts,open,high,low,close,volume (ts in unix seconds). Lines
starting with '#' are treated as comments. --demo uses a built-in
SYNTHETIC price series (seeded, not real market data).

Paper trading only. Not investment advice.
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import sys

from backtest import Candle, GridConfig, run_buy_hold, run_dca, run_grid

DEMO_START_TS = 1759276800  # 2025-10-01T00:00:00Z
HOUR = 3600


def demo_candles(hours: int = 500, seed: int = 42) -> list[Candle]:
    """SYNTHETIC hourly candles from a seeded random walk with a dip and
    a recovery, so all three strategies have something to react to."""
    rng = random.Random(seed)
    price = 100.0
    out = []
    for h in range(hours):
        drift = 0.0004
        if 150 <= h < 250:
            drift = -0.0018  # drawdown leg
        elif h >= 250:
            drift = 0.0012  # recovery leg
        shock = rng.gauss(drift, 0.008)
        open_ = price
        close = max(price * math.exp(shock), 1.0)
        high = max(open_, close) * (1 + abs(rng.gauss(0, 0.002)))
        low = min(open_, close) * (1 - abs(rng.gauss(0, 0.002)))
        volume = round(abs(rng.gauss(1000, 300)), 2)
        out.append(Candle(DEMO_START_TS + h * HOUR, round(open_, 4), round(high, 4),
                          round(low, 4), round(close, 4), volume))
        price = close
    return out


def load_csv(path: str) -> list[Candle]:
    candles = []
    with open(path, newline="", encoding="utf-8") as f:
        rows = [line for line in f if not line.startswith("#")]
    reader = csv.DictReader(rows)
    required = {"ts", "open", "high", "low", "close", "volume"}
    if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
        raise ValueError(f"CSV must have header: {','.join(sorted(required))}")
    for row in reader:
        candles.append(Candle(
            ts=int(float(row["ts"])),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=float(row["volume"]),
        ))
    if not candles:
        raise ValueError(f"no candles found in {path}")
    return candles


def format_table(results: list) -> str:
    header = (f"{'strategy':<28} {'final $':>10} {'return %':>9} "
              f"{'max DD %':>9} {'trades':>7} {'fees $':>8} {'breaker':>8}")
    lines = [header, "-" * len(header)]
    for r in results:
        lines.append(
            f"{r.strategy:<28} {r.final_equity:>10.2f} {r.total_return_pct:>9.2f} "
            f"{r.max_drawdown_pct:>9.2f} {r.trades:>7} {r.fees_paid:>8.2f} "
            f"{r.breaker_events:>8}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true",
                        help="use the built-in synthetic demo series")
    source.add_argument("--csv", metavar="PATH", help="read candles from a CSV file")
    parser.add_argument("--capital", type=float, default=10000.0)
    parser.add_argument("--band", type=float, default=0.40, help="grid band, e.g. 0.40 = ±40%")
    parser.add_argument("--grids", type=int, default=20)
    parser.add_argument("--per-grid", type=float, default=150.0, help="USD per grid buy")
    parser.add_argument("--fee", type=float, default=0.0025, help="fee rate per side")
    parser.add_argument("--daily", type=float, default=50.0, help="DCA USD per day")
    args = parser.parse_args(argv)

    try:
        if args.demo:
            candles = demo_candles()
            print("data: SYNTHETIC demo series (seeded random walk, not real market data)")
        else:
            candles = load_csv(args.csv)
            print(f"data: {args.csv} ({len(candles)} candles)")
        cfg = GridConfig(band_pct=args.band, grids=args.grids,
                         per_grid_usd=args.per_grid, fee_rate=args.fee)
        results = [
            run_grid(candles, args.capital, cfg),
            run_dca(candles, args.capital, daily_usd=args.daily, fee_rate=args.fee),
            run_buy_hold(candles, args.capital, fee_rate=args.fee),
        ]
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    print(f"capital: ${args.capital:,.2f}   candles: {len(candles)}")
    print(format_table(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
