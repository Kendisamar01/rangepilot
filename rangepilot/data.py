"""Data layer: CoinGecko v3 (demo key) + CoinGecko Onchain/GeckoTerminal.

Every fetcher is cache-friendly: results land in a local CSV under
``~/.rangepilot/cache`` keyed by the exact request, so repeated backtests do
not re-spend API credits. Pure standard library.
"""
import csv
import json
import os
import time
import urllib.parse
import urllib.request

GT_BASE = "https://api.geckoterminal.com/api/v2"
CG_BASE = "https://api.coingecko.com/api/v3"
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".rangepilot", "cache")
USER_AGENT = "RangePilot/0.1 (Solana CLMM LP planner)"


class HttpError(RuntimeError):
    pass


def _cache_path(url: str) -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    import hashlib
    return os.path.join(CACHE_DIR, hashlib.sha256(url.encode()).hexdigest()[:32] + ".json")


def _get_json(url: str, max_age_s: int = 3600) -> dict:
    """GET JSON with a disk cache. max_age_s<=0 means never use a cached copy."""
    path = _cache_path(url)
    if max_age_s > 0 and os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_s:
        with open(path) as f:
            return json.load(f)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_err = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8")
            data = json.loads(body)
            with open(path, "w") as f:
                json.dump(data, f)
            return data
        except Exception as e:  # noqa: BLE001 - report the final failure
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise HttpError(f"GET {url} failed after retries: {last_err}")


# --------------------------------------------------------------------------
# CoinGecko Onchain (GeckoTerminal) - Solana CLMM pools
# --------------------------------------------------------------------------

def list_solana_pools(dex: str = None, limit: int = 20) -> list:
    """Top Solana pools on one dex (orca/meteora/raydium) or across all."""
    url = f"{GT_BASE}/networks/solana/dexes/{dex}/pools?page=1" if dex else f"{GT_BASE}/networks/solana/pools?page=1"
    data = _get_json(url, max_age_s=900)
    out = []
    for p in data.get("data", [])[:limit]:
        a = p["attributes"]
        out.append({
            "id": p["id"],
            "address": a["address"],
            "name": a["name"],
            "price_usd": float(a.get("base_token_price_usd") or 0),
            "tvl_usd": float(a.get("reserve_in_usd") or 0),
            "volume_24h_usd": float((a.get("volume_usd") or {}).get("h24") or 0),
        })
    return out


def pool_ohlcv(network: str, pool_address: str, timeframe: str = "hour",
               aggregate: int = 1, limit: int = 1000, token_symbol: str = "") -> list:
    """Candles for a pool: list of [unix_ts, open, high, low, close, volume].

    GeckoTerminal returns newest first; we return oldest first. ``volume`` is
    in quote-token units for most pools; the caller converts with the quote
    token price when it is not USD.
    """
    url = (f"{GT_BASE}/networks/{network}/pools/{pool_address}/ohlcv/{timeframe}"
           f"?aggregate={aggregate}&limit={limit}")
    data = _get_json(url, max_age_s=1800)
    candles = data["data"]["attributes"]["ohlcv_list"]
    rows = sorted([[int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])] for c in candles])
    return rows


def find_pool(base: str, quote: str, dexes=("orca", "meteora", "raydium")) -> dict:
    """Best (highest 24h volume) pool named ``BASE / QUOTE`` on Solana."""
    best = None
    for dex in dexes:
        try:
            pools = list_solana_pools(dex=dex, limit=100)
        except HttpError:
            continue  # rate limited or unavailable dex: try the next one
        for p in pools:
            names = [n.strip().upper() for n in p["name"].split("/")]
            if base.upper() in names and quote.upper() in names and len(names) == 2:
                if best is None or p["volume_24h_usd"] > best["volume_24h_usd"]:
                    p["dex"] = dex
                    best = p
    return best


# --------------------------------------------------------------------------
# CoinGecko v3 - token price history with the demo key
# --------------------------------------------------------------------------

def cg_price_history(coin_id: str, days: int, demo_key: str = "") -> list:
    """Hourly (<=90d) or daily price history from CoinGecko v3.

    Returns [(unix_seconds, usd_price)] oldest first. Caches for 12h.
    """
    params = {"vs_currency": "usd", "days": days}
    if days <= 90:
        params["interval"] = "hourly"
    url = f"{CG_BASE}/coins/{coin_id}/market_chart?" + urllib.parse.urlencode(params)
    if demo_key:
        url += "&x_cg_demo_api_key=" + urllib.parse.quote(demo_key)
    data = _get_json(url, max_age_s=43200)
    return [(ts / 1000.0, float(v)) for ts, v in data.get("prices", [])]


def read_api_key(path: str = None) -> str:
    path = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".coingecko_key")
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def export_csv(rows: list, path: str, header: tuple):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path
