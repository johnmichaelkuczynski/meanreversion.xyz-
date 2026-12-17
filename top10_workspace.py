"""Top 10 page: displays the saved nightly Top 10 list with zero live computation."""
from __future__ import annotations

from datetime import date
import streamlit as st

from backtesting_engine import _fmt_signed_pct
from risk_metrics import format_kelly, format_sharpe, format_volatility
from stock_chart_api import load_stock_history
from ticker_access import has_full_access, render_ticker_unlock
from top10_store import load_top10_snapshot


def _default_projection_date(last: date) -> date:
    anchor = max(last, date.today())
    year = min(anchor.year + 3, date.max.year)
    try:
        return anchor.replace(year=year)
    except ValueError:
        return anchor.replace(year=year, day=28)


def _open_in_backtesting(symbol: str):
    """Load the clicked ticker into Page 4's session state and navigate to 4 · Backtesting."""
    history = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
    last = date.fromisoformat(history["dates"][-1])
    st.session_state["bt_workspace_primary"] = history
    st.session_state["bt_workspace_top_primary_input"] = history["symbol"]
    st.session_state["bt_workspace_chart_removed"] = False
    st.session_state["bt_workspace_error"] = None
    st.session_state.pop("bt_workspace_locked_ticker", None)
    st.session_state["bt_workspace_projection_date"] = _default_projection_date(last)
    target = st.session_state.get("_nav_page_backtesting")
    if target is not None:
        st.switch_page(target)


def render_top10_workspace():
    """Render the Top 10 page from the saved nightly snapshot only."""
    if not has_full_access():
        render_ticker_unlock("Top 10")
        return

    st.markdown(
        """
        <style>
        .t10-title { font-size: clamp(2.0rem, 4.8vw, 3.1rem); font-weight: 900; letter-spacing: -0.04em; color: #111; margin: 0.1rem 0 0.2rem; }
        .t10-updated { font-size: 0.95rem; color: #475569; margin-bottom: 0.9rem; font-weight: 600; }
        .t10-hdr { font-size: 0.82rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; color: #334155; padding-bottom: 0.35rem; border-bottom: 2px solid #cbd5e1; }
        .t10-cell { font-size: 0.94rem; color: #111; font-variant-numeric: tabular-nums; padding-top: 0.32rem; }
        .t10-bold { font-weight: 800; color: #166534; }
        </style>
        <div class="t10-title">TOP 10</div>
        """,
        unsafe_allow_html=True,
    )

    snapshot = load_top10_snapshot()
    if not snapshot or not snapshot.get("items"):
        st.caption("Updated: —")
        st.info(
            "No saved Top 10 snapshot is available yet. The nightly job runs after market close (~6 PM ET)."
        )
        return

    run_date = str(snapshot.get("run_date") or "—")
    st.markdown(f'<div class="t10-updated">Updated: {run_date}</div>', unsafe_allow_html=True)

    col_widths = [0.45, 0.95, 2.0, 1.05, 1.8, 1.05, 1.05, 1.05, 0.95, 1.05]
    headers = [
        "#", "Ticker", "Name", "% Below Mean", "Verdict",
        "Adjusted 1Y", "Adjusted 3Y", "Volatility (ann.)", "Sharpe (1Y)", "Kelly fraction",
    ]
    hdr_cols = st.columns(col_widths)
    for col, title in zip(hdr_cols, headers):
        col.markdown(f'<div class="t10-hdr">{title}</div>', unsafe_allow_html=True)

    for idx, item in enumerate(snapshot["items"][:10], start=1):
        sym = str(item.get("ticker") or "")
        name = str(item.get("name") or sym)
        pct_below = item.get("pct_below_mean")
        pct_text = f"{float(pct_below):.1f}%" if pct_below is not None else "—"
        verdict = str(item.get("verdict") or "—")
        adj_1y = _fmt_signed_pct(item.get("adjusted_1y"))
        adj_3y = _fmt_signed_pct(item.get("adjusted_3y"))
        vol_txt = format_volatility(item.get("volatility_ann"))
        sharpe_txt = format_sharpe(item.get("sharpe_1y"))
        kelly_txt = format_kelly(item.get("kelly_fraction"))

        cols = st.columns(col_widths, vertical_alignment="center")
        cols[0].markdown(f'<div class="t10-cell"><strong>{idx}</strong></div>', unsafe_allow_html=True)
        if cols[1].button(sym, key=f"top10_open_{idx}_{sym}", use_container_width=True):
            _open_in_backtesting(sym)
        cols[2].markdown(f'<div class="t10-cell">{name}</div>', unsafe_allow_html=True)
        cols[3].markdown(f'<div class="t10-cell">{pct_text}</div>', unsafe_allow_html=True)
        cols[4].markdown(f'<div class="t10-cell">{verdict}</div>', unsafe_allow_html=True)
        cols[5].markdown(f'<div class="t10-cell t10-bold">{adj_1y}</div>', unsafe_allow_html=True)
        cols[6].markdown(f'<div class="t10-cell">{adj_3y}</div>', unsafe_allow_html=True)
        cols[7].markdown(f'<div class="t10-cell">{vol_txt}</div>', unsafe_allow_html=True)
        cols[8].markdown(f'<div class="t10-cell">{sharpe_txt}</div>', unsafe_allow_html=True)
        cols[9].markdown(f'<div class="t10-cell">{kelly_txt}</div>', unsafe_allow_html=True)
