"""A single CLMM LP position and its value / fee accounting."""
import math
from .tickmath import amounts_for_liquidity, liquidity_for_deposit


class CLMMPosition:
    """A concentrated-liquidity position over [pa, pb].

    Fees are tracked in USD. The fee model is the standard proportional-share
    approximation: each candle the position earns

        fee_tier * candle_volume_usd * (position_value_usd / pool_tvl_usd)

    whenever price is inside the range, and nothing when it is not. The share
    is capped at 1 to keep degenerate inputs honest. Pool TVL is taken from
    the pool snapshot and held constant over the backtest window; the model
    documents this (see README).
    """

    def __init__(self, pa: float, pb: float, price: float,
                 deposit_usd: float, fee_tier: float):
        if fee_tier <= 0 or fee_tier >= 1:
            raise ValueError("fee_tier is a fraction, e.g. 0.0025")
        self.pa, self.pb = pa, pb
        self.fee_tier = fee_tier
        self.liq = liquidity_for_deposit(
            pa, pb, math.sqrt(price),
            base_amount=0.5 * deposit_usd / price,
            quote_amount=0.5 * deposit_usd,
        )
        self.deposit_usd = deposit_usd
        self.fees_usd = 0.0
        self._rebalance_cost_usd = 0.0

    # -- accounting ---------------------------------------------------
    def in_range(self, price: float) -> bool:
        return self.pa <= price <= self.pb

    def amounts(self, price: float) -> tuple:
        return amounts_for_liquidity(self.pa, self.pb, math.sqrt(price), self.liq)

    def value_usd(self, base_price_usd: float) -> float:
        base_amt, quote_amt = self.amounts(base_price_usd)
        return base_amt * base_price_usd + quote_amt

    def accrue_fees(self, price: float, volume_usd: float, tvl_usd: float):
        if not self.in_range(price) or volume_usd <= 0 or tvl_usd <= 0:
            return
        pos_val = self.value_usd(price)
        share = min(1.0, pos_val / tvl_usd)
        self.fees_usd += volume_usd * self.fee_tier * share

    def split_50_50(self, price: float, deposit_usd: float):
        return liquidity_for_deposit(
            self.pa, self.pb, math.sqrt(price),
            base_amount=0.5 * deposit_usd / price,
            quote_amount=0.5 * deposit_usd,
        )

    def clone_recentered(self, price: float, quote_price_usd: float = 1.0,
                         slippage_bp: float = 0.0):
        """Close this position and reopen a new one with the same range width
        centred on the current price. Returns the new position and charges the
        swap cost of converting one side into the other plus slippage."""
        base_amt, quote_amt = self.amounts(price)
        gross = base_amt * price + quote_amt
        # Recentering converts whatever the position holds into the 50/50 mix
        # a fresh position at the current price needs. The value traded is the
        # imbalance, and it pays swap fee + slippage.
        base_val = base_amt * price
        moved = abs(0.5 * gross - base_val)
        cost = moved * (self.fee_tier * 0.5 + slippage_bp / 10000.0)
        new = CLMMPosition(*_recentered_range(self.pa, self.pb, price),
                           price, max(0.0, gross - cost), self.fee_tier)
        self._rebalance_cost_usd += cost
        return new

    @property
    def total_rebalance_cost_usd(self) -> float:
        return self._rebalance_cost_usd


def _recentered_range(pa: float, pb: float, price: float) -> tuple:
    half = (pb / pa - 1.0) / 2.0
    root = math.sqrt(1.0 + 2.0 * half)
    return (price / root, price * root)
