import pytest

from crypto_assets import (
    CRYPTO_CATALOG,
    canonical_crypto_symbol,
    format_asset_price,
    is_crypto_symbol,
    load_crypto_name,
    search_crypto_tickers,
)
from stock_chart_api import load_stock_history, load_stock_name, normalize_stock_symbol
from stock_ticker_lookup import search_stock_tickers

REQUESTED_CRYPTOS = [
    "BTC", "ETH", "BNB", "XRP", "SOL", "TRX", "HYPE", "DOGE", "ZEC",
    "LINK", "ADA", "XLM", "BCH", "GRAM", "LTC", "HBAR", "AVAX", "SHIB",
    "SUI", "UNI", "TAO", "NEAR", "AAVE", "PUMP", "WLFI", "ONDO", "ENA",
    "PEPE", "SKY", "WLD", "DOT", "ICP", "POL", "ATOM", "RENDER", "JUP",
]


def test_all_36_cryptos_are_registered_and_normalizable():
    assert set(REQUESTED_CRYPTOS).issubset(CRYPTO_CATALOG.keys())
    for sym in REQUESTED_CRYPTOS:
        assert is_crypto_symbol(sym)
        assert canonical_crypto_symbol(sym) == sym
        assert canonical_crypto_symbol(f"{sym}-USD") == sym
        assert normalize_stock_symbol(sym) == sym
        assert load_stock_name(sym) == load_crypto_name(sym)


@pytest.mark.parametrize("query,expected", [
    ("Bitcoin", "BTC"),
    ("Ethereum", "ETH"),
    ("Binance", "BNB"),
    ("Ripple", "XRP"),
    ("Solana", "SOL"),
    ("Tron", "TRX"),
    ("Hyperliquid", "HYPE"),
    ("Dogecoin", "DOGE"),
    ("Zcash", "ZEC"),
    ("Chainlink", "LINK"),
    ("Cardano", "ADA"),
    ("Stellar", "XLM"),
    ("Bitcoin Cash", "BCH"),
    ("Toncoin", "GRAM"),
    ("Litecoin", "LTC"),
    ("Hedera", "HBAR"),
    ("Avalanche", "AVAX"),
    ("Shiba Inu", "SHIB"),
    ("Sui", "SUI"),
    ("Uniswap", "UNI"),
    ("Bittensor", "TAO"),
    ("NEAR Protocol", "NEAR"),
    ("Aave", "AAVE"),
    ("Pump.fun", "PUMP"),
    ("World Liberty Financial", "WLFI"),
    ("Ondo", "ONDO"),
    ("Ethena", "ENA"),
    ("Pepe", "PEPE"),
    ("Sky", "SKY"),
    ("Worldcoin", "WLD"),
    ("Polkadot", "DOT"),
    ("Internet Computer", "ICP"),
    ("Polygon", "POL"),
    ("Cosmos", "ATOM"),
    ("Render", "RENDER"),
    ("Jupiter", "JUP"),
])
def test_every_crypto_is_findable_by_name(query, expected):
    matches = search_crypto_tickers(query)
    symbols = [row["symbol"] for row in matches]
    assert expected in symbols, f"{query} -> {symbols}"


def test_stock_ticker_lookup_returns_crypto_by_name():
    rows = search_stock_tickers("Bittensor")
    assert rows and rows[0]["symbol"] == "TAO"
    rows2 = search_stock_tickers("Hyperliquid")
    assert rows2 and rows2[0]["symbol"] == "HYPE"


def test_subcent_price_formatting():
    assert format_asset_price(46695.28) == "$46,695.28"
    assert format_asset_price(0.7649) == "$0.7649"
    assert format_asset_price(0.002318) == "$0.002318"
    assert format_asset_price(3.23e-6) == "$0.00000323"


@pytest.mark.parametrize("sym", ["BTC", "SOL", "HYPE", "SHIB", "TAO", "PUMP", "WLFI", "PEPE", "POL", "SKY"])
def test_live_history_loads_for_representative_cryptos(sym):
    history = load_stock_history(sym, start_date="1900-01-01", tiingo_only=True)
    assert history["symbol"] == sym
    assert len(history["dates"]) >= 100
    assert history["prices"][-1] > 0
