"""LP strategies. A strategy is a policy object the backtester queries each
candle: it may widen/narrow the range and decides when to recenter."""

import math
from .tickmath import wide_range


class Strategy:
    name = "base"

    def __init__(self, width: float, rebalance: bool = True,
                 slippage_bp: float = 5.0):
        self.width = width              # relative width, e.g. 0.10 = +-5%
        self.rebalance = rebalance
        self.slippage_bp = slippage_bp

    def make_range(self, price: float) -> tuple:
        return wide_range(price, self.width)

    def should_recenter(self, pos, price: float) -> bool:
        """Default policy: recenter as soon as price leaves the range."""
        return self.rebalance and not pos.in_range(price)

    def describe(self) -> str:
        return (f"{self.name} width={self.width:.2%} "
                f"rebalance={'on' if self.rebalance else 'off'}")


class FullRange(Strategy):
    """Whole spectrum: never out of range, minimal fees per dollar (liquidity
    is spread thin), zero IL management. The classic passive baseline."""
    name = "full-range"

    def __init__(self, rebalance: bool = True, slippage_bp: float = 5.0):
        super().__init__(width=100.0, rebalance=rebalance, slippage_bp=slippage_bp)

    def should_recenter(self, pos, price: float) -> bool:
        return False


class FixedRange(Strategy):
    """Fixed relative width around the entry price; recenter when out."""
    name = "fixed"


class VolatilityRange(Strategy):
    """Width follows recent realised volatility: width = k * sigma over the
    lookback window (annualised per-candle move, floored at min_width).
    The intuition: a range should be wider than the price is likely to walk
    between rebalances, but not wider than that - extra width always costs
    fee density."""
    name = "volatility"

    def __init__(self, k: float = 4.0, lookback: int = 24,
                 min_width: float = 0.02, rebalance: bool = True,
                 slippage_bp: float = 5.0):
        super().__init__(width=min_width, rebalance=rebalance,
                         slippage_bp=slippage_bp)
        self.k = k
        self.lookback = lookback
        self.min_width = min_width

    def make_range(self, price: float) -> tuple:
        return wide_range(price, max(self.min_width, self.width))

    def adapt(self, closes: list):
        """Update width from the recent close-to-close log returns."""
        if len(closes) < self.lookback + 1:
            return
        rets = [math.log(closes[i] / closes[i - 1])
                for i in range(len(closes) - self.lookback, len(closes))]
        sigma = _stdev(rets)
        self.width = max(self.min_width, self.k * sigma * math.sqrt(24.0))


def _stdev(xs: list) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    m = sum(xs) / n
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
