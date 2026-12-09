#!/usr/bin/env python3
"""RangePilot CLI: plan and backtest Solana CLMM liquidity positions with
CoinGecko data.

Examples:
  python3 cli.py pools --dex orca --top 10
  python3 cli.py backtest --pool 83v8iPyZihDEjDdY8RdZddyZNyUtXngz69Lgo9Kt5d6d \
      --timeframe hour --deposit 1000 --fee-tier 0.0005
  python3 cli.py backtest --find "SOL/USDC" --timeframe day --deposit 1000
"""
import argparse
import json
import sys

from rangepilot import data
from rangepilot.backtest import run
from rangepilot.strategies import FixedRange, FullRange, VolatilityRange

DEFAULT_TVL_FALLBACK = 50_000.0


def cmd_pools(args):
    pools = data.list_solana_pools(dex=args.dex, limit=args.top)
    for p in pools:
        print(f"{p['name']:24s} tvl ${p['tvl_usd']:>12,.0f}  vol24h ${p['volume_24h_usd']:>14,.0f}  {p['address']}")


def cmd_backtest(args):
    if args.find:
        base, quote = [s.strip() for s in args.find.split("/")]
        pool = data.find_pool(base, quote)
        if not pool:
            sys.exit(f"no pool found for {args.find}")
        print(f"pool: {pool['name']} ({pool['dex']}) tvl ${pool['tvl_usd']:,.0f} vol24h ${pool['volume_24h_usd']:,.0f}")
        address, tvl = pool["address"], pool["tvl_usd"]
    else:
        address, tvl = args.pool, args.tvl or DEFAULT_TVL_FALLBACK

    candles = data.pool_ohlcv("solana", address, args.timeframe, 1, args.limit)
    quote_is_usd = args.quote.lower() in ("usdc", "usdt", "usd")
    quote_prices = None
    if not quote_is_usd:
        hist = data.cg_price_history(args.quote.lower(), 90, data.read_api_key(args.key))
        # align quote history to candle timestamps (nearest earlier point)
        idx = 0
        quote_prices = []
        for ts, *_ in candles:
            while idx + 1 < len(hist) and hist[idx + 1][0] <= ts:
                idx += 1
            quote_prices.append(hist[min(idx, len(hist) - 1)][1])

    strats = [FullRange(),
              FixedRange(width=args.width),
              VolatilityRange(k=args.k)]
    rows = []
    for s in strats:
        r = run(candles, s, deposit_usd=args.deposit, fee_tier=args.fee_tier,
                tvl_usd=tvl, quote_is_usd=quote_is_usd, quote_prices=quote_prices)
        rows.append(r)
    print(json.dumps(rows, indent=2))
    if args.csv:
        cols = list(rows[0].keys())
        data.export_csv([[r[c] for c in cols] for r in rows], args.csv, tuple(cols))
        print(f"csv written: {args.csv}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pools", help="top Solana pools by 24h volume")
    p.add_argument("--dex", default=None)
    p.add_argument("--top", type=int, default=10)
    p.set_defaults(func=cmd_pools)

    p = sub.add_parser("backtest", help="backtest strategies on a pool")
    p.add_argument("--pool", help="pool address on Solana")
    p.add_argument("--find", help='e.g. "SOL/USDC" - pick the best pool')
    p.add_argument("--quote", default="USDC", help="quote token symbol")
    p.add_argument("--timeframe", default="hour", choices=["min", "hour", "day"])
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--deposit", type=float, default=1000.0)
    p.add_argument("--fee-tier", dest="fee_tier", type=float, default=0.0005)
    p.add_argument("--tvl", type=float, default=None)
    p.add_argument("--width", type=float, default=0.10)
    p.add_argument("--k", type=float, default=4.0)
    p.add_argument("--csv", default=None)
    p.add_argument("--key", default=None, help="path to Coingecko demo API key file")
    p.set_defaults(func=cmd_backtest)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
