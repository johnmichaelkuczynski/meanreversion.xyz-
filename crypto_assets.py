"""Catalog, name lookup, daily history, and 24/7 quotes for supported cryptocurrencies."""
from datetime import datetime, timezone
import math
from zoneinfo import ZoneInfo

import pandas as pd

# Exact 36 requested crypto tickers -> (display_name, yahoo_symbol, search_aliases)
CRYPTO_CATALOG = {
    "BTC": ("Bitcoin", "BTC-USD", ("bitcoin", "btc", "xbt")),
    "ETH": ("Ethereum", "ETH-USD", ("ethereum", "ether", "eth")),
    "BNB": ("BNB (Binance Coin)", "BNB-USD", ("bnb", "binance", "binance coin", "build and build")),
    "XRP": ("XRP (Ripple)", "XRP-USD", ("xrp", "ripple")),
    "SOL": ("Solana", "SOL-USD", ("solana", "sol")),
    "TRX": ("TRON", "TRX-USD", ("tron", "trx", "tronix")),
    "HYPE": ("Hyperliquid", "HYPE32196-USD", ("hyperliquid", "hype")),
    "DOGE": ("Dogecoin", "DOGE-USD", ("dogecoin", "doge")),
    "ZEC": ("Zcash", "ZEC-USD", ("zcash", "zec")),
    "LINK": ("Chainlink", "LINK-USD", ("chainlink", "link")),
    "ADA": ("Cardano", "ADA-USD", ("cardano", "ada")),
    "XLM": ("Stellar", "XLM-USD", ("stellar", "stellar lumens", "lumens", "xlm")),
    "BCH": ("Bitcoin Cash", "BCH-USD", ("bitcoin cash", "bcash", "bch")),
    "GRAM": ("Gram (Toncoin)", "GRAM-USD", ("gram", "toncoin", "ton", "telegram open network")),
    "LTC": ("Litecoin", "LTC-USD", ("litecoin", "ltc")),
    "HBAR": ("Hedera", "HBAR-USD", ("hedera", "hedera hashgraph", "hashgraph", "hbar")),
    "AVAX": ("Avalanche", "AVAX-USD", ("avalanche", "avax")),
    "SHIB": ("Shiba Inu", "SHIB-USD", ("shiba inu", "shiba", "shib")),
    "SUI": ("Sui", "SUI20947-USD", ("sui",)),
    "UNI": ("Uniswap", "UNI7083-USD", ("uniswap", "uni")),
    "TAO": ("Bittensor", "TAO22974-USD", ("bittensor", "tao")),
    "NEAR": ("NEAR Protocol", "NEAR-USD", ("near", "near protocol")),
    "AAVE": ("Aave", "AAVE-USD", ("aave",)),
    "PUMP": ("Pump.fun", "PUMP36507-USD", ("pump", "pump.fun", "pumpfun")),
    "WLFI": ("World Liberty Financial", "WLFI33251-USD", ("world liberty financial", "world liberty", "wlfi")),
    "ONDO": ("Ondo", "ONDO-USD", ("ondo", "ondo finance")),
    "ENA": ("Ethena", "ENA-USD", ("ethena", "ena")),
    "PEPE": ("Pepe", "PEPE24478-USD", ("pepe", "pepecoin")),
    "SKY": ("Sky (Maker)", "SKY33038-USD", ("sky", "maker", "makerdao", "mkr")),
    "WLD": ("Worldcoin", "WLD-USD", ("worldcoin", "world", "wld")),
    "DOT": ("Polkadot", "DOT-USD", ("polkadot", "dot")),
    "ICP": ("Internet Computer", "ICP-USD", ("internet computer", "dfinity", "icp")),
    "POL": ("Polygon (prev. MATIC)", "POL28321-USD", ("polygon", "matic", "pol")),
    "ATOM": ("Cosmos", "ATOM-USD", ("cosmos", "cosmos hub", "atom")),
    "RENDER": ("Render", "RENDER-USD", ("render", "render token", "rndr")),
    "JUP": ("Jupiter", "JUP29210-USD", ("jupiter", "jup")),
}

_EXTRA_SYMBOLS = {
    "RNDR": "RENDER",
    "XBT": "BTC",
    "MATIC": "POL",
}


def canonical_crypto_symbol(value):
    """Map BTC, BTC-USD, BTCUSD, RNDR, etc. to the canonical crypto symbol, or None."""
    raw = str(value or "").strip().upper()
    if not raw:
        return None
    if raw in CRYPTO_CATALOG:
        return raw
    if raw in _EXTRA_SYMBOLS:
        return _EXTRA_SYMBOLS[raw]
    for suffix in ("-USD", "/USD", "USD", "-USDT", "USDT"):
        if raw.endswith(suffix) and len(raw) > len(suffix):
            base = raw[:-len(suffix)]
            if base in CRYPTO_CATALOG:
                return base
            if base in _EXTRA_SYMBOLS:
                return _EXTRA_SYMBOLS[base]
    for sym, (_, yahoo_code, _) in CRYPTO_CATALOG.items():
        if raw == yahoo_code:
            return sym
    return None


def is_crypto_symbol(value):
    return canonical_crypto_symbol(value) is not None


def load_crypto_name(value):
    sym = canonical_crypto_symbol(value)
    if not sym:
        raise ValueError(f"Unsupported cryptocurrency symbol: {value}")
    return f"{CRYPTO_CATALOG[sym][0]} (Crypto)"


def search_crypto_tickers(query):
    """Find matching crypto tickers by name, alias, or symbol."""
    needle = " ".join(str(query or "").strip().casefold().split())
    if not needle:
        return []
    scored = []
    for sym, (display_name, _, aliases) in CRYPTO_CATALOG.items():
        sym_low = sym.casefold()
        name_low = display_name.casefold()
        alias_list = [a.casefold() for a in aliases]
        if needle == sym_low or needle in alias_list or needle == name_low:
            rank = 0
        elif sym_low.startswith(needle) or name_low.startswith(needle) or any(a.startswith(needle) for a in alias_list):
            rank = 1
        elif needle in name_low or any(needle in a for a in alias_list):
            rank = 2
        else:
            continue
        scored.append((rank, sym, {"symbol": sym, "name": f"{display_name} (Crypto)"}))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [row for _, _, row in scored]


def format_asset_price(value):
    """Format prices cleanly across stocks and sub-cent cryptocurrencies."""
    if value is None:
        return "Not available"
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return "Not available"
    if not math.isfinite(num):
        return "Not available"
    abs_num = abs(num)
    sign = "-" if num < 0 else ""
    if abs_num == 0:
        return "$0.00"
    if abs_num >= 1.0:
        return f"{sign}${abs_num:,.2f}"
    if abs_num >= 0.01:
        return f"{sign}${abs_num:,.4f}"
    # Sub-cent tokens like SHIB or PUMP: keep 4 significant digits without scientific notation.
    decimals = min(10, max(4, -int(math.floor(math.log10(abs_num))) + 3))
    return f"{sign}${abs_num:.{decimals}f}".rstrip("0").rstrip(".")


def load_crypto_history(value, *, start_date="1900-01-01"):
    """Load daily USD closing history for a supported cryptocurrency via Yahoo Finance."""
    import yfinance as yf
    from chart_payload import clean_chart_points

    sym = canonical_crypto_symbol(value)
    if not sym:
        raise ValueError(f"Unsupported cryptocurrency symbol: {value}")
    _, yahoo_code, _ = CRYPTO_CATALOG[sym]
    df = yf.Ticker(yahoo_code).history(period="max", interval="1d", auto_adjust=False)
    if df is None or df.empty or "Close" not in df:
        raise ValueError(f"No daily price history was found for {sym}.")
    idx = pd.to_datetime(df.index, utc=True).tz_localize(None)
    series = pd.Series(df["Close"].to_numpy(dtype=float), index=idx).sort_index()
    series = series[~series.index.duplicated(keep="last")]
    if start_date:
        series = series[series.index >= pd.Timestamp(start_date)]
    dates, prices = clean_chart_points(series.index, series.values)
    if len(dates) < 2:
        raise ValueError(f"No daily price history was found for {sym}.")
    return {
        "symbol": sym,
        "dates": dates,
        "prices": prices,
        "source": "Yahoo Finance (Crypto)",
        "price_type": "Daily close (USD)",
        "through": dates[-1],
    }


def fetch_crypto_quote(value):
    """Fetch a live 24/7 USD quote for a supported cryptocurrency."""
    import yfinance as yf

    sym = canonical_crypto_symbol(value)
    if not sym:
        return None
    _, yahoo_code, _ = CRYPTO_CATALOG[sym]
    ticker = yf.Ticker(yahoo_code)
    price = None
    prev_close = None
    try:
        fast = ticker.fast_info
        raw_price = fast.get("lastPrice") if hasattr(fast, "get") else getattr(fast, "last_price", None)
        raw_prev = fast.get("previousClose") if hasattr(fast, "get") else getattr(fast, "previous_close", None)
        if raw_price is not None and math.isfinite(float(raw_price)) and float(raw_price) > 0:
            price = float(raw_price)
        if raw_prev is not None and math.isfinite(float(raw_prev)) and float(raw_prev) > 0:
            prev_close = float(raw_prev)
    except Exception:
        pass
    if price is None or prev_close is None:
        try:
            recent = ticker.history(period="5d", interval="1d", auto_adjust=False)
            if recent is not None and not recent.empty and "Close" in recent:
                closes = [float(x) for x in recent["Close"].dropna().tolist() if math.isfinite(float(x)) and float(x) > 0]
                if closes and price is None:
                    price = closes[-1]
                if len(closes) >= 2 and prev_close is None:
                    prev_close = closes[-2]
        except Exception:
            pass
    if price is None:
        return None
    now = datetime.now(timezone.utc)
    local = now.astimezone(ZoneInfo("America/New_York"))
    return {
        "price": price,
        "prev_close": prev_close,
        "source": "Yahoo Finance (24/7 Crypto)",
        "currency": "USD",
        "price_kind": "trade",
        "observed_at": now.isoformat(),
        "observed_label": local.strftime("%b %d, %Y %I:%M:%S %p ET"),
        "state": "REGULAR",
        "session": "24/7 Crypto",
        "extended": False,
        "delayed": False,
        "stale": False,
        "checked_at": now.isoformat(),
        "feed_warning": "",
    }
