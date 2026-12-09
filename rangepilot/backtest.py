"""Candle-by-candle backtester for CLMM positions."""
import math
from .position import CLMMPosition
from .strategies import Strategy


class BacktestResult(dict):
    """Dict with convenience properties; JSON-friendly."""

    @property
    def net_apr(self):
        return self["net_apr"]

    @property
    def fee_yield(self):
        return self["fee_yield"]

    @property
    def il_pct(self):
        return self["il_pct"]


def run(candles: list, strategy: Strategy, deposit_usd: float = 1000.0,
        fee_tier: float = 0.0025, tvl_usd: float = None,
        quote_is_usd: bool = True, quote_prices: list = None) -> BacktestResult:
    """Backtest one strategy over historical candles.

    candles: [(unix_ts, open, high, low, close, volume_usd)] oldest first;
             the Coingecko on-chain feed is USD-normalized (close is the pool
             price in USD, volume already in USD), so with the default
             quote_is_usd=True nothing is reconverted.
             where close is the BASE token price in QUOTE units.
    quote_prices: same length, USD price of the quote token each candle;
             pass None when the quote is a USD stable.
    tvl_usd: pool TVL used for the fee-share model (defaults to a constant
             estimate supplied by the caller from the pool snapshot).

    Returns a BacktestResult with fee yield, IL vs a 50/50 HODL, time in
    range, net APR and the trade log of recentres.
    """
    if len(candles) < 10:
        raise ValueError("need at least 10 candles")
    if quote_is_usd:
        quote_prices = [1.0] * len(candles)
    elif quote_prices is None or len(quote_prices) != len(candles):
        raise ValueError("non-USD quote needs quote_prices aligned to candles")

    closes = [c[4] for c in candles]
    if hasattr(strategy, "adapt"):
        strategy.adapt(closes)

    price0 = closes[0]
    pa, pb = strategy.make_range(price0)
    pos = CLMMPosition(pa, pb, price0, deposit_usd, fee_tier)

    # HODL benchmark: 50/50 by value at entry, rebalanced to nothing (pure hold)
    hodl_base = 0.5 * deposit_usd / price0
    hodl_quote = 0.5 * deposit_usd

    start_value = deposit_usd
    time_in_range = 0
    rebalances = []
    min_value = None
    drawdown = 0.0
    peak = deposit_usd
    total_fees = 0.0
    total_cost = 0.0
    curve = []          # (ts, lp_value_incl_fees_costs, hodl_value)

    for i, (ts, o, h, l, c, vol) in enumerate(candles):
        q = quote_prices[i]
        px_usd = c * q
        pos.accrue_fees(c, vol * q, tvl_usd or float("inf"))
        if pos.in_range(c):
            time_in_range += 1
        val = pos.value_usd(px_usd) + pos.fees_usd - pos.total_rebalance_cost_usd
        curve.append((int(ts), val, hodl_base * c * q + hodl_quote))
        if min_value is None or val < min_value:
            min_value = val
        peak = max(peak, val)
        drawdown = max(drawdown, (peak - val) / peak)
        if i < len(candles) - 1 and strategy.should_recenter(pos, closes[i + 1]):
            nxt = closes[i + 1]
            total_fees += pos.fees_usd
            new_pos = pos.clone_recentered(nxt, slippage_bp=strategy.slippage_bp)
            total_cost += pos.total_rebalance_cost_usd
            rebalances.append({"ts": int(ts), "price": nxt, "cost_usd": total_cost})
            pos = new_pos

    total_fees += pos.fees_usd
    total_cost += pos.total_rebalance_cost_usd
    end_value = pos.value_usd(closes[-1] * quote_prices[-1]) + total_fees - total_cost
    hodl_end = (hodl_base * closes[-1] * quote_prices[-1]) + hodl_quote
    days = (candles[-1][0] - candles[0][0]) / 86400.0
    fee_yield = total_fees / deposit_usd
    net_return = (end_value - hodl_end) / hodl_end          # LP vs HODL edge
    il_pct = ((hodl_end - (end_value - total_fees + total_cost)) / hodl_end) * 100
    net_apr = (end_value / deposit_usd - 1.0) / days * 365.0 if days > 0 else 0.0
    return BacktestResult(
        strategy=strategy.describe(),
        days=round(days, 2),
        deposit_usd=deposit_usd,
        fee_tier=fee_tier,
        tvl_usd=tvl_usd,
        fee_usd=round(total_fees, 2),
        fee_yield=round(fee_yield * 100, 2),                    # %
        rebalances=len(rebalances),
        rebalance_cost_usd=round(total_cost, 2),
        end_value_usd=round(end_value, 2),
        hodl_end_value_usd=round(hodl_end, 2),
        lp_vs_hodl_pct=round(net_return * 100, 2),              # LP edge vs HODL, %
        il_pct=round(il_pct, 2),
        time_in_range_pct=round(time_in_range / len(candles) * 100, 1),
        net_apr=round(net_apr * 100, 2),                        # annualised, %
        max_drawdown_pct=round(drawdown * 100, 2),
        width=strategy.width,
        start_price=closes[0],
        end_price=closes[-1],
        curve=curve,
    )
