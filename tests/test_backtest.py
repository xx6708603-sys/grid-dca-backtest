"""Unit tests for backtest.py. All data is constructed in-memory; no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from backtest import Candle, GridConfig, run_buy_hold, run_dca, run_grid

HOUR = 3600
DAY = 86400
T0 = 1759276800  # 2025-10-01T00:00:00Z (a UTC day boundary)


def candles_from_closes(closes, start_ts=T0, step=HOUR):
    """Build candles with high/low = close (no intra-candle range)."""
    return [
        Candle(start_ts + i * step, c, c, c, c, 0.0)
        for i, c in enumerate(closes)
    ]


def flat(n=100, price=100.0):
    return candles_from_closes([price] * n)


def rising(n=100, start=100.0, step_pct=0.005):
    return candles_from_closes([start * (1 + step_pct) ** i for i in range(n)])


def falling(n=200, start=100.0, step_pct=-0.01):
    return candles_from_closes([start * (1 + step_pct) ** i for i in range(n)])


def oscillating(n=200, center=100.0, amplitude=10.0, period=20):
    closes = []
    for i in range(n):
        phase = (i % period) / period
        closes.append(center + amplitude * (1 - 4 * abs(phase - 0.5)))
    return candles_from_closes(closes)


class TestFlatMarket(unittest.TestCase):
    def test_grid_makes_no_trades_and_keeps_capital(self):
        result = run_grid(flat(), 10000.0, GridConfig())
        self.assertEqual(result.trades, 0)
        self.assertEqual(result.fees_paid, 0.0)
        self.assertEqual(result.final_equity, 10000.0)
        self.assertEqual(result.total_return_pct, 0.0)

    def test_buy_hold_flat_loses_only_the_entry_fee(self):
        result = run_buy_hold(flat(), 10000.0, fee_rate=0.0025)
        self.assertAlmostEqual(result.final_equity, 10000.0 * (1 - 0.0025), places=2)
        self.assertAlmostEqual(result.fees_paid, 25.0, places=2)


class TestRisingMarket(unittest.TestCase):
    def test_buy_hold_return_is_exact(self):
        candles = candles_from_closes([100.0, 105.0, 110.0])
        result = run_buy_hold(candles, 1000.0, fee_rate=0.0)
        self.assertEqual(result.final_equity, 1100.0)
        self.assertEqual(result.total_return_pct, 10.0)

    def test_buy_hold_with_fee(self):
        candles = candles_from_closes([100.0, 110.0])
        result = run_buy_hold(candles, 1000.0, fee_rate=0.01)
        # qty = 990/100 = 9.9; final = 9.9 * 110 = 1089
        self.assertAlmostEqual(result.final_equity, 1089.0, places=2)
        self.assertAlmostEqual(result.fees_paid, 10.0, places=2)

    def test_buy_hold_beats_dca_in_steady_rise(self):
        candles = rising()
        hold = run_buy_hold(candles, 10000.0)
        dca = run_dca(candles, 10000.0, daily_usd=50.0)
        self.assertGreater(hold.total_return_pct, dca.total_return_pct)


class TestFallingMarket(unittest.TestCase):
    def test_grid_loses_less_than_buy_hold(self):
        candles = falling()
        grid = run_grid(candles, 10000.0, GridConfig())
        hold = run_buy_hold(candles, 10000.0)
        self.assertLess(hold.total_return_pct, -80.0)
        self.assertGreater(grid.total_return_pct, hold.total_return_pct)

    def test_dca_buys_cheaper_than_first_price(self):
        candles = falling(n=24 * 30)
        dca = run_dca(candles, 10000.0, daily_usd=100.0)
        hold = run_buy_hold(candles, 10000.0)
        self.assertGreater(dca.total_return_pct, hold.total_return_pct)


class TestOscillatingMarket(unittest.TestCase):
    def test_grid_trades_and_profits_before_fees(self):
        candles = oscillating()
        cfg = GridConfig(band_pct=0.2, grids=10, per_grid_usd=200.0, fee_rate=0.0)
        result = run_grid(candles, 10000.0, cfg)
        self.assertGreater(result.buys, 0)
        self.assertGreater(result.sells, 0)
        self.assertGreater(result.final_equity, 10000.0)

    def test_grid_beats_buy_hold_when_price_ends_flat(self):
        candles = oscillating()
        cfg = GridConfig(band_pct=0.2, grids=10, per_grid_usd=200.0, fee_rate=0.0)
        grid = run_grid(candles, 10000.0, cfg)
        hold = run_buy_hold(candles, 10000.0, fee_rate=0.0)
        self.assertGreater(grid.total_return_pct, hold.total_return_pct)


class TestFees(unittest.TestCase):
    def test_higher_fees_reduce_grid_profit(self):
        candles = oscillating()
        free = run_grid(candles, 10000.0,
                        GridConfig(band_pct=0.2, grids=10, per_grid_usd=200.0, fee_rate=0.0))
        pricey = run_grid(candles, 10000.0,
                          GridConfig(band_pct=0.2, grids=10, per_grid_usd=200.0, fee_rate=0.02))
        self.assertEqual(free.fees_paid, 0.0)
        self.assertGreater(pricey.fees_paid, 0.0)
        self.assertLess(pricey.final_equity, free.final_equity)

    def test_fees_actually_deducted_from_equity(self):
        candles = candles_from_closes([100.0, 90.0, 100.0])
        free = run_grid(candles, 10000.0,
                        GridConfig(band_pct=0.2, grids=4, per_grid_usd=1000.0, fee_rate=0.0))
        with_fee = run_grid(candles, 10000.0,
                            GridConfig(band_pct=0.2, grids=4, per_grid_usd=1000.0, fee_rate=0.01))
        self.assertGreater(with_fee.fees_paid, 0.0)
        # Same trades, so the fee run must end lower by at least the fees paid
        # (buy fees also shrink the quantity later sold, so the gap is >= fees).
        self.assertLess(with_fee.final_equity, free.final_equity)
        self.assertGreaterEqual(free.final_equity - with_fee.final_equity,
                                with_fee.fees_paid - 0.01)


class TestCircuitBreaker(unittest.TestCase):
    def _crash_then_recover(self):
        # 10 flat days at 100, 10 days stepping down to 40, 10 days back to 100.
        closes = [100.0] * 240
        for i in range(1, 11):
            closes += [100.0 - 6.0 * i] * 24
        for i in range(1, 11):
            closes += [40.0 + 6.0 * i] * 24
        return candles_from_closes(closes)

    def test_breaker_trips_and_pauses_dca_buys(self):
        # Truncate at the bottom of the crash (day 20): half the capital is
        # invested by then, so equity at price 40 is ~70% and the breaker
        # must have paused buys. Without a breaker all 20 daily buys happen.
        candles = self._crash_then_recover()[: 20 * 24]
        with_breaker = run_dca(candles, 10000.0, daily_usd=500.0, fee_rate=0.0)
        without = run_dca(candles, 10000.0, daily_usd=500.0, fee_rate=0.0,
                          breaker_ratio=0.01, resume_ratio=0.02)
        self.assertGreaterEqual(with_breaker.breaker_events, 1)
        self.assertLess(with_breaker.buys, without.buys)

    def test_breaker_resumes_after_recovery(self):
        candles = self._crash_then_recover()
        at_bottom = run_dca(candles[: 20 * 24], 10000.0, daily_usd=500.0, fee_rate=0.0)
        full = run_dca(candles, 10000.0, daily_usd=500.0, fee_rate=0.0)
        # Recovery lifts equity back above 85%, so buys resume after the bottom.
        self.assertGreater(full.buys, at_bottom.buys)

    def test_grid_breaker_trips_in_deep_fall(self):
        # Large per-grid size so most capital is deployed before the fall
        # carries equity under the 80% breaker line.
        cfg = GridConfig(per_grid_usd=900.0)
        result = run_grid(falling(n=300), 10000.0, cfg)
        self.assertGreaterEqual(result.breaker_events, 1)


class TestDca(unittest.TestCase):
    def test_buy_count_equals_number_of_days(self):
        candles = candles_from_closes([100.0] * (24 * 10))  # 10 UTC days
        result = run_dca(candles, 10000.0, daily_usd=50.0, fee_rate=0.0)
        self.assertEqual(result.buys, 10)
        self.assertEqual(result.trades, 10)

    def test_dca_stops_when_cash_runs_out(self):
        candles = candles_from_closes([100.0] * (24 * 10))
        result = run_dca(candles, 120.0, daily_usd=50.0, fee_rate=0.0)
        self.assertEqual(result.buys, 2)  # only $120 available


class TestMetrics(unittest.TestCase):
    def test_equity_curve_length_matches_candles(self):
        for candles in (flat(), rising(), falling(), oscillating()):
            for result in (
                run_grid(candles, 10000.0, GridConfig()),
                run_dca(candles, 10000.0),
                run_buy_hold(candles, 10000.0),
            ):
                self.assertEqual(len(result.equity_curve), len(candles))

    def test_max_drawdown_known_sequence(self):
        # Buy at 100, peak 120, trough 60 => max drawdown -50%.
        candles = candles_from_closes([100.0, 120.0, 60.0, 90.0])
        result = run_buy_hold(candles, 1000.0, fee_rate=0.0)
        self.assertEqual(result.max_drawdown_pct, -50.0)

    def test_max_drawdown_zero_when_monotonic_up(self):
        result = run_buy_hold(rising(), 10000.0, fee_rate=0.0)
        self.assertEqual(result.max_drawdown_pct, 0.0)


class TestValidation(unittest.TestCase):
    def test_empty_candles_raise(self):
        with self.assertRaises(ValueError):
            run_grid([], 10000.0, GridConfig())
        with self.assertRaises(ValueError):
            run_dca([], 10000.0)
        with self.assertRaises(ValueError):
            run_buy_hold([], 10000.0)

    def test_single_candle_is_handled(self):
        candles = candles_from_closes([100.0])
        self.assertEqual(run_buy_hold(candles, 1000.0, fee_rate=0.0).final_equity, 1000.0)
        self.assertEqual(run_grid(candles, 1000.0, GridConfig()).trades, 0)
        self.assertEqual(run_dca(candles, 1000.0, daily_usd=50.0).buys, 1)

    def test_bad_capital_and_prices_raise(self):
        with self.assertRaises(ValueError):
            run_buy_hold(flat(), 0.0)
        with self.assertRaises(ValueError):
            run_buy_hold(candles_from_closes([100.0, 0.0]), 1000.0)
        with self.assertRaises(ValueError):
            run_dca(flat(), -5.0)

    def test_grid_config_validation(self):
        with self.assertRaises(ValueError):
            GridConfig(band_pct=0.0)
        with self.assertRaises(ValueError):
            GridConfig(band_pct=1.0)
        with self.assertRaises(ValueError):
            GridConfig(grids=0)
        with self.assertRaises(ValueError):
            GridConfig(per_grid_usd=-1.0)
        with self.assertRaises(ValueError):
            GridConfig(fee_rate=1.0)
        with self.assertRaises(ValueError):
            GridConfig(fee_rate=-0.1)

    def test_fee_and_breaker_validation(self):
        with self.assertRaises(ValueError):
            run_dca(flat(), 10000.0, fee_rate=1.5)
        with self.assertRaises(ValueError):
            run_dca(flat(), 10000.0, daily_usd=0.0)
        with self.assertRaises(ValueError):
            run_grid(flat(), 10000.0, GridConfig(),
                     breaker_ratio=0.85, resume_ratio=0.80)


if __name__ == "__main__":
    unittest.main()
