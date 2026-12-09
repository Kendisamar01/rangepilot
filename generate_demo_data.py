#!/usr/bin/env python3
"""Generate the precomputed JSON the GitHub Pages demo renders.

Run once (or whenever you want fresher data):
    python3 generate_demo_data.py

Writes docs/data/<pool_slug>_<timeframe>.json. Pure standard library.
"""
import base64
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rangepilot import data
from rangepilot.backtest import run
from rangepilot.strategies import FixedRange, FullRange, VolatilityRange

SOLANA_RPC = "https://api.mainnet-beta.solana.com"
DEPOSIT = 1000.0
POOLS = [
    ("orca-sol-usdc", "83v8iPyZihDEjDdY8RdZddyZNyUtXngz69Lgo9Kt5d6d", None, "USDC"),
    ("raydium-sol-usdc", "Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE", None, "USDC"),
    ("orca-wbtc-sol", "B5EwJVDuAauzUEEdwvbuXzbFFgEYnUqqS37TUM1c4PQA", "solana", "SOL"),
]


def onchain_fee_rate(address):
    """Read the Whirlpool feeRate field directly from the pool account (u16 at
    offset 45, expressed as a fraction of 1e6). Falls back to None on any error."""
    try:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
                           "params": [address, {"encoding": "base64"}]}).encode()
        req = urllib.request.Request(SOLANA_RPC, data=body,
                                     headers={"content-type": "application/json"})
        out = json.load(urllib.request.urlopen(req, timeout=20))
        raw = base64.b64decode(out["result"]["value"]["data"][0])
        return int.from_bytes(raw[45:47], "little") / 1e6
    except Exception:
        return None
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
    pools_by_addr = {}
    for dex in ("orca", "raydium", "meteora"):
        try:
            for p in data.list_solana_pools(dex=dex, limit=100):
                pools_by_addr[p["address"]] = p
            time.sleep(6)
        except Exception as e:
            print(f"pool list {dex} skipped: {e}", file=sys.stderr)
    fees = {}
    for slug, address, _, _ in POOLS:
        fees[address] = onchain_fee_rate(address)
        print(f"on-chain fee rate {slug}: {fees[address]}")

    for slug, address, _, quote_symbol in POOLS:
        fee_tier = fees[address]
        if fee_tier is None:  # RPC fallback: last verified values
            fee_tier = {"83v8iPyZihDEjDdY8RdZddyZNyUtXngz69Lgo9Kt5d6d": 0.0001,
                        "Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE": 0.0004,
                        "B5EwJVDuAauzUEEdwvbuXzbFFgEYnUqqS37TUM1c4PQA": 0.0005}[address]
        tier_source = "on-chain" if fees[address] is not None else "fallback-cache"
        for timeframe, days in WINDOWS:
            candles = data.pool_ohlcv("solana", address, timeframe, 1, days)
            time.sleep(6)
            # Coingecko on-chain pool candles are USD-normalized: close is the
            # pool price in USD and volume is already USD. No quote conversion.
            quote_is_usd = True
            q = None
            time.sleep(6)
            pool = pools_by_addr.get(address)
            if pool:
                pool["dex"] = "orca"  # all three are Orca Whirlpools on-chain
            tvl = pool["tvl_usd"] if pool else 50_000.0

            strats = [FullRange(), FixedRange(width=0.05), FixedRange(width=0.10),
                      VolatilityRange(k=4.0)]
            results = []
            for strat in strats:
                r = run(candles, strat, deposit_usd=DEPOSIT,
                        fee_tier=fee_tier, tvl_usd=tvl,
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
                "fee_tier": fee_tier,
                "fee_tier_source": tier_source,
                "quote": quote_symbol,
                "price_curve": downsample([c[4] for c in candles]),
                "times": downsample([c[0] for c in candles]),
                "volume_curve": downsample([round(c[5], 2) for c in candles]),
                "results": results,
            }
            path = os.path.join("docs", "data", f"{slug}_{timeframe}.json")
            with open(path, "w") as f:
                json.dump(payload, f, separators=(",", ":"))
            print(f"{path}: {len(results)} strategies, {len(candles)} candles, tvl ${tvl:,.0f}")


if __name__ == "__main__":
    main()
