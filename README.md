# RangePilot

**LP planner and backtester for Solana concentrated-liquidity (CLMM) pools,
built entirely on Coingecko data.**

RangePilot answers the question every Solana LP asks and no dashboard answers:
*"if I deposit into this pool, what range should I pick, how often will it need
rebalancing, and would I actually have beaten just holding?"*

It ships as an agent-style CLI planner backed by a candle-accurate backtester:

- **Pool discovery** from the CoinGecko Onchain API (GeckoTerminal): Orca,
  Meteora and Raydium Solana pools ranked by volume, with TVL.
- **Historical backtests** over real OHLCV candles (hourly or daily) with
  Uniswap-v3-style concentrated-liquidity math: per-position liquidity,
  in-range fee accrual with a proportional fee-share model, impermanent loss
  vs a 50/50 HODL, and rebalancing costs (swap fee + slippage) charged on
  every recenter.
- **Strategies**: full-range passive baseline, fixed-width ranges, and a
  volatility-adaptive range whose width follows realised volatility of the
  pool's own price series.
- **Metrics**: fee yield, time in range, IL, LP-vs-HODL edge, net APR,
  max drawdown.

## Data sources

| What | Source |
| --- | --- |
| Solana pool discovery, TVL, volume, OHLCV | CoinGecko Onchain API (GeckoTerminal, `api.geckoterminal.com`) |
| Token market data and price history | CoinGecko v3 API (`api.coingecko.com`, demo key supported via `x_cg_demo_api_key`) |

All responses are cached on disk so repeated backtests do not re-spend API
credits. The code is pure Python standard library.

## Quick start

```bash
# top Solana pools by 24h volume
python3 cli.py pools --top 10

# backtest the Orca SOL/USDC pool, hourly candles
python3 cli.py backtest --pool 83v8iPyZihDEjDdY8RdZddyZNyUtXngz69Lgo9Kt5d6d \
    --timeframe hour --deposit 1000 --fee-tier 0.0004

# or let it find the best SOL/USDC pool
python3 cli.py backtest --find "SOL/USDC" --timeframe day --fee-tier 0.0004
```

## Model assumptions (the honest part)

- **Fee share**: each candle the position earns `fee_tier x candle_volume x
  (position_value / pool_TVL)` while in range. Pool TVL is taken from the
  current snapshot and held constant over the window; real TVL history is not
  available on the free tier. Positions smaller than the pool are the intended
  use.
- **USD normalization**: CoinGecko's on-chain pool OHLCV returns USD-normalized
  data (close is the pool price in USD, volume already in USD), so the backtest
  runs entirely in USD space and no quote-token conversion is applied.
- **Rebalance cost**: converting the position back to a 50/50 mix pays the
  pool swap fee on the traded half plus a configurable slippage term.
- **Fee tier**: read directly from each pool's on-chain Whirlpool account
  (the `feeRate` field, via a Solana RPC `getAccountInfo` call), not assumed.
  All three demo pools are Orca Whirlpools on-chain; the pool CoinGecko labels
  "raydium" is one too.
- **No MEV/LST drift/rent**: out of scope for v1.

## Layout

```
rangepilot/tickmath.py    concentrated-liquidity math (sqrt-price axis)
rangepilot/position.py    one CLMM position: value, fees, recentering
rangepilot/strategies.py  full-range / fixed / volatility-adaptive policies
rangepilot/backtest.py    candle-by-candle simulator and metrics
rangepilot/data.py        CoinGecko v3 + Onchain fetchers with disk cache
tests/                    pure-stdlib unittest suite
```

## Demo

- Live demo: https://kendisamar01.github.io/rangepilot/
- 2.5-minute walkthrough: [media/rangepilot_demo.mp4](media/rangepilot_demo.mp4)

## License

MIT
