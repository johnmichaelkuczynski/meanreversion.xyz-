"""Company-name lookup, separate from stock analysis and access decisions."""

import re

import requests
import streamlit as st

QUERY_KEY = "mr_ticker_lookup_query"
RESULTS_KEY = "mr_ticker_lookup_results"
ERROR_KEY = "mr_ticker_lookup_error"
SEARCHED_KEY = "mr_ticker_lookup_searched"


class TickerLookupUnavailable(RuntimeError):
    pass


@st.cache_data(ttl=900, max_entries=256, show_spinner=False)
def search_stock_tickers(query):
    """Search supported crypto names and Tiingo security names; never request price history."""
    import os
    from crypto_assets import search_crypto_tickers

    query = " ".join(str(query or "").split())
    if not 2 <= len(query) <= 80:
        raise ValueError("Enter at least two letters of a company or crypto name or ticker.")
    crypto_matches = search_crypto_tickers(query)
    key = os.environ.get("TIINGO_API_KEY", "").strip()
    if not key:
        if crypto_matches:
            return crypto_matches[:8]
        raise TickerLookupUnavailable("Ticker lookup is not configured.")
    payload = []
    try:
        response = requests.get(
            "https://api.tiingo.com/tiingo/utilities/search",
            params={"query": query},
            headers={"Authorization": "Token " + key},
            timeout=(3, 8),
        )
        response.raise_for_status()
        raw_payload = response.json()
        if isinstance(raw_payload, list):
            payload = raw_payload
    except (requests.RequestException, ValueError):
        if crypto_matches:
            return crypto_matches[:8]
        raise TickerLookupUnavailable("Ticker lookup is temporarily unavailable.") from None
    results, seen = [], set()
    for row in crypto_matches:
        if row["symbol"] not in seen:
            results.append(row)
            seen.add(row["symbol"])
    stock_rows = []
    for row in payload:
        if not isinstance(row, dict) or row.get("isActive") is False:
            continue
        symbol = str(row.get("ticker") or "").strip().upper()
        name = " ".join(str(row.get("name") or "").split())
        asset_type = str(row.get("assetType") or "").casefold()
        if asset_type not in {"", "stock", "etf", "mutual fund", "fund"}:
            continue
        if not name or not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,29}", symbol):
            continue
        if symbol not in seen:
            stock_rows.append({"symbol": symbol, "name": name})
            seen.add(symbol)
    stock_rows.sort(key=lambda item: item["symbol"].casefold() != query.casefold())
    return (results + stock_rows)[:8]


def _lookup_keys(prefix="mr"):
    return (
        f"{prefix}_ticker_lookup_query",
        f"{prefix}_ticker_lookup_results",
        f"{prefix}_ticker_lookup_error",
        f"{prefix}_ticker_lookup_searched",
    )


def _search(prefix="mr"):
    query_key, results_key, error_key, searched_key = _lookup_keys(prefix)
    query = " ".join(st.session_state.get(query_key, "").split())
    st.session_state[searched_key] = query
    st.session_state[results_key] = []
    st.session_state.pop(error_key, None)
    try:
        st.session_state[results_key] = search_stock_tickers(query.casefold())
    except ValueError as error:
        st.session_state[error_key] = str(error)
    except TickerLookupUnavailable:
        st.session_state[error_key] = (
            "Ticker lookup is temporarily unavailable. Please try again. "
            "You can still enter a ticker below."
        )


def render_ticker_lookup(on_select, key_prefix="mr"):
    """A compact lookup above the existing ticker entry; no work on page load."""
    query_key, results_key, error_key, searched_key = _lookup_keys(key_prefix)
    with st.container(border=True, width=560, key=f"{key_prefix}_ticker_lookup_box"):
        with st.form(f"{key_prefix}_ticker_lookup_form", border=False):
            name, action = st.columns([4, 1], vertical_alignment="bottom")
            name.text_input(
                "Find a stock or crypto ticker by name",
                placeholder="e.g. Disney, Bitcoin, Solana",
                key=query_key,
                max_chars=80,
            )
            action.form_submit_button(
                "Look up", on_click=_search, args=(key_prefix,), use_container_width=True,
            )
        error = st.session_state.get(error_key)
        if error:
            st.info(error)
        elif searched_key in st.session_state:
            results = st.session_state.get(results_key, [])
            if not results:
                st.info("No matching stocks found. Try another company name or spelling.")
            else:
                st.caption(f"Matches for “{st.session_state[searched_key]}” — select one to analyze:")
                for row in results:
                    st.button(
                        f"{row['symbol']} — {row['name']}",
                        key=f"{key_prefix}_lookup_use_{row['symbol']}",
                        on_click=on_select,
                        args=(row["symbol"],),
                        use_container_width=True,
                    )
