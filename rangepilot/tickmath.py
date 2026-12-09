"""Concentrated-liquidity (Uniswap v3 / Orca Whirlpool style) math.

Conventions used everywhere in this package:
- ``price`` P is the amount of the QUOTE token (token1, e.g. USDC) per unit
  of the BASE token (token0, e.g. SOL).
- A position is an interval [pa, pb] of price with liquidity ``L``.
- ``sqrt(P)`` is the square root of the price, the natural axis of AMM math.
"""
import math


def sqrt_price(price: float) -> float:
    return math.sqrt(price)


def price_from_sqrt(s: float) -> float:
    return s * s


def amounts_for_liquidity(pa: float, pb: float, s: float, liq: float) -> tuple:
    """Return (base_amount, quote_amount) held by a position of liquidity
    ``liq`` over [pa, pb] when the current sqrt price is ``s``."""
    if pa <= 0 or pb <= 0 or not (pa < pb):
        raise ValueError("invalid range")
    sa, sb = math.sqrt(pa), math.sqrt(pb)
    if s <= sa:                     # price below range: 100% base
        return (liq * (1.0 / sa - 1.0 / sb), 0.0)
    if s >= sb:                     # price above range: 100% quote
        return (0.0, liq * (sb - sa))
    return (liq * (1.0 / s - 1.0 / sb), liq * (s - sa))


def liquidity_for_deposit(pa: float, pb: float, s: float,
                          base_amount: float, quote_amount: float) -> float:
    """Liquidity granted for a deposit at sqrt price ``s`` inside [pa, pb].

    A real mint consumes whichever side is binding; we mirror that by taking
    the smaller of the two liquidity values implied by each side.
    """
    sa, sb = math.sqrt(pa), math.sqrt(pb)
    if s <= sa:
        # all base: base = L (1/sa - 1/sb)
        return base_amount / (1.0 / sa - 1.0 / sb)
    if s >= sb:
        # all quote: quote = L (sb - sa)
        return quote_amount / (sb - sa)
    base_liq = base_amount / (1.0 / s - 1.0 / sb)
    quote_liq = quote_amount / (s - sa)
    return min(base_liq, quote_liq)


def range_width(pa: float, pb: float) -> float:
    """Width of a range expressed as (pb/pa - 1), a percentage-like number."""
    return pb / pa - 1.0


def wide_range(price: float, width: float) -> tuple:
    """Symmetric range of the given relative width around ``price``."""
    root = math.sqrt(width + 1.0)
    return (price / root, price * root)
