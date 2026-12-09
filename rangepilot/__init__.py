"""RangePilot: LP planner and backtester for Solana concentrated-liquidity pools.

Data sources (CoinGecko family):
- CoinGecko v3 REST API (demo key supported, x_cg_demo_api_key) for token
  market data and hourly price history.
- GeckoTerminal / CoinGecko Onchain API for Solana CLMM pool discovery,
  TVL, volume and OHLCV candles.
"""

__version__ = "0.1.0"
