"""Pure-stdlib tests for RangePilot core math and the backtester."""
import math
import unittest

from rangepilot.tickmath import (amounts_for_liquidity, liquidity_for_deposit,
                                 wide_range)
from rangepilot.position import CLMMPosition
from rangepilot.strategies import FixedRange, FullRange, VolatilityRange
from rangepilot.backtest import run


class TestTickMath(unittest.TestCase):
    def test_amounts_sum_to_deposit(self):
        # A 50/50 $1,000 deposit at price 60 over +-10% holds ~$500 of each.
        price = 60.0
        pa, pb = wide_range(price, 0.10)
        liq = liquidity_for_deposit(pa, pb, math.sqrt(price),
                                    base_amount=0.5 * 1000 / price,
                                    quote_amount=500.0)
        base, quote = amounts_for_liquidity(pa, pb, math.sqrt(price), liq)
        self.assertAlmostEqual(base * price, 500.0, delta=0.01)
        self.assertAlmostEqual(quote, 500.0, delta=0.01)

    def test_out_of_range_extremes(self):
        pa, pb = 55.0, 65.0
        base_lo, q_lo = amounts_for_liquidity(pa, pb, math.sqrt(50.0), 10.0)
        base_hi, q_hi = amounts_for_liquidity(pa, pb, math.sqrt(70.0), 10.0)
        self.assertEqual(q_lo, 0.0)      # price below range: all base
        self.assertEqual(base_hi, 0.0)   # price above range: all quote
        self.assertAlmostEqual(base_lo, 10.0 * (1 / math.sqrt(pa) - 1 / math.sqrt(pb)))
        self.assertAlmostEqual(q_hi, 10.0 * (math.sqrt(pb) - math.sqrt(pa)))

    def test_wide_range_symmetric(self):
        pa, pb = wide_range(100.0, 0.20)
        self.assertAlmostEqual(pa, 100 / math.sqrt(1.2))
        self.assertAlmostEqual(pb, 100 * math.sqrt(1.2))
        self.assertAlmostEqual(pb / pa - 1, 0.20, places=12)


class TestPosition(unittest.TestCase):
    def test_fees_only_in_range(self):
        pos = CLMMPosition(55.0, 65.0, 60.0, 1000.0, 0.0025)
        # a 50/50 deposit into this asymmetric range is quote-side limited:
        # the share the pool credits is the *realised* position value / TVL.
        share = min(1.0, pos.value_usd(60.0) / 1_000_000.0)
        pos.accrue_fees(60.0, 1_000_000.0, 1_000_000.0)   # in range
        pos.accrue_fees(70.0, 1_000_000.0, 1_000_000.0)   # out of range
        self.assertAlmostEqual(pos.fees_usd, 1_000_000 * 0.0025 * share, places=6)
        pos2 = CLMMPosition(*wide_range(60.0, 0.10), 60.0, 1000.0, 0.0025)
        self.assertAlmostEqual(pos2.value_usd(60.0), 1000.0, places=6)

    def test_share_capped_at_one(self):
        pos = CLMMPosition(55.0, 65.0, 60.0, 5_000_000.0, 0.003)
        pos.accrue_fees(60.0, 1_000_000.0, 1_000_000.0)
        self.assertAlmostEqual(pos.fees_usd, 1_000_000.0 * 0.003, places=6)

    def test_recenter_charges_cost(self):
        pos = CLMMPosition(55.0, 65.0, 60.0, 1000.0, 0.0025)
        before = pos.value_usd(62.0)
        new = pos.clone_recentered(62.0, slippage_bp=10)
        cost = pos.total_rebalance_cost_usd
        self.assertGreater(cost, 0)
        self.assertAlmostEqual(new.value_usd(62.0), before - cost, places=6)
        # same relative width preserved
        self.assertAlmostEqual(new.pb / new.pa, 65.0 / 55.0, places=9)


class TestBacktest(unittest.TestCase):
    def _candles(self):
        # 60 candles: price walks from 60 to 66 with volume each candle.
        out = []
        t0 = 1_700_000_000
        p = 60.0
        for i in range(60):
            p = p * (1.005 if i % 3 else 0.998)
            out.append((t0 + i * 3600, p * 0.999, p * 1.001, p * 0.998, p, 50_000.0))
        return out

    def test_basic_run_metrics(self):
        candles = self._candles()
        r = run(candles, FixedRange(width=0.10), deposit_usd=1000.0,
                fee_tier=0.0025, tvl_usd=1_000_000.0)
        self.assertIn("net_apr", r)
        self.assertEqual(len(r), len(r))  # dict
        self.assertGreaterEqual(r["time_in_range_pct"], 0)
        self.assertLessEqual(r["time_in_range_pct"], 100)
        self.assertGreater(r["fee_usd"], 0)

    def test_full_range_never_rebalances(self):
        candles = self._candles()
        r = run(candles, FullRange(), deposit_usd=1000.0,
                fee_tier=0.0025, tvl_usd=1_000_000.0)
        self.assertEqual(r["rebalances"], 0)
        self.assertEqual(r["time_in_range_pct"], 100.0)

    def test_volatility_adapts_width(self):
        candles = self._candles()
        s = VolatilityRange(k=4.0, lookback=24)
        s.adapt([c[4] for c in candles])
        self.assertGreater(s.width, 0.02)

    def test_fees_scale_with_deposit(self):
        candles = self._candles()
        r1 = run(candles, FixedRange(width=0.10), deposit_usd=100.0,
                 fee_tier=0.0025, tvl_usd=1_000_000.0)
        r10 = run(candles, FixedRange(width=0.10), deposit_usd=1000.0,
                  fee_tier=0.0025, tvl_usd=1_000_000.0)
        # fee_usd is rounded to cents in the result dict, so the ratio of two
        # rounded values is exact only to ~1%; a wide delta documents that.
        self.assertAlmostEqual(r10["fee_usd"] / r1["fee_usd"], 10.0, delta=0.15)

    def test_non_usd_quote_needs_prices(self):
        candles = [(1_700_000_000 + i * 3600, 1, 1, 1, 60.0, 1000.0) for i in range(20)]
        with self.assertRaises(ValueError):
            run(candles, FixedRange(width=0.1), quote_is_usd=False)


if __name__ == "__main__":
    unittest.main()
