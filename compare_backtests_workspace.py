"""Independent Compare Backtests page (Page 5): clone of Page 4 plus side-by-side comparison."""

from datetime import date
from html import escape
import json
import math

import numpy as np
import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder
import streamlit as st

from backtesting_engine import (
    _fmt_signed_pct,
    _fmt_win_rate,
    backtest_oversold_level,
    compute_adf_pvalue,
    compute_reversion_adjusted_returns,
    render_backtest_readout_html,
    render_reversion_adjusted_html,
)
from mean_reversion_channels import CHANNELS, channel_readout, fit_channel, hit_probability
from mean_reversion_chart import render_channel_chart
from mean_reversion_evidence import analyze_evidence
from mean_reversion_readout import _current_quote, chart_position, headline_day_change, headline_price
from risk_metrics import (
    RISK_FREE,
    annualized_log_volatility,
    compute_risk_metrics,
    format_kelly,
    format_sharpe,
    format_volatility,
    is_non_reverting,
    render_risk_metrics_table_html,
)
from stock_chart_api import load_stock_history, load_stock_name, normalize_stock_symbol
from stock_ticker_lookup import render_ticker_lookup
from ticker_access import can_analyze_ticker, render_ticker_unlock

_PRIMARY = "cb_workspace_primary"
_COMPARISONS = "cb_workspace_comparisons"
_ERROR = "cb_workspace_error"
_REMOVED = "cb_workspace_chart_removed"
_TOP_PRIMARY_INPUT = "cb_workspace_top_primary_input"
_COMPARE_INPUT = "cb_workspace_compare_input"
_DATE_INPUT = "cb_workspace_projection_date"
_VIEW_REVISION = "cb_workspace_view_revision"
_CONTROL_ACK = "cb_workspace_control_ack"
_CONTROL_ERROR = "cb_workspace_control_error"
_SHOW_LINES = "cb_workspace_show_trendlines"
_CUSTOM_OVERSOLD = "cb_workspace_custom_oversold_pct"
_CUSTOM_SYMBOL = "cb_workspace_custom_symbol"
_LOCKED = "cb_workspace_locked_ticker"
_LOCKED_MODE = "cb_workspace_locked_mode"
_PAIR_A_INPUT = "cb_compare_ticker_a"
_PAIR_B_INPUT = "cb_compare_ticker_b"
_PAIR_ACTIVE = "cb_compare_active_pair"
_PAIR_ERROR = "cb_compare_error"
_PAIR_LOCKED = "cb_compare_locked_ticker"
_COLORS = {kind: color for kind, _, color in CHANNELS}

_VERDICT_RANK = {
    "WINNER": 5,
    "PROMISING — LIMITED TRACK RECORD": 4,
    "MEAN-REVERTING, NO PROVEN EDGE": 3,
    "TRENDING, NOT MEAN-REVERTING": 2,
    "LOSER": 1,
}


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_stock_history(symbol):
    return load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)


@st.cache_data(ttl=86400, show_spinner=False)
def _cached_company_name(symbol):
    try:
        return load_stock_name(symbol)
    except Exception:
        return "Company name unavailable"


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_channel(history, end_date):
    return fit_channel(history, end_date=end_date)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_oversold_backtest(history, oversold_pct_rounded):
    return backtest_oversold_level(history, oversold_pct_rounded)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_adf_pvalue(history):
    return compute_adf_pvalue(history)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_evidence(history):
    return analyze_evidence(history)


def _lock_ticker(symbol, mode):
    st.session_state[_LOCKED] = symbol
    st.session_state[_LOCKED_MODE] = mode
    st.session_state[_ERROR] = None


def _load_history(symbol):
    symbol = normalize_stock_symbol(symbol)
    symbol = "AAPL" if symbol == "APPL" else symbol
    history = _cached_stock_history(symbol)
    if history.get("symbol") != symbol:
        raise ValueError("The price feed returned a different ticker. Your chart was not replaced.")
    return history


def _add_calendar_years(day, years):
    year = min(day.year + years, date.max.year)
    try:
        return day.replace(year=year)
    except ValueError:
        return day.replace(year=year, day=28)


def _default_projection_date(last):
    return _add_calendar_years(max(last, date.today()), 3)


def _projection_control_limits(primary):
    last = date.fromisoformat(primary["dates"][-1])
    anchor = max(last, date.today())
    return anchor, _add_calendar_years(anchor, 20)


def _extend_projection_twenty_years():
    primary = st.session_state.get(_PRIMARY)
    if primary:
        _, maximum = _projection_control_limits(primary)
        st.session_state[_DATE_INPUT] = maximum


def _restore_projection_view():
    primary = st.session_state.get(_PRIMARY)
    if primary:
        last = date.fromisoformat(primary["dates"][-1])
        st.session_state[_DATE_INPUT] = _default_projection_date(last)
        st.session_state[_VIEW_REVISION] = st.session_state.get(_VIEW_REVISION, 0) + 1


def _toggle_trendlines():
    st.session_state[_SHOW_LINES] = not st.session_state.get(_SHOW_LINES, True)


def _apply_chart_control(action):
    if not isinstance(action, dict):
        return
    primary = st.session_state.get(_PRIMARY)
    action_id = action.get("id")
    if (
        not primary
        or action.get("symbol") != primary["symbol"]
        or not isinstance(action_id, str)
        or not 0 < len(action_id) <= 160
        or action_id == st.session_state.get(_CONTROL_ACK)
    ):
        return
    kind = action.get("action")
    if kind not in ("projection", "restore_view"):
        return
    st.session_state[_CONTROL_ACK] = action_id
    st.session_state[_CONTROL_ERROR] = None
    if kind == "restore_view":
        _restore_projection_view()
        return
    try:
        selected = date.fromisoformat(action["date"])
        anchor, maximum = _projection_control_limits(primary)
        if not anchor <= selected <= maximum:
            raise ValueError("Outside the continuous future range")
    except (KeyError, ValueError, TypeError):
        st.session_state[_CONTROL_ERROR] = "Choose a future date between now and 20 years ahead."
        return
    st.session_state[_DATE_INPUT] = selected


def _replace_primary(input_key=_TOP_PRIMARY_INPUT):
    try:
        requested = normalize_stock_symbol(st.session_state.get(input_key, ""))
        requested = "AAPL" if requested == "APPL" else requested
        if not can_analyze_ticker(requested):
            _lock_ticker(requested, "primary")
            return
        st.session_state.pop(_LOCKED, None)
        current = st.session_state.get(_PRIMARY)
        if current and current["symbol"] == requested and not st.session_state.get(_ERROR):
            st.session_state[input_key] = requested
            return
        history = _load_history(requested)
        st.session_state[_PRIMARY] = history
        st.session_state[_REMOVED] = False
        st.session_state[_COMPARISONS] = [
            item for item in st.session_state.get(_COMPARISONS, [])
            if item["symbol"] != history["symbol"] and can_analyze_ticker(item["symbol"])
        ]
        last = date.fromisoformat(history["dates"][-1])
        st.session_state[_DATE_INPUT] = _default_projection_date(last)
        st.session_state[_ERROR] = None
        st.session_state[input_key] = history["symbol"]
    except ValueError as exc:
        st.session_state[_ERROR] = str(exc)
    except Exception:
        st.session_state[_ERROR] = "Could not load that ticker. Price history is unavailable."


def _commit_primary_input(input_key):
    if str(st.session_state.get(input_key, "")).strip():
        _replace_primary(input_key)


def _select_lookup_ticker(symbol):
    st.session_state[_TOP_PRIMARY_INPUT] = symbol
    st.session_state.pop("cb_ticker_lookup_results", None)
    st.session_state.pop("cb_ticker_lookup_searched", None)
    _replace_primary(_TOP_PRIMARY_INPUT)


def _add_comparison():
    try:
        requested = normalize_stock_symbol(st.session_state.get(_COMPARE_INPUT, ""))
        requested = "AAPL" if requested == "APPL" else requested
        if not can_analyze_ticker(requested):
            _lock_ticker(requested, "comparison")
            return
        history = _load_history(requested)
        primary = st.session_state.get(_PRIMARY)
        symbols = {item["symbol"] for item in st.session_state.get(_COMPARISONS, [])}
        if primary:
            symbols.add(primary["symbol"])
        if history["symbol"] in symbols:
            raise ValueError(f"{history['symbol']} is already on this chart.")
        st.session_state[_COMPARISONS] = [*st.session_state.get(_COMPARISONS, []), history]
        st.session_state[_ERROR] = None
        st.session_state.pop(_LOCKED, None)
        st.session_state[_COMPARE_INPUT] = ""
    except ValueError as exc:
        st.session_state[_ERROR] = str(exc)
    except Exception:
        st.session_state[_ERROR] = "Could not load that comparison. Existing chart is unchanged."


def _remove_comparison(symbol):
    st.session_state[_COMPARISONS] = [
        item for item in st.session_state.get(_COMPARISONS, [])
        if item["symbol"] != symbol
    ]


def _remove_last_comparison():
    items = list(st.session_state.get(_COMPARISONS, []))
    if items:
        items.pop()
    st.session_state[_COMPARISONS] = items


def _remove_all_comparisons():
    st.session_state[_COMPARISONS] = []


def _remove_chart():
    st.session_state[_PRIMARY] = None
    st.session_state[_REMOVED] = True
    st.session_state[_ERROR] = None


def _restore_default():
    try:
        history = _load_history("SOXL")
        st.session_state[_PRIMARY] = history
        st.session_state[_TOP_PRIMARY_INPUT] = "SOXL"
        st.session_state[_DATE_INPUT] = _default_projection_date(
            date.fromisoformat(history["dates"][-1])
        )
        st.session_state[_REMOVED] = False
        st.session_state[_ERROR] = None
    except Exception:
        st.session_state[_ERROR] = "SOXL history is temporarily unavailable."


def _price(value):
    from crypto_assets import format_asset_price
    return format_asset_price(value)


def _probability(value):
    if value is None:
        return "Not available"
    if 0 < value < 0.001:
        return "<0.1%"
    if 0.999 < value < 1:
        return ">99.9%"
    return f"{float(value):.1%}"


def _comparison_points(primary, comparison):
    p = dict(zip(primary["dates"], primary["prices"]))
    c = dict(zip(comparison["dates"], comparison["prices"]))
    common = next((day for day in primary["dates"] if day in c), None)
    if common is None or not c[common]:
        return [], [], []
    factor = p[common] / c[common]
    days = [day for day in comparison["dates"] if day in p]
    return days, [c[day] * factor for day in days], [c[day] for day in days]


def _make_figure(primary, comparisons, model, show_lines=True):
    fig = go.Figure()
    if primary:
        positive_values = [
            float(value) for value in primary["prices"] if value and float(value) > 0
        ]
        if model and show_lines:
            positive_values += [
                float(value)
                for line in model.get("lines", {}).values()
                for value in line if value and float(value) > 0
            ]
        for comparison in comparisons:
            _, scaled, _ = _comparison_points(primary, comparison)
            positive_values += [float(value) for value in scaled if value and value > 0]
        floor = min(positive_values) * 0.72 if positive_values else None

        fig.add_trace(go.Scatter(
            x=primary["dates"], y=primary["prices"], mode="lines",
            name=f"{primary['symbol']} · actual", line={"color": "#283d3a", "width": 2.5},
            hovertemplate="%{x|%b %d, %Y}<br>Actual: $%{y:,.2f}<extra></extra>",
        ))
        if model and show_lines and model.get("line_dates"):
            custom = []
            for index, day in enumerate(model["line_dates"]):
                bits = [day]
                for kind in ("upper", "median", "lower"):
                    target = model["lines"][kind][index]
                    prob = (
                        hit_probability(model, target, day)
                        if day >= model["last_date"] else None
                    )
                    bits += [
                        _price(target),
                        (_probability(prob) if day >= model["last_date"]
                         else "Historical date — not a forecast"),
                    ]
                custom.append(bits)
            for kind in ("upper", "median", "lower"):
                fig.add_trace(go.Scatter(
                    x=model["line_dates"], y=model["lines"][kind], mode="lines",
                    name={"upper": "Upper trend", "median": "Mean trend", "lower": "Lower trend"}[kind],
                    line={"color": _COLORS[kind], "width": 2, "dash": "solid"},
                    customdata=custom,
                    hoverinfo="none",
                ))
        palette = ["#b47a48", "#7086a0", "#9a6680", "#7e8e4c"]
        for i, comparison in enumerate(comparisons):
            days, scaled, actual = _comparison_points(primary, comparison)
            if days:
                fig.add_trace(go.Scatter(
                    x=days, y=scaled, mode="lines", name=f"{comparison['symbol']} · normalized",
                    line={"color": palette[i % len(palette)], "width": 1.8},
                    customdata=actual,
                    hovertemplate=(
                        "%{x|%b %d, %Y}<br>Normalized: $%{y:,.2f}"
                        "<br>Actual stock price: $%{customdata:,.2f}<extra></extra>"
                    ),
                ))
    fig.update_layout(
        height=520, margin={"l": 18, "r": 18, "t": 18, "b": 38},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#40504e", "family": "sans-serif", "size": 13},
        showlegend=bool(primary), hovermode="closest",
        hoverlabel={"font": {"size": 18}, "namelength": -1},
        dragmode="pan",
        legend={"orientation": "h", "y": 1.08, "x": 0},
        xaxis={"title": "Date", "showgrid": True, "gridcolor": "rgba(91,111,106,.13)",
               "zeroline": False, "rangeslider": {"visible": False}},
        yaxis={"title": "Price (USD; comparisons rebased)", "type": "log",
               "automargin": True,
               "tickprefix": "$", "tickformat": "$,.2~f", "showgrid": True,
               "showexponent": "none", "minorloglabels": "none",
               "gridcolor": "rgba(91,111,106,.13)", "zeroline": False,
               **({"range": [math.log10(floor),
                             math.log10(max(positive_values) * 1.08)]}
                  if primary and floor and positive_values else {})},
    )
    if primary and positive_values:
        low, high = math.log10(floor), math.log10(max(positive_values) * 1.15)
        ticks = [10 ** (low + (high - low) * i / 5) for i in range(6)]
        from crypto_assets import format_asset_price
        labels = [
            format_asset_price(value) if value < 0.01 else
            f"${value:,.2f}" if value < 1 else
            f"${value:,.1f}".rstrip("0").rstrip(".") if value < 10 else
            f"${value:,.0f}" for value in ticks
        ]
        fig.update_yaxes(
            tickmode="array", tickvals=ticks, ticktext=labels,
            minor={"ticks": "", "showgrid": False}, minorloglabels="none",
        )
    return fig


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_future_figure(primary, comparisons, end_date, show_lines):
    model = _cached_channel(primary, end_date)
    return _make_figure(primary, comparisons, model, show_lines=show_lines).to_plotly_json()


def _future_control_payload(primary, comparisons, show_lines):
    if not primary:
        return None, None
    anchor, maximum = _projection_control_limits(primary)
    controls = {
        "anchor_date": anchor.isoformat(),
        "maximum_date": maximum.isoformat(),
        "default_date": _default_projection_date(
            date.fromisoformat(primary["dates"][-1])
        ).isoformat(),
        "acknowledged_action_id": st.session_state.get(_CONTROL_ACK),
        "error": st.session_state.get(_CONTROL_ERROR),
    }
    try:
        future_figure = _cached_future_figure(primary, comparisons, maximum.isoformat(), show_lines)
        future_figure = json.loads(json.dumps(future_figure, cls=PlotlyJSONEncoder))
    except ValueError:
        future_figure = None
        controls["error"] = "This stock's 20-year projection exceeds the numerical price range."
    return future_figure, controls


def _annualized_log_volatility(history):
    """Annualized volatility of daily log returns over full available history."""
    return annualized_log_volatility((history or {}).get("prices") or [])


def build_ticker_comparison_snapshot(history):
    """Collect existing evidence, channel, backtest, and reversion-adjusted outputs for one ticker."""
    last = date.fromisoformat(history["dates"][-1])
    model = _cached_channel(history, last.isoformat())
    _, current_gap, _ = chart_position(history, model, last)
    evidence = _cached_evidence(history)
    adf_pvalue = evidence.get("adf_pvalue")
    is_oversold = current_gap is not None and float(current_gap) < 0.0

    backtest = None
    adjusted = None
    if is_oversold:
        oversold_pct = round(abs(float(current_gap)), 1)
        backtest = _cached_oversold_backtest(history, oversold_pct)
        adjusted = compute_reversion_adjusted_returns(backtest, adf_pvalue)

    return {
        "symbol": str(history["symbol"]),
        "verdict": evidence.get("verdict") or "—",
        "pull_strength": evidence.get("pull_strength") or "—",
        "half_life_days": evidence.get("half_life_days"),
        "adf_pvalue": adf_pvalue,
        "slope_pct": model.get("slope_pct"),
        "current_gap": float(current_gap) if current_gap is not None else None,
        "is_oversold": is_oversold,
        "backtest": backtest,
        "adjusted": adjusted,
        "volatility_ann": _annualized_log_volatility(history),
    }


def _horizon_map(result):
    if not result:
        return {}
    return {h["short_label"]: h for h in result.get("horizons") or []}


def _is_finite_num(value):
    return value is not None and isinstance(value, (int, float)) and math.isfinite(float(value))


def _compare_pair_winners(val_a, val_b, higher_is_better=True):
    if not (_is_finite_num(val_a) and _is_finite_num(val_b)):
        return False, False
    fa, fb = float(val_a), float(val_b)
    if math.isclose(fa, fb, rel_tol=1e-9, abs_tol=1e-12):
        return False, False
    if higher_is_better:
        return fa > fb, fb > fa
    return fa < fb, fb < fa


def _wrap_bold(text, bold):
    escaped = escape(str(text))
    return f"<strong>{escaped}</strong>" if bold else escaped


def _fmt_pull_cell(snap, bold_hl, bold_p):
    pull = escape(str(snap.get("pull_strength") or "—"))
    hl = snap.get("half_life_days")
    p = snap.get("adf_pvalue")
    hl_text = f"{float(hl):.1f}d" if (_is_finite_num(hl) and float(hl) > 0) else "—"
    p_text = f"{float(p):.3f}" if _is_finite_num(p) else "—"
    hl_html = f"<strong>{escape(hl_text)}</strong>" if bold_hl else escape(hl_text)
    p_html = f"<strong>{escape(p_text)}</strong>" if bold_p else escape(p_text)
    return f"{pull} (half-life {hl_html}, ADF p = {p_html})"


def render_compare_backtests_table_html(snap_a, snap_b):
    """Render the single side-by-side comparison table (columns = A | B) with better values bolded."""
    bt_a, bt_b = _horizon_map(snap_a.get("backtest")), _horizon_map(snap_b.get("backtest"))
    adj_a, adj_b = _horizon_map(snap_a.get("adjusted")), _horizon_map(snap_b.get("adjusted"))

    def _bt_text_and_val(snap, hmap, horizon, field, formatter):
        if not snap.get("is_oversold"):
            return "not oversold", None
        row = hmap.get(horizon)
        val = row.get(field) if row else None
        return formatter(val), val

    def _row_pair(label, text_a, val_a, text_b, val_b, higher_is_better=True):
        win_a, win_b = _compare_pair_winners(val_a, val_b, higher_is_better=higher_is_better)
        return (
            f"<tr><th>{escape(label)}</th>"
            f"<td>{_wrap_bold(text_a, win_a)}</td>"
            f"<td>{_wrap_bold(text_b, win_b)}</td></tr>"
        )

    rows = []

    # 1. Verdict
    rank_a = _VERDICT_RANK.get(snap_a["verdict"])
    rank_b = _VERDICT_RANK.get(snap_b["verdict"])
    rows.append(_row_pair("Verdict", snap_a["verdict"], rank_a, snap_b["verdict"], rank_b, higher_is_better=True))

    # 2. Pull (half-life, ADF p) — lower half-life and lower ADF p are better
    hl_a = snap_a["half_life_days"] if (_is_finite_num(snap_a["half_life_days"]) and float(snap_a["half_life_days"]) > 0) else None
    hl_b = snap_b["half_life_days"] if (_is_finite_num(snap_b["half_life_days"]) and float(snap_b["half_life_days"]) > 0) else None
    win_hl_a, win_hl_b = _compare_pair_winners(hl_a, hl_b, higher_is_better=False)
    win_p_a, win_p_b = _compare_pair_winners(snap_a["adf_pvalue"], snap_b["adf_pvalue"], higher_is_better=False)
    rows.append(
        "<tr><th>Pull (half-life, ADF p)</th>"
        f"<td>{_fmt_pull_cell(snap_a, win_hl_a, win_p_a)}</td>"
        f"<td>{_fmt_pull_cell(snap_b, win_hl_b, win_p_b)}</td></tr>"
    )

    # 3. Mean slope %/yr — higher is better
    slope_a, slope_b = snap_a["slope_pct"], snap_b["slope_pct"]
    rows.append(_row_pair(
        "Mean slope %/yr",
        f"{float(slope_a):+.2f}%" if _is_finite_num(slope_a) else "—", slope_a,
        f"{float(slope_b):+.2f}%" if _is_finite_num(slope_b) else "—", slope_b,
        higher_is_better=True,
    ))

    # 4. Current % vs mean — deeper below mean (more negative) is more oversold
    gap_a, gap_b = snap_a["current_gap"], snap_b["current_gap"]
    rows.append(_row_pair(
        "Current % vs mean",
        f"{float(gap_a):+.1f}%" if _is_finite_num(gap_a) else "—", gap_a,
        f"{float(gap_b):+.1f}%" if _is_finite_num(gap_b) else "—", gap_b,
        higher_is_better=False,
    ))

    # 5. Episodes at >= current deviation
    ep_a_val = snap_a["backtest"]["episode_count"] if snap_a.get("is_oversold") and snap_a.get("backtest") else None
    ep_b_val = snap_b["backtest"]["episode_count"] if snap_b.get("is_oversold") and snap_b.get("backtest") else None
    ep_a_txt = str(ep_a_val) if ep_a_val is not None else "not oversold"
    ep_b_txt = str(ep_b_val) if ep_b_val is not None else "not oversold"
    rows.append(_row_pair(
        "Episodes at ≥ current deviation",
        ep_a_txt, ep_a_val, ep_b_txt, ep_b_val,
        higher_is_better=True,
    ))

    # 6-9. Median return 1M / 6M / 1Y / 3Y
    for short_label in ("1M", "6M", "1Y", "3Y"):
        ta, va = _bt_text_and_val(snap_a, bt_a, short_label, "median", _fmt_signed_pct)
        tb, vb = _bt_text_and_val(snap_b, bt_b, short_label, "median", _fmt_signed_pct)
        rows.append(_row_pair(f"Median return {short_label}", ta, va, tb, vb, higher_is_better=True))

    # 10. % profitable 1Y
    ta, va = _bt_text_and_val(snap_a, bt_a, "1Y", "pct_positive", _fmt_win_rate)
    tb, vb = _bt_text_and_val(snap_b, bt_b, "1Y", "pct_positive", _fmt_win_rate)
    rows.append(_row_pair("% profitable 1Y", ta, va, tb, vb, higher_is_better=True))

    # 11. Worst 1Y
    ta, va = _bt_text_and_val(snap_a, bt_a, "1Y", "worst", _fmt_signed_pct)
    tb, vb = _bt_text_and_val(snap_b, bt_b, "1Y", "worst", _fmt_signed_pct)
    rows.append(_row_pair("Worst 1Y", ta, va, tb, vb, higher_is_better=True))

    # 12. Any-day median 1Y
    ta, va = _bt_text_and_val(snap_a, bt_a, "1Y", "baseline_median", _fmt_signed_pct)
    tb, vb = _bt_text_and_val(snap_b, bt_b, "1Y", "baseline_median", _fmt_signed_pct)
    rows.append(_row_pair("Any-day median 1Y", ta, va, tb, vb, higher_is_better=True))

    # 13-14. Adjusted expected return 1Y / 3Y
    for short_label in ("1Y", "3Y"):
        ta, va = _bt_text_and_val(snap_a, adj_a, short_label, "adjusted", _fmt_signed_pct)
        tb, vb = _bt_text_and_val(snap_b, adj_b, short_label, "adjusted", _fmt_signed_pct)
        rows.append(_row_pair(f"Adjusted expected return {short_label}", ta, va, tb, vb, higher_is_better=True))

    # 15. Volatility (ann.) — shown even when not oversold; lower is better
    vol_a = snap_a.get("volatility_ann")
    vol_b = snap_b.get("volatility_ann")
    vol_a_val = float(vol_a) if (_is_finite_num(vol_a) and float(vol_a) > 0) else None
    vol_b_val = float(vol_b) if (_is_finite_num(vol_b) and float(vol_b) > 0) else None
    rows.append(_row_pair(
        "Volatility (ann.)",
        format_volatility(vol_a_val), vol_a_val,
        format_volatility(vol_b_val), vol_b_val,
        higher_is_better=False,
    ))

    # 16-17. Sharpe (1Y) and Kelly fraction — "—" if not oversold, non-reverting (ADF p >= 0.05), or missing data
    adj1_a = (adj_a.get("1Y") or {}).get("adjusted") if snap_a.get("is_oversold") else None
    adj1_b = (adj_b.get("1Y") or {}).get("adjusted") if snap_b.get("is_oversold") else None
    non_rev_a = is_non_reverting(verdict=snap_a.get("verdict"), adf_pvalue=snap_a.get("adf_pvalue"))
    non_rev_b = is_non_reverting(verdict=snap_b.get("verdict"), adf_pvalue=snap_b.get("adf_pvalue"))
    sharpe_a = (float(adj1_a) - RISK_FREE) / vol_a_val if (_is_finite_num(adj1_a) and vol_a_val and not non_rev_a) else None
    sharpe_b = (float(adj1_b) - RISK_FREE) / vol_b_val if (_is_finite_num(adj1_b) and vol_b_val and not non_rev_b) else None
    rows.append(_row_pair(
        "Sharpe (1Y)",
        format_sharpe(sharpe_a), sharpe_a,
        format_sharpe(sharpe_b), sharpe_b,
        higher_is_better=True,
    ))

    kelly_a = (float(adj1_a) - RISK_FREE) / (vol_a_val ** 2) if (_is_finite_num(adj1_a) and vol_a_val and not non_rev_a) else None
    kelly_b = (float(adj1_b) - RISK_FREE) / (vol_b_val ** 2) if (_is_finite_num(adj1_b) and vol_b_val and not non_rev_b) else None
    rows.append(_row_pair(
        "Kelly fraction",
        format_kelly(kelly_a), kelly_a,
        format_kelly(kelly_b), kelly_b,
        higher_is_better=True,
    ))

    return (
        "<style>"
        ".cb-compare-table{width:100%;max-width:860px;border-collapse:collapse;font-size:0.93rem;"
        "font-variant-numeric:tabular-nums;background:#fff;border:1px solid #cbd5e1;margin:0.5rem 0 0.25rem;}"
        ".cb-compare-table th,.cb-compare-table td{padding:0.46rem 0.7rem;border-bottom:1px solid #e2e8f0;color:#111;}"
        ".cb-compare-table thead th{background:#f1f5f9;font-weight:750;color:#1e293b;text-align:right;}"
        ".cb-compare-table thead th:first-child{text-align:left;}"
        ".cb-compare-table tbody th{text-align:left;font-weight:650;color:#334155;}"
        ".cb-compare-table tbody td{text-align:right;}"
        ".cb-compare-table tbody td strong{font-weight:800;color:#0f172a;}"
        "</style>"
        '<table class="cb-compare-table">'
        f"<thead><tr><th>Metric</th><th>{escape(snap_a['symbol'])}</th><th>{escape(snap_b['symbol'])}</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def _render_compare_backtests_section():
    """Page-5-only side-by-side backtest comparison section."""
    if _PAIR_A_INPUT not in st.session_state:
        st.session_state[_PAIR_A_INPUT] = "SOXL"
    if _PAIR_B_INPUT not in st.session_state:
        st.session_state[_PAIR_B_INPUT] = "BTC"

    with st.container(border=True, key="cb_compare_backtests_section"):
        st.subheader("Compare backtests")
        with st.form("cb_compare_backtests_form"):
            col_a, col_b, col_btn = st.columns([2.2, 2.2, 1.2], vertical_alignment="bottom")
            col_a.text_input("Ticker A", key=_PAIR_A_INPUT, placeholder="e.g. SOXL")
            col_b.text_input("Ticker B", key=_PAIR_B_INPUT, placeholder="e.g. BTC")
            submitted = col_btn.form_submit_button("Compare", type="primary", use_container_width=True)

        if submitted:
            st.session_state[_PAIR_ERROR] = None
            st.session_state.pop(_PAIR_LOCKED, None)
            try:
                sym_a = normalize_stock_symbol(st.session_state.get(_PAIR_A_INPUT, ""))
                sym_b = normalize_stock_symbol(st.session_state.get(_PAIR_B_INPUT, ""))
                sym_a = "AAPL" if sym_a == "APPL" else sym_a
                sym_b = "AAPL" if sym_b == "APPL" else sym_b
                for sym in (sym_a, sym_b):
                    if not can_analyze_ticker(sym):
                        st.session_state[_PAIR_LOCKED] = sym
                        st.session_state.pop(_PAIR_ACTIVE, None)
                        break
                else:
                    st.session_state[_PAIR_ACTIVE] = (sym_a, sym_b)
            except ValueError as exc:
                st.session_state[_PAIR_ERROR] = str(exc)

        locked_pair = st.session_state.get(_PAIR_LOCKED)
        if locked_pair and not can_analyze_ticker(locked_pair):
            render_ticker_unlock(locked_pair)
            return
        elif locked_pair and can_analyze_ticker(locked_pair):
            st.session_state.pop(_PAIR_LOCKED, None)

        if st.session_state.get(_PAIR_ERROR):
            st.error(st.session_state[_PAIR_ERROR])

        pair = st.session_state.get(_PAIR_ACTIVE)
        if pair:
            sym_a, sym_b = pair
            if not can_analyze_ticker(sym_a):
                render_ticker_unlock(sym_a)
                return
            if not can_analyze_ticker(sym_b):
                render_ticker_unlock(sym_b)
                return
            try:
                with st.spinner(f"Comparing {sym_a} and {sym_b}…"):
                    hist_a = _load_history(sym_a)
                    hist_b = _load_history(sym_b)
                    snap_a = build_ticker_comparison_snapshot(hist_a)
                    snap_b = build_ticker_comparison_snapshot(hist_b)
                st.markdown(
                    render_compare_backtests_table_html(snap_a, snap_b),
                    unsafe_allow_html=True,
                )
            except ValueError as exc:
                st.error(str(exc))
            except Exception:
                st.error("Could not load price history for one of those tickers.")


def render_compare_backtests_workspace():
    """Render Page 5: Compare Backtests (exact clone of Page 4 + Compare backtests section)."""
    for key, initial in ((_COMPARISONS, []), (_ERROR, None), (_SHOW_LINES, True)):
        if key not in st.session_state:
            st.session_state[key] = initial

    locked = st.session_state.get(_LOCKED)
    if locked and can_analyze_ticker(locked):
        if st.session_state.get(_LOCKED_MODE) == "comparison":
            st.session_state[_COMPARE_INPUT] = locked
            _add_comparison()
        else:
            st.session_state[_TOP_PRIMARY_INPUT] = locked
            _replace_primary(_TOP_PRIMARY_INPUT)

    if st.session_state.get(_LOCKED):
        render_ticker_unlock(st.session_state[_LOCKED])
        return

    # Page-5-only Compare backtests section
    _render_compare_backtests_section()

    if not st.session_state.get(_PRIMARY) and not st.session_state.get(_REMOVED):
        with st.spinner("Loading SOXL…"):
            _restore_default()

    primary = st.session_state.get(_PRIMARY)
    model, rows, selected, current_gap, adf_pvalue = None, [], None, None, None
    if primary:
        last = date.fromisoformat(primary["dates"][-1])
        suggested = _default_projection_date(last)
        value = st.session_state.get(_DATE_INPUT, suggested)
        if not isinstance(value, date) or value < last:
            value = suggested
        st.session_state[_DATE_INPUT] = value
        try:
            model = _cached_channel(primary, value.isoformat())
        except ValueError:
            value = last
            st.session_state[_DATE_INPUT] = value
            model = _cached_channel(primary, value.isoformat())
        selected = value
        rows = channel_readout(model, selected) if model.get("has_mean") else []
        _, current_gap, _ = chart_position(primary, model, last)
        adf_pvalue = _cached_adf_pvalue(primary)

    # 1. Current distance below mean trendline + historical profit readout
    if primary and current_gap is not None:
        symbol = escape(str(primary["symbol"]))
        company = escape(str(_cached_company_name(primary["symbol"])))
        quote = _current_quote(str(primary["symbol"]))
        price_text, price_time = headline_price(primary, quote)
        day_change, day_context = headline_day_change(primary, quote)
        if current_gap < 0:
            position_line = f"Currently {abs(current_gap):.1f}% BELOW its mean trendline"
            position_color = "#166534"
        elif current_gap > 0:
            position_line = f"Currently {abs(current_gap):.1f}% ABOVE its mean trendline (not currently oversold)"
            position_color = "#991b1b"
        else:
            position_line = "Currently ON its mean trendline"
            position_color = "#334155"

        st.markdown(
            f"""
            <style>
            .bt-hero {{ color: #111; margin: 0.1rem 0 0.5rem; line-height: 1.15; }}
            .bt-hero .bt-ticker {{ font-size: clamp(2.1rem, 5.5vw, 3.6rem); font-weight: 900; letter-spacing: -0.04em; }}
            .bt-hero .bt-price {{ font-size: clamp(1.35rem, 2.8vw, 1.9rem); font-weight: 800; margin-top: 0.2rem; }}
            .bt-hero .bt-meta {{ font-size: 0.85rem; color: #475569; margin-bottom: 0.2rem; }}
            .bt-hero .bt-position {{ font-size: clamp(1.25rem, 2.6vw, 1.75rem); font-weight: 850; color: {position_color}; margin-top: 0.35rem; }}
            </style>
            <section class="bt-hero" aria-label="Current oversold status">
              <div class="bt-ticker">BACKTESTING: {symbol}</div>
              <div class="bt-meta">{company}</div>
              <div class="bt-price">{escape(price_text)} · {escape(day_change)}</div>
              <div class="bt-meta">{escape(price_time)} · {escape(day_context)}</div>
              <div class="bt-position">{escape(position_line)}</div>
            </section>
            """,
            unsafe_allow_html=True,
        )
        if current_gap < 0:
            oversold_now = round(abs(float(current_gap)), 1)
            top_result = _cached_oversold_backtest(primary, oversold_now)
            st.markdown(
                render_backtest_readout_html(
                    top_result,
                    f"Historical profit when bought at least {oversold_now:.1f}% below the mean trendline",
                ),
                unsafe_allow_html=True,
            )
            adj_top_html = render_reversion_adjusted_html(top_result, adf_pvalue, prices=primary["prices"])
            if adj_top_html:
                st.markdown(adj_top_html, unsafe_allow_html=True)
            else:
                st.markdown(
                    render_risk_metrics_table_html(compute_risk_metrics(primary["prices"], None)),
                    unsafe_allow_html=True,
                )
            if top_result.get("episodes"):
                with st.expander(f"Inspect the {top_result['episode_count']} historical buy episodes (≥ {oversold_now:.1f}% below mean)"):
                    st.dataframe(top_result["episodes"], hide_index=True, use_container_width=True)
        else:
            st.caption(
                f"{primary['symbol']} is currently above its mean trendline. "
                "Use the custom oversold box below the chart to backtest any % below the mean."
            )
            st.markdown(
                render_risk_metrics_table_html(compute_risk_metrics(primary["prices"], None)),
                unsafe_allow_html=True,
            )

    # 2. TICKER LOOKUP & ENTER TICKER
    render_ticker_lookup(_select_lookup_ticker, key_prefix="cb")
    with st.container(border=True, key="cb_replace_primary_top_form"):
        a, b = st.columns([5, 1])
        a.text_input(
            "Enter stock ticker",
            key=_TOP_PRIMARY_INPUT,
            placeholder="SOXL, AAPL, or another ticker",
            on_change=_commit_primary_input,
            args=(_TOP_PRIMARY_INPUT,),
        )
        b.write("")
        st.button(
            "Replace primary",
            type="primary",
            key="cb_replace_primary_top",
            use_container_width=True,
            on_click=_replace_primary,
            args=(_TOP_PRIMARY_INPUT,),
        )

    if st.session_state.get(_ERROR):
        st.error(st.session_state[_ERROR])

    # 3. CHART & CONTROLS
    if primary:
        show_lines = st.session_state.get(_SHOW_LINES, True)
        c1, c2, c3, c4 = st.columns([3.2, 1.3, 1.4, 1.6], vertical_alignment="bottom")
        c1.date_input(
            "Projection and readout date",
            min_value=date.fromisoformat(primary["dates"][-1]),
            max_value=date.max,
            key=_DATE_INPUT,
            help="Extend the three straight trend lines to your chosen future date.",
        )
        c2.button(
            "Extend 20 years",
            key="cb_extend_twenty_years",
            on_click=_extend_projection_twenty_years,
            use_container_width=True,
        )
        c3.button(
            "Restore 3-year view",
            key="cb_restore_projection_view",
            on_click=_restore_projection_view,
            use_container_width=True,
        )
        c4.button(
            "Hide three trendlines" if show_lines else "Draw all three trendlines",
            key="cb_toggle_three_lines",
            on_click=_toggle_trendlines,
            use_container_width=True,
        )

        comparisons = st.session_state.get(_COMPARISONS, [])
        figure = _make_figure(primary, comparisons, model, show_lines=show_lines)
        figure.update_layout(
            uirevision=(
                f"cb:{primary['symbol']}:{selected}:{show_lines}:"
                f"{st.session_state.get(_VIEW_REVISION, 0)}"
            ),
        )
        future_figure, future_controls = _future_control_payload(primary, comparisons, show_lines)
        render_channel_chart(
            figure,
            primary,
            model,
            rows if show_lines else [],
            selected,
            future_figure=future_figure,
            future_controls=future_controls,
            on_action=_apply_chart_control,
            key_prefix="compare_backtests_workspace",
        )

        controls = st.columns([1, 1, 1, 2])
        controls[0].button("Remove chart", on_click=_remove_chart, key="cb_remove_primary")
        controls[1].button(
            "Remove last added",
            on_click=_remove_last_comparison,
            disabled=not comparisons,
            key="cb_remove_last_comparison",
        )
        controls[2].button(
            "Remove all comparisons",
            on_click=_remove_all_comparisons,
            disabled=not comparisons,
            key="cb_remove_all_comparisons",
        )
        controls[3].caption(
            f"{primary['symbol']} · adjusted daily close · through {primary.get('through', '—')}"
        )

        # 4. UNDERNEATH THE CHART: Custom oversold percentage box + readout
        if st.session_state.get(_CUSTOM_SYMBOL) != primary["symbol"]:
            st.session_state[_CUSTOM_SYMBOL] = primary["symbol"]
            default_pct = round(abs(float(current_gap)), 1) if (current_gap is not None and current_gap < 0) else 30.0
            st.session_state[_CUSTOM_OVERSOLD] = max(1.0, min(95.0, default_pct))

        with st.container(border=True, key="cb_custom_oversold_box"):
            st.subheader("Backtest a custom oversold percentage")
            custom_pct = st.number_input(
                f"Enter % below the mean trendline for {primary['symbol']} (e.g. 30, 50, 65)",
                min_value=1.0,
                max_value=95.0,
                step=1.0,
                format="%.1f",
                key=_CUSTOM_OVERSOLD,
            )
            custom_result = _cached_oversold_backtest(primary, round(float(custom_pct), 1))
            st.markdown(
                render_backtest_readout_html(
                    custom_result,
                    f"Historical profit when {primary['symbol']} was bought at least {custom_pct:.1f}% below its mean",
                ),
                unsafe_allow_html=True,
            )
            adj_custom_html = render_reversion_adjusted_html(custom_result, adf_pvalue, prices=primary["prices"])
            if adj_custom_html:
                st.markdown(adj_custom_html, unsafe_allow_html=True)
            else:
                st.markdown(
                    render_risk_metrics_table_html(compute_risk_metrics(primary["prices"], None)),
                    unsafe_allow_html=True,
                )
            if custom_result.get("episodes"):
                with st.expander(f"Inspect the {custom_result['episode_count']} historical buy episodes (≥ {custom_pct:.1f}% below mean)"):
                    st.dataframe(custom_result["episodes"], hide_index=True, use_container_width=True)

        # 5. COMPARE STOCKS
        with st.container(border=True):
            st.subheader("Compare stocks")
            with st.form("cb_add_comparison_form"):
                a, b = st.columns([5, 1])
                a.text_input(
                    "Add comparison stock",
                    key=_COMPARE_INPUT,
                    placeholder="Add a second, third, or fourth stock",
                )
                b.write("")
                st.form_submit_button(
                    "Add comparison",
                    use_container_width=True,
                    on_click=_add_comparison,
                )
        for history in comparisons:
            left, right = st.columns([1, 5])
            left.button(
                f"Remove {history['symbol']}",
                key=f"cb_remove_{history['symbol']}",
                on_click=_remove_comparison,
                args=(history["symbol"],),
            )
            right.caption(
                f"{history['symbol']} · normalized to primary price at first common date · "
                "true adjusted prices remain available on hover"
            )
    else:
        st.info("No stock selected. Enter a ticker above or restore the SOXL example.")
        st.button("Show SOXL example", on_click=_restore_default, key="cb_restore_default", type="primary")
