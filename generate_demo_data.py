#!/usr/bin/env python3
"""Generate the precomputed JSON the GitHub Pages demo renders.

Run once (or whenever you want fresher data):
    python3 generate_demo_data.py

Writes docs/data/<pool_slug>_<timeframe>.json. Pure standard library.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rangepilot import data
from rangepilot.backtest import run
from rangepilot.strategies import FixedRange, FullRange, VolatilityRange

ASSUMED_FEE_TIER = 0.0025  # 0.25%, assumption - see README
DEPOSIT = 1000.0
POOLS = [
    ("orca-sol-usdc", "83v8iPyZihDEjDdY8RdZddyZNyUtXngz69Lgo9Kt5d6d", None, "USDC"),
    ("raydium-sol-usdc", "Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE", None, "USDC"),
    ("orca-wbtc-sol", "B5EwJVDuAauzUEEdwvbuXzbFFgEYnUqqS37TUM1c4PQA", "solana", "SOL"),
]
WINDOWS = [("day", 183), ("hour", 720)]
MAX_CURVE_POINTS = 240


def downsample(xs, n=MAX_CURVE_POINTS):
    if len(xs) <= n:
        return xs
    step = len(xs) / n
    return [xs[int(i * step)] for i in range(n)]


def quote_history(symbol, span_days, demo_key):
    if symbol.upper() in ("USDC", "USDT"):
        return None
    coin = {"SOL": "solana", "BTC": "bitcoin", "WBTC": "wrapped-bitcoin"}[symbol.upper()]
    hist = data.cg_price_history(coin, min(span_days, 90), demo_key)
    return hist


def align_quote(hist, candles):
    out, idx = [], 0
    for ts, *_ in candles:
        while idx + 1 < len(hist) and hist[idx + 1][0] <= ts:
            idx += 1
        out.append(hist[min(idx, len(hist) - 1)][1])
    return out


def main():
    demo_key = data.read_api_key()
    for slug, address, _, quote_symbol in POOLS:
        for timeframe, days in WINDOWS:
            candles = data.pool_ohlcv("solana", address, timeframe, 1, days)
            quote_is_usd = quote_symbol.upper() in ("USDC", "USDT")
            q = None if quote_is_usd else align_quote(
                quote_history(quote_symbol, days, demo_key), candles)
            # pool TVL from the live snapshot (see README assumptions)
            pool = None
            for dex in ("orca", "raydium", "meteora"):
                pool = next((p for p in data.list_solana_pools(dex=dex, limit=100)
                             if p["address"] == address), None)
                if pool:
                    pool["dex"] = dex
                    break
            tvl = pool["tvl_usd"] if pool else 50_000.0

            strats = [FullRange(), FixedRange(width=0.05), FixedRange(width=0.10),
                      VolatilityRange(k=4.0)]
            results = []
            for strat in strats:
                r = run(candles, strat, deposit_usd=DEPOSIT,
                        fee_tier=ASSUMED_FEE_TIER, tvl_usd=tvl,
                        quote_is_usd=quote_is_usd, quote_prices=q)
                curve = r.pop("curve")
                results.append({
                    **r,
                    "times": downsample([c[0] for c in curve]),
                    "lp_curve": downsample([round(c[1], 2) for c in curve]),
                    "hodl_curve": downsample([round(c[2], 2) for c in curve]),
                })
            payload = {
                "pool": {
                    "slug": slug,
                    "name": pool["name"] if pool else slug,
                    "dex": pool.get("dex") if pool else None,
                    "address": address,
                    "tvl_usd": tvl,
                    "volume_24h_usd": pool["volume_24h_usd"] if pool else None,
                },
                "timeframe": timeframe,
                "deposit_usd": DEPOSIT,
                "fee_tier": ASSUMED_FEE_TIER,
                "fee_tier_assumed": True,
                "quote": quote_symbol,
                "price_curve": downsample([c[4] for c in candles]),
                "times": downsample([c[0] for c in candles]),
                "volume_curve": downsample([round(c[5] * (q[i] if q else 1.0), 2)
                                            for i, c in enumerate(candles)]),
                "results": results,
            }
            path = os.path.join("docs", "data", f"{slug}_{timeframe}.json")
            with open(path, "w") as f:
                json.dump(payload, f, separators=(",", ":"))
            print(f"{path}: {len(results)} strategies, {len(candles)} candles, tvl ${tvl:,.0f}")


if __name__ == "__main__":
    main()
