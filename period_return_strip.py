"""Independently refreshed existing return cards, without rerendering charts."""
from html import escape

import streamlit as st

from daily_market_change import period_returns


def _lerp(a, b, t):
    return int(round(a + (b - a) * t))


def _pct_color(pct, full_saturation_at=25.0):
    if pct is None:
        return "#6b7280", "#f3f4f6"
    t = min(1.0, abs(float(pct)) / float(full_saturation_at))
    neutral = (107, 114, 128)
    target = (4, 120, 87) if pct >= 0 else (185, 28, 28)
    background = (209, 250, 229) if pct >= 0 else (254, 226, 226)
    text = tuple(_lerp(n, c, t) for n, c in zip(neutral, target))
    bg = tuple(_lerp(245, c, t) for c in background)
    return f"rgb({text[0]},{text[1]},{text[2]})", f"rgb({bg[0]},{bg[1]},{bg[2]})"


def _fmt_pct(pct):
    a, sign = abs(pct), "+" if pct >= 0 else "−"
    if a >= 1000:
        return f"{sign}{a / 100:.0f}×" if a >= 10000 else f"{sign}{a:,.0f}%"
    if a >= 100:
        return f"{sign}{a:.0f}%"
    return f"{sign}{a:.1f}%"


def _fmt_dollar(dollar):
    a, sign = abs(dollar), "+" if dollar >= 0 else "−"
    return f"{sign}${a:,.0f}" if a >= 1000 else f"{sign}${a:,.2f}"


@st.fragment(run_every="20s")
def render_period_return_strip(data):
    from live_market_quote import fetch_live_quote
    from tiingo_market_data import TiingoError
    try:
        quote = fetch_live_quote()
    except (TiingoError, OSError):
        quote = None
    view, rows = period_returns(data, quote)
    latest_date = (
        quote.get("session", "") if view["price"] is not None
        else data.index[-1].strftime("%Y-%m-%d")
    )
    price_cols = st.columns([1.4] + [1] * len(rows))
    with price_cols[0]:
        display = f'${view["price"]:,.2f}' if view["price"] is not None else "Price unavailable"
        st.markdown(
            f"""<div style="padding:6px 2px;">
            <div style="color:#6b7280;font-size:0.8rem;margin-bottom:4px;white-space:nowrap;">SOXL ({escape(latest_date)})</div>
            <div style="font-size:1.6rem;font-weight:600;color:#111827;line-height:1;white-space:nowrap;
                        font-variant-numeric:tabular-nums;">{display}</div>
            </div>""", unsafe_allow_html=True,
        )
    for i, (label, pct, dollar) in enumerate(rows):
        with price_cols[i + 1]:
            context = (
                f'<div style="color:#64748b;font-size:.65rem;margin-top:4px;" '
                f'title="Compared with the previous trading day’s close">{escape(view["context"])}</div>'
                if i == 0 else ""
            )
            if pct is None:
                st.markdown(
                    f"""<div style="padding:6px 2px;">
                    <div style="color:#6b7280;font-size:0.8rem;margin-bottom:4px;">{escape(label)}</div>
                    <div style="font-size:1.2rem;color:#9ca3af;">N/A</div>{context}
                    </div>""", unsafe_allow_html=True,
                )
                continue
            color, bg = _pct_color(pct)
            arrow = "▲" if pct >= 0 else "▼"
            st.markdown(
                f"""<div style="padding:6px 2px;">
                <div style="color:#6b7280;font-size:0.8rem;margin-bottom:4px;white-space:nowrap;">{escape(label)}</div>
                <div style="font-size:1.25rem;font-weight:600;color:{color};line-height:1.1;
                            white-space:nowrap;font-variant-numeric:tabular-nums;">{_fmt_pct(pct)}</div>
                <div style="display:inline-block;margin-top:5px;padding:1px 6px;border-radius:5px;
                            background:{bg};color:{color};font-size:0.72rem;font-weight:500;
                            white-space:nowrap;font-variant-numeric:tabular-nums;">
                    {arrow} {_fmt_dollar(dollar)}</div>{context}
                </div>""", unsafe_allow_html=True,
            )
