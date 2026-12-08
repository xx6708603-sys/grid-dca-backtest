"""Minimal grid / DCA / buy-and-hold backtester. Standard library only.

Paper trading only: spot, long-only, no leverage. Fills are optimistic —
a grid level fills whenever a candle's range touches it, with no slippage
or liquidity limits — so treat results as an upper bound, not a promise.

Strategies:
- run_grid: buy one lot when price crosses down through a grid level,
  sell the lot when price reaches the next level up.
- run_dca: buy a fixed USD amount once per UTC day.
- run_buy_hold: buy once at the first close, hold to the end.

All strategies charge `fee_rate` on each side of a trade. Grid and DCA
support a circuit breaker: when equity falls below `breaker_ratio` of
initial capital (default 80%), new buys pause until equity recovers to
`resume_ratio` (default 85%). Buy-and-hold accepts the same parameters
for a uniform API but never buys after entry, so the breaker is a no-op
there. Sells are never blocked by the breaker.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

SECONDS_PER_DAY = 86400


@dataclass
class Candle:
    ts: int  # unix seconds
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class GridConfig:
    band_pct: float = 0.40  # grid spans anchor * (1 +/- band_pct)
    grids: int = 20  # number of grid intervals
    per_grid_usd: float = 150.0  # USD spent per grid buy
    fee_rate: float = 0.0025  # fee per side (0.25%)

    def __post_init__(self):
        if not 0 < self.band_pct < 1:
            raise ValueError(f"band_pct must be in (0, 1), got {self.band_pct}")
        if not isinstance(self.grids, int) or self.grids < 1:
            raise ValueError(f"grids must be a positive int, got {self.grids!r}")
        if self.per_grid_usd <= 0:
            raise ValueError(f"per_grid_usd must be > 0, got {self.per_grid_usd}")
        _validate_fee_rate(self.fee_rate)


@dataclass
class BacktestResult:
    strategy: str
    initial_usd: float
    final_equity: float
    total_return_pct: float
    max_drawdown_pct: float
    trades: int
    fees_paid: float
    breaker_events: int
    equity_curve: list = field(default_factory=list)  # [[ts, equity], ...]
    buys: int = 0
    sells: int = 0


def _validate_fee_rate(fee_rate: float) -> None:
    if not 0 <= fee_rate < 1:
        raise ValueError(f"fee_rate must be in [0, 1), got {fee_rate}")


def _validate_breaker(breaker_ratio: float, resume_ratio: float) -> None:
    if not 0 < breaker_ratio < 1:
        raise ValueError(f"breaker_ratio must be in (0, 1), got {breaker_ratio}")
    if resume_ratio <= breaker_ratio:
        raise ValueError(
            f"resume_ratio ({resume_ratio}) must exceed breaker_ratio ({breaker_ratio})"
        )


def _validate_inputs(candles: list[Candle], capital: float) -> None:
    if not candles:
        raise ValueError("candles must not be empty")
    if capital <= 0:
        raise ValueError(f"capital must be > 0, got {capital}")
    for c in candles:
        if c.close <= 0 or c.high <= 0 or c.low <= 0:
            raise ValueError(f"candle prices must be > 0 at ts={c.ts}")


def _max_drawdown_pct(curve: list) -> float:
    peak = -math.inf
    worst = 0.0
    for _, equity in curve:
        peak = max(peak, equity)
        if peak > 0:
            worst = min(worst, equity / peak - 1.0)
    return round(worst * 100.0, 2)


def _finish(strategy: str, capital: float, curve: list, trades: int,
            fees: float, breaker_events: int, buys: int, sells: int) -> BacktestResult:
    final = curve[-1][1]
    return BacktestResult(
        strategy=strategy,
        initial_usd=capital,
        final_equity=final,
        total_return_pct=round((final / capital - 1.0) * 100.0, 2),
        max_drawdown_pct=_max_drawdown_pct(curve),
        trades=trades,
        fees_paid=round(fees, 2),
        breaker_events=breaker_events,
        equity_curve=curve,
        buys=buys,
        sells=sells,
    )


class _Breaker:
    """Hysteresis circuit breaker: trips below breaker_ratio, resumes at resume_ratio."""

    def __init__(self, capital: float, breaker_ratio: float, resume_ratio: float):
        self.capital = capital
        self.breaker_ratio = breaker_ratio
        self.resume_ratio = resume_ratio
        self.on = False
        self.events = 0

    def update(self, equity: float) -> None:
        if not self.on and equity < self.capital * self.breaker_ratio:
            self.on = True
            self.events += 1
        elif self.on and equity >= self.capital * self.resume_ratio:
            self.on = False


def run_grid(candles: list[Candle], capital: float, cfg: GridConfig,
             breaker_ratio: float = 0.80, resume_ratio: float = 0.85) -> BacktestResult:
    """Grid strategy anchored at the first candle's close.

    Levels are evenly spaced across anchor * (1 +/- band_pct). A buy fills
    at level i when the previous close was above the level and the candle
    low touches it; that lot sells when a later candle high reaches
    level i+1. At most one lot per level is held at a time.

    Returns a BacktestResult whose equity_curve has one [ts, equity] entry
    per candle. Raises ValueError for empty candles, non-positive capital
    or prices, or invalid breaker ratios.
    """
    _validate_inputs(candles, capital)
    _validate_breaker(breaker_ratio, resume_ratio)

    anchor = candles[0].close
    lo = anchor * (1 - cfg.band_pct)
    step = (2 * anchor * cfg.band_pct) / cfg.grids
    levels = [lo + step * i for i in range(cfg.grids + 1)]

    cash = capital
    lots: dict[int, float] = {}  # level index -> quantity held
    fees = 0.0
    buys = sells = 0
    breaker = _Breaker(capital, breaker_ratio, resume_ratio)
    curve = []
    prev_close = candles[0].close

    for c in candles:
        breaker.update(cash + sum(q * c.close for q in lots.values()))

        # Sells first: a lot bought at level i sells at level i+1.
        for i in sorted(list(lots.keys())):
            if i + 1 <= cfg.grids and c.high >= levels[i + 1]:
                qty = lots.pop(i)
                proceeds = qty * levels[i + 1]
                fee = proceeds * cfg.fee_rate
                cash += proceeds - fee
                fees += fee
                sells += 1

        # Buys: price crossed down through level i during this candle.
        if not breaker.on:
            for i in range(cfg.grids):  # top level has no sell target above it
                if i in lots:
                    continue
                if prev_close > levels[i] >= c.low and cash >= cfg.per_grid_usd:
                    fee = cfg.per_grid_usd * cfg.fee_rate
                    lots[i] = (cfg.per_grid_usd - fee) / levels[i]
                    cash -= cfg.per_grid_usd
                    fees += fee
                    buys += 1

        prev_close = c.close
        curve.append([c.ts, round(cash + sum(q * c.close for q in lots.values()), 2)])

    return _finish(
        f"grid ±{cfg.band_pct * 100:g}% / {cfg.grids} grids",
        capital, curve, buys + sells, fees, breaker.events, buys, sells,
    )


def run_dca(candles: list[Candle], capital: float, daily_usd: float = 50.0,
            fee_rate: float = 0.0025, breaker_ratio: float = 0.80,
            resume_ratio: float = 0.85) -> BacktestResult:
    """Buy `daily_usd` once per UTC day at that day's first close.

    Buys pause while the circuit breaker is on and stop when cash runs
    out. Returns a BacktestResult; raises ValueError for invalid candles,
    capital, daily_usd, fee_rate or breaker ratios.
    """
    _validate_inputs(candles, capital)
    _validate_fee_rate(fee_rate)
    _validate_breaker(breaker_ratio, resume_ratio)
    if daily_usd <= 0:
        raise ValueError(f"daily_usd must be > 0, got {daily_usd}")

    cash = capital
    qty = 0.0
    fees = 0.0
    buys = 0
    breaker = _Breaker(capital, breaker_ratio, resume_ratio)
    curve = []
    last_day = None

    for c in candles:
        breaker.update(cash + qty * c.close)
        day = c.ts // SECONDS_PER_DAY
        if day != last_day:
            last_day = day
            if not breaker.on and cash >= daily_usd:
                fee = daily_usd * fee_rate
                qty += (daily_usd - fee) / c.close
                cash -= daily_usd
                fees += fee
                buys += 1
        curve.append([c.ts, round(cash + qty * c.close, 2)])

    return _finish(
        f"DCA ${daily_usd:g}/day", capital, curve, buys, fees,
        breaker.events, buys, 0,
    )


def run_buy_hold(candles: list[Candle], capital: float, fee_rate: float = 0.0025,
                 breaker_ratio: float = 0.80, resume_ratio: float = 0.85) -> BacktestResult:
    """Buy with all capital at the first close and hold. The breaker
    parameters are validated for API uniformity but have no effect: there
    are no later buys to pause.

    Returns a BacktestResult; raises ValueError for invalid candles,
    capital, fee_rate or breaker ratios.
    """
    _validate_inputs(candles, capital)
    _validate_fee_rate(fee_rate)
    _validate_breaker(breaker_ratio, resume_ratio)

    fee = capital * fee_rate
    qty = (capital - fee) / candles[0].close
    curve = [[c.ts, round(qty * c.close, 2)] for c in candles]
    return _finish("buy & hold", capital, curve, 1, fee, 0, 1, 0)
