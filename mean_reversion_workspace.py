"""Chart-first stock research workspace for the Mean Reversion page."""

from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from html import escape
import math

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from mean_reversion_channels import CHANNELS, channel_readout, hit_probability, fit_channel
from mean_reversion_chart import render_channel_chart
from mean_reversion_examples import render_illustrated_rankings
from mean_reversion_history import active_history_window, render_history_window
from mean_reversion_readout import POSITION_DATE, render_stock_readout, render_score_details
from mean_reversion_winner import (
    CONFIG,
    analyze_winner,
    normalize_scores,
)
from mean_reversion_evidence import analyze_evidence
from risk_metrics import compute_history_risk_metrics, render_risk_metrics_table_html
from stock_chart_api import load_stock_history, load_stock_name, normalize_stock_symbol
from stock_ticker_lookup import (
    render_ticker_lookup,
    RESULTS_KEY as _LOOKUP_RESULTS,
    SEARCHED_KEY as _LOOKUP_SEARCHED,
)
from ticker_access import can_analyze_ticker, render_ticker_unlock

_PRIMARY = "mr_workspace_primary"
_COMPARISONS = "mr_workspace_comparisons"
_ERROR = "mr_workspace_error"
_AUTO_INIT = "mr_workspace_auto_initialized"
_REMOVED = "mr_workspace_chart_removed"
_PRIMARY_INPUT = "mr_workspace_primary_input"
_TOP_PRIMARY_INPUT = "mr_workspace_top_primary_input"
_COMPARE_INPUT = "mr_workspace_compare_input"
_DATE_INPUT = "mr_workspace_projection_date"
_WINDOW_LAST = "mr_workspace_window_last_date"
_DEFAULT_HORIZON = "mr_workspace_default_horizon"
_VIEW_REVISION = "mr_workspace_view_revision"
_CONTROL_ACK = "mr_workspace_control_ack"
_CONTROL_ERROR = "mr_workspace_control_error"
_SCORE_STYLE = "mr_workspace_score_style"
_COLORS = {kind: color for kind, _, color in CHANNELS}
_LOCKED = "mr_workspace_locked_ticker"
_LOCKED_MODE = "mr_workspace_locked_mode"


def _lock_ticker(symbol, mode):
    st.session_state[_LOCKED] = symbol
    st.session_state[_LOCKED_MODE] = mode
    st.session_state[_ERROR] = None


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_stock_history(symbol):
    """Cache full available adjusted daily history."""
    return load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)


@st.cache_data(ttl=86400, show_spinner=False)
def _cached_company_name(symbol):
    try:
        return load_stock_name(symbol)
    except Exception:
        return "Company name unavailable"


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_channel(history, end_date):
    """Seven-year weighted straight channel (invalidates the former OLS cache)."""
    return fit_channel(history, end_date=end_date)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_reference_analyses():
    """Use all five fixed reference securities; never normalize a partial set."""
    def load(symbol):
        try:
            return symbol, analyze_winner(load_stock_history(
                symbol, start_date="1900-01-01", tiingo_only=True))
        except Exception:
            return symbol, None
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(load, CONFIG["reference_symbols"]))
    return ({s: a for s, a in rows if a is not None},
            [s for s, a in rows if a is None])


def _load_history(symbol):
    symbol = normalize_stock_symbol(symbol)
    symbol = "AAPL" if symbol == "APPL" else symbol
    history = _cached_stock_history(symbol)
    if history.get("symbol") != symbol:
        raise ValueError("The price feed returned a different ticker. Your chart was not replaced.")
    return history


def _replacement_error(input_key, reason):
    requested = str(st.session_state.get(input_key, "")).strip().upper()[:30]
    primary = st.session_state.get(_PRIMARY)
    retained = f"Still showing {primary['symbol']}." if primary else "No stock is currently plotted."
    return f"Could not load {requested or 'the entered ticker'}. {retained} {reason}"


def _add_calendar_years(day, years):
    year = min(day.year + years, date.max.year)
    try:
        return day.replace(year=year)
    except ValueError:
        return day.replace(year=year, day=28)


def _default_projection_date(last, full_last=None):
    anchor = max(last, date.today()) if (full_last is None or last >= full_last) else last
    return _add_calendar_years(anchor, 3)


def _projection_control_limits(primary, full_primary=None):
    last = date.fromisoformat(primary["dates"][-1])
    full_last = date.fromisoformat(full_primary["dates"][-1]) if full_primary else last
    anchor = max(last, date.today()) if last >= full_last else last
    return anchor, _add_calendar_years(anchor, 20)


def _active_primary():
    full_primary = st.session_state.get(_PRIMARY)
    return active_history_window(full_primary) if full_primary else None


def _extend_projection_twenty_years():
    """Choose a calendar horizon without changing the historical fit."""
    full_primary = st.session_state.get(_PRIMARY)
    primary = _active_primary()
    if primary:
        _, maximum = _projection_control_limits(primary, full_primary)
        st.session_state[_DATE_INPUT] = maximum


def _restore_projection_view():
    """Restore the three-year horizon and discard only the chart's zoom/pan."""
    full_primary = st.session_state.get(_PRIMARY)
    primary = _active_primary()
    if primary:
        last = date.fromisoformat(primary["dates"][-1])
        full_last = date.fromisoformat(full_primary["dates"][-1]) if full_primary else last
        st.session_state[_DATE_INPUT] = _default_projection_date(last, full_last)
        st.session_state[_VIEW_REVISION] = st.session_state.get(_VIEW_REVISION, 0) + 1


def _analysis_window_changed():
    """Refit the displayed window without retaining a zoom from the old one."""
    st.session_state[_VIEW_REVISION] = st.session_state.get(_VIEW_REVISION, 0) + 1


def _apply_chart_control(action):
    """Acknowledge iframe actions before constructing the date-input widget."""
    if not isinstance(action, dict):
        return
    full_primary = st.session_state.get(_PRIMARY)
    primary = _active_primary()
    action_id = action.get("id")
    if (not primary or action.get("symbol") != primary["symbol"]
            or not isinstance(action_id, str) or not 0 < len(action_id) <= 160
            or action_id == st.session_state.get(_CONTROL_ACK)):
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
        anchor, maximum = _projection_control_limits(primary, full_primary)
        if not anchor <= selected <= maximum:
            raise ValueError("Outside the continuous future range")
    except (KeyError, ValueError, TypeError):
        st.session_state[_CONTROL_ERROR] = "Choose a future date between now and 20 years ahead."
        return
    st.session_state[_DATE_INPUT] = selected


def _replace_primary(input_key=_PRIMARY_INPUT):
    try:
        requested = normalize_stock_symbol(st.session_state.get(input_key, ""))
        requested = "AAPL" if requested == "APPL" else requested
        if not can_analyze_ticker(requested):
            _lock_ticker(requested, "primary")
            return
        st.session_state.pop(_LOCKED, None)
        current = st.session_state.get(_PRIMARY)
        # A text commit followed by a button click must not load twice or
        # replace a successful result with an empty-field error.
        if current and current["symbol"] == requested and not st.session_state.get(_ERROR):
            st.session_state[_COMPARISONS] = [
                item for item in st.session_state.get(_COMPARISONS, [])
                if can_analyze_ticker(item["symbol"])
            ]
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
        st.session_state[POSITION_DATE] = last
        st.session_state[_WINDOW_LAST] = last
        st.session_state[_ERROR] = None
        st.session_state[input_key] = history["symbol"]
    except ValueError as exc:
        st.session_state[_ERROR] = _replacement_error(input_key, str(exc))
    except Exception:
        st.session_state[_ERROR] = _replacement_error(input_key, "Price history is unavailable.")


def _commit_primary_input(input_key):
    """Apply Enter/blur directly, without a form's separate submit state."""
    if str(st.session_state.get(input_key, "")).strip():
        _replace_primary(input_key)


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
            raise ValueError(f"{history['symbol']} is already on this workspace.")
        st.session_state[_COMPARISONS] = [
            *st.session_state.get(_COMPARISONS, []), history
        ]
        st.session_state[_ERROR] = None
        st.session_state.pop(_LOCKED, None)
        st.session_state[_COMPARE_INPUT] = ""
    except ValueError as exc:
        st.session_state[_ERROR] = str(exc)
    except Exception:
        st.session_state[_ERROR] = "Could not load that comparison. Existing charts are unchanged."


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
    """Load the real SOXL example, including after an intentional removal."""
    try:
        history = _load_history("SOXL")
        st.session_state[_PRIMARY] = history
        last = date.fromisoformat(history["dates"][-1])
        st.session_state[_DATE_INPUT] = _default_projection_date(last)
        st.session_state[POSITION_DATE] = last
        st.session_state[_WINDOW_LAST] = last
        st.session_state[_AUTO_INIT] = True
        st.session_state[_REMOVED] = False
        st.session_state[_ERROR] = None
    except Exception:
        st.session_state[_ERROR] = "SOXL history is temporarily unavailable. Select Show SOXL example to retry."


def _price(value):
    from crypto_assets import format_asset_price
    return format_asset_price(value)


def _probability(value):
    if value is None:
        return "Not available"
    if 0 < value < .001:
        return "<0.1%"
    if .999 < value < 1:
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


def _make_figure(primary, comparisons, model, readouts):
    fig = go.Figure()
    if primary:
        # Pin the bottom of the log plot so the shaded buy zone has a stable floor.
        buy_zone = model.get("lower_buy_zone", []) if model else []
        positive_values = [
            float(value) for value in primary["prices"] if value and float(value) > 0
        ]
        if model:
            positive_values += [
                float(value)
                for line in model.get("lines", {}).values()
                for value in line if value and float(value) > 0
            ]
        positive_values += [
            float(value) for value in buy_zone if value and float(value) > 0
        ]
        for comparison in comparisons:
            _, scaled, _ = _comparison_points(primary, comparison)
            positive_values += [float(value) for value in scaled if value and value > 0]
        floor = min(positive_values) * .72 if positive_values else None
        if buy_zone and floor:
            fig.add_trace(go.Scatter(
                x=model["line_dates"], y=[floor] * len(model["line_dates"]),
                mode="lines", line={"width": 0}, hoverinfo="skip",
                showlegend=False, name="Buy-zone plot floor",
            ))
            fig.add_trace(go.Scatter(
                x=model["line_dates"], y=buy_zone, mode="lines",
                line={"width": 0}, fill="tonexty",
                fillcolor="rgba(94, 137, 111, .14)",
                hoverinfo="skip", showlegend=False, name="Below buy zone",
            ))
        fig.add_trace(go.Scatter(
            x=primary["dates"], y=primary["prices"], mode="lines",
            name=f"{primary['symbol']} · actual", line={"color": "#283d3a", "width": 2.5},
            hovertemplate="%{x|%b %d, %Y}<br>Actual: $%{y:,.2f}<extra></extra>",
        ))
        custom = []
        for index, day in enumerate(model["line_dates"]):
            bits = [day]
            for kind in ("upper", "median", "lower"):
                target = model["lines"][kind][index]
                probability = (hit_probability(model, target, day)
                               if day >= model["last_date"] else None)
                bits += [
                    _price(target),
                    (_probability(probability) if day >= model["last_date"]
                     else "Historical date — not a forecast"),
                ]
            custom.append(bits)
        for kind in ("upper", "median", "lower"):
            if not model["line_dates"]:
                continue
            fig.add_trace(go.Scatter(
                x=model["line_dates"], y=model["lines"][kind], mode="lines",
                name={"upper": "Upper trend", "median": "Mean trend", "lower": "Lower trend"}[kind],
                line={"color": _COLORS[kind], "width": 2, "dash": "solid"},
                customdata=custom,
                # Plotly still emits hover events; the accessible tricolor panel
                # presents all three bands once, instead of three repeated tooltips.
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
        low, high = math.log10(floor), math.log10(max(positive_values)*1.15)
        ticks = [10**(low+(high-low)*i/5) for i in range(6)]
        from crypto_assets import format_asset_price
        labels = [
            format_asset_price(value) if value < 0.01 else
            f"${value:,.2f}" if value < 1 else
            f"${value:,.1f}".rstrip("0").rstrip(".") if value < 10 else
            f"${value:,.0f}" for value in ticks
        ]
        fig.update_yaxes(tickmode="array", tickvals=ticks, ticktext=labels,
                         minor={"ticks": "", "showgrid": False},
                         minorloglabels="none")
    return fig


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_future_figure(primary, comparisons, end_date):
    """Prepare the same fitted bands/odds once for browser-local range changes."""
    model = _cached_channel(primary, end_date)
    return _make_figure(primary, comparisons, model, []).to_plotly_json()


def _future_control_payload(primary, comparisons, full_primary=None):
    if not primary:
        return None, None
    anchor, maximum = _projection_control_limits(primary, full_primary)
    last = date.fromisoformat(primary["dates"][-1])
    full_last = date.fromisoformat(full_primary["dates"][-1]) if full_primary else last
    controls = {
        "anchor_date": anchor.isoformat(),
        "maximum_date": maximum.isoformat(),
        "default_date": _default_projection_date(last, full_last).isoformat(),
        "acknowledged_action_id": st.session_state.get(_CONTROL_ACK),
        "error": st.session_state.get(_CONTROL_ERROR),
    }
    try:
        future_figure = _cached_future_figure(primary, comparisons, maximum.isoformat())
        # Normalize Plotly's optional numpy arrays to ordinary component JSON.
        import json
        from plotly.utils import PlotlyJSONEncoder
        future_figure = json.loads(json.dumps(future_figure, cls=PlotlyJSONEncoder))
    except ValueError:
        future_figure = None
        controls["error"] = "This stock's 20-year projection exceeds the numerical price range. Use the date picker for a shorter horizon."
    return future_figure, controls


def _render_readouts(rows, selected_date):
    colors = _COLORS
    columns = st.columns(3)
    for column, row in zip(columns, rows):
        with column:
            st.markdown(
                f"<div style='border-top:3px solid {colors[row['kind']]};padding:10px 4px 2px'>"
                f"<div style='font-size:12px;letter-spacing:.08em;text-transform:uppercase;"
                f"color:{colors[row['kind']]}'>{row['label']}</div></div>",
                unsafe_allow_html=True,
            )
            st.metric("Target stock price", _price(row["target_price"]))
            st.metric("Probability of hitting by date", _probability(row["hit_probability"]))
            st.caption(f"By {selected_date:%b %d, %Y}")
    st.caption(
        "Historical-model estimates are not empirically calibrated. Probability means a "
        "future touch of the date-specific price target, not a touch of a moving trendline."
    )


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_reversion_evidence(primary):
    return analyze_evidence(primary)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_risk_metrics(primary, adf_pvalue, verdict):
    return compute_history_risk_metrics(primary, adf_pvalue=adf_pvalue, verdict=verdict)


def _winner_reading(primary):
    """Share the weighted analysis and fixed-reference scores across readouts."""
    try:
        analysis = analyze_winner(primary)
    except Exception:
        return None, None, []
    # Normalize BEFORE adding new evidence: hand-score arithmetic, legacy
    # eligibility, fixed references and their numerical results stay unchanged.
    if not analysis["winner"]:
        scores, unavailable = normalize_scores(analysis), []
    else:
        references, unavailable = _cached_reference_analyses()
        scores = normalize_scores(analysis, references.values())
    try:
        evidence = _cached_reversion_evidence(primary)
    except (ValueError, np.linalg.LinAlgError):
        evidence = {
            "verdict": "INSUFFICIENT DATA", "pull_strength": "WEAK",
            "error": "Mean reversion evidence could not be calculated from this history.",
            "counts_note": f"{len(primary.get('prices', [])):,} adjusted daily closes supplied.",
            "position_note": "line is descriptive only — no demonstrated pull",
        }
    return {**analysis, "mean_reversion_evidence": evidence}, scores, unavailable


def _render_winner_analysis(primary, reading):
    """Expose components and both event cohorts without changing page two."""
    if not primary:
        return
    analysis, scores, unavailable = reading
    if analysis is None:
        st.write("Mean-reversion analysis needs adjusted history that is not currently available.")
        return
    if unavailable:
        st.write("Normalized scores unavailable: reference history missing for " +
                 ", ".join(unavailable) + ". Pull and slope remain available.")
    render_score_details(analysis, scores, _SCORE_STYLE, primary)


def _select_lookup_ticker(symbol):
    """Use the normal replacement path, including its existing access checks."""
    st.session_state[_TOP_PRIMARY_INPUT] = symbol
    st.session_state.pop(_LOOKUP_RESULTS, None)
    st.session_state.pop(_LOOKUP_SEARCHED, None)
    _replace_primary(_TOP_PRIMARY_INPUT)


def render_mean_reversion_workspace():
    """Render the independent Mean Reversion stock-analysis workspace."""
    retry = st.query_params.get("requested_ticker")
    checkout_error = st.query_params.get("checkout_error") == "1"
    if retry:
        del st.query_params["requested_ticker"]
        st.query_params.pop("checkout_error", None)
        st.session_state[_PRIMARY_INPUT] = retry
        st.session_state[_TOP_PRIMARY_INPUT] = retry
        _replace_primary()
    locked = st.session_state.get(_LOCKED)
    if locked and can_analyze_ticker(locked):
        if st.session_state.get(_LOCKED_MODE) == "comparison":
            if any(item["symbol"] == locked for item in st.session_state.get(_COMPARISONS, [])):
                st.session_state.pop(_LOCKED, None)
            else:
                st.session_state[_COMPARE_INPUT] = locked
                _add_comparison()
        else:
            st.session_state[_PRIMARY_INPUT] = locked
            _replace_primary()
    st.markdown(
        """
        <style>
        .stApp:has(.mr-workspace-marker) [data-testid="stMainBlockContainer"] {
            padding-top: 2.5rem;
        }
        </style>
        <div class="mr-workspace-marker" aria-hidden="true"></div>
        """,
        unsafe_allow_html=True,
    )
    render_ticker_lookup(_select_lookup_ticker)
    with st.container(border=True, key="mr_replace_primary_top_form"):
        a, b = st.columns([5, 1])
        a.text_input("Enter stock ticker", key=_TOP_PRIMARY_INPUT,
                     placeholder="SOXL, AAPL, or another ticker",
                     on_change=_commit_primary_input, args=(_TOP_PRIMARY_INPUT,))
        b.write("")
        st.button("Replace primary", type="primary", key="mr_replace_primary_top",
                              use_container_width=True, on_click=_replace_primary,
                              args=(_TOP_PRIMARY_INPUT,))
    for key, initial in ((_COMPARISONS, []), (_ERROR, None), (_AUTO_INIT, False)):
        if key not in st.session_state:
            st.session_state[key] = initial
    primary = st.session_state.get(_PRIMARY)
    # Recheck retained results after sign-out/account changes before any fit,
    # company lookup, score calculation, figure serialization or component call.
    if not st.session_state.get(_LOCKED):
        for history in ([primary] if primary else []) + st.session_state[_COMPARISONS]:
            if not can_analyze_ticker(history["symbol"]):
                _lock_ticker(history["symbol"], "primary" if history is primary else "comparison")
                break
    if st.session_state.get(_LOCKED):
        render_ticker_unlock(
            st.session_state[_LOCKED],
            "Checkout is unavailable. Please try again." if checkout_error else None,
        )
        return
    # A failed first request must not permanently mark an empty chart initialized.
    # Also recover already-open sessions left empty by the old initialization.
    if not st.session_state.get(_PRIMARY) and not st.session_state.get(_REMOVED):
        with st.spinner("Loading the SOXL example…"):
            _restore_default()

    full_primary = st.session_state.get(_PRIMARY)
    primary = full_primary
    if st.session_state.get(_ERROR):
        st.markdown(
            "<div class='mr-input-feedback' role='status' "
            "style='font-size:24px;font-weight:800;color:#111'>"
            f"{escape(st.session_state[_ERROR])}</div>",
            unsafe_allow_html=True,
        )
    if primary:
        primary = render_history_window(primary, _analysis_window_changed)
    reading = _winner_reading(primary) if primary else (None, None, [])
    if not primary:
        if st.session_state.get(_ERROR):
            st.error(st.session_state[_ERROR])
        if st.session_state.get(_REMOVED):
            st.info("No stock selected. Enter a ticker above or restore the SOXL example.")
        else:
            st.info("Stock analysis is unavailable until a ticker can be loaded. Enter a ticker above to retry.")
    model, rows, selected = None, [], None
    if primary:
        last = date.fromisoformat(primary["dates"][-1])
        full_last = date.fromisoformat(full_primary["dates"][-1]) if full_primary else last
        maximum = date.max
        suggested = _default_projection_date(last, full_last)
        if st.session_state.get(_WINDOW_LAST) != last:
            st.session_state[_WINDOW_LAST] = last
            st.session_state[_DATE_INPUT] = suggested
            st.session_state[POSITION_DATE] = last
        value = st.session_state.get(_DATE_INPUT, suggested)
        if not isinstance(value, date):
            value = suggested
        # Upgrade the previous one-year default once; retain custom dates and
        # allow users to choose short horizons normally after this migration.
        if st.session_state.get(_DEFAULT_HORIZON) != 3:
            if value == last + timedelta(days=365):
                value = suggested
            st.session_state[_DEFAULT_HORIZON] = 3
        if value < last:
            value = last
        if value > maximum:
            value = maximum
        st.session_state[_DATE_INPUT] = value
        with st.spinner("Fitting the price channel…"):
            try:
                model = _cached_channel(primary, value.isoformat())
            except ValueError:
                st.write("That projection exceeds the numerical price range. Showing the fitted history; choose an earlier end date.")
                value = last
                st.session_state[_DATE_INPUT] = value
                model = _cached_channel(primary, value.isoformat())
        selected = value
        rows = channel_readout(model, selected) if model.get("has_mean") else []

    if primary:
        render_stock_readout(
            primary, _cached_company_name(primary["symbol"]), reading[0], reading[1],
            channel=model,
        )
        _ev = (reading[0] or {}).get("mean_reversion_evidence") or {}
        st.markdown(
            render_risk_metrics_table_html(
                _cached_risk_metrics(primary, _ev.get("adf_pvalue"), _ev.get("verdict"))
            ),
            unsafe_allow_html=True,
        )
        projection_date, projection_shortcut, projection_restore = st.columns(
            [4, 1.2, 1.4], vertical_alignment="bottom",
        )
        projection_date.date_input(
            "Projection and readout date",
            min_value=date.fromisoformat(primary["dates"][-1]),
            max_value=date.max,
            key=_DATE_INPUT,
            help="Extend all three fixed, straight trend lines to your chosen date, including 100 years ahead.",
        )
        projection_shortcut.button(
            "Extend 20 years",
            key="mr_extend_twenty_years",
            on_click=_extend_projection_twenty_years,
            help="Extend the upper, mean and lower lines to 20 years ahead.",
            use_container_width=True,
        )
        projection_restore.button(
            "Restore 3-year view",
            key="mr_restore_projection_view",
            on_click=_restore_projection_view,
            help="Return to the original three-year horizon and fit the chart, keeping your stock and comparisons.",
            use_container_width=True,
        )

    comparisons = st.session_state.get(_COMPARISONS, [])
    figure = _make_figure(primary, comparisons, model, rows)
    # A changed revision resets Plotly's stored zoom as well as the date input.
    figure.update_layout(
        uirevision=(
            f"{primary['symbol'] if primary else ''}:"
            f"{primary['dates'][0] if primary else ''}:"
            f"{primary['dates'][-1] if primary else ''}:"
            f"{selected}:{st.session_state.get(_VIEW_REVISION, 0)}"
        ),
    )
    future_figure, future_controls = _future_control_payload(
        primary, comparisons, full_primary=full_primary,
    )
    render_channel_chart(
        figure,
        primary, model, rows, selected,
        future_figure=future_figure, future_controls=future_controls,
        on_action=_apply_chart_control,
    )

    controls = st.columns([1, 1, 1, 2])
    controls[0].button("Remove chart", on_click=_remove_chart, disabled=not primary,
                       key="mr_remove_primary")
    controls[1].button("Remove last added", on_click=_remove_last_comparison,
                       disabled=not comparisons, key="mr_remove_last_comparison")
    controls[2].button("Remove all comparisons", on_click=_remove_all_comparisons,
                       disabled=not comparisons, key="mr_remove_all_comparisons")
    controls[3].caption(
        f"{primary['symbol']} · adjusted daily close · through {primary.get('through', '—')}"
        if primary else "No primary chart selected."
    )
    if not primary:
        st.button("Show SOXL example", on_click=_restore_default,
                  key="mr_restore_default", type="primary")

    _render_winner_analysis(primary, reading)

    with st.container(border=True, key="mr_replace_primary_form"):
        a, b = st.columns([5, 1])
        a.text_input("Primary ticker · replaces current primary", key=_PRIMARY_INPUT,
                     placeholder="SOXL, AAPL, or another ticker",
                     on_change=_commit_primary_input, args=(_PRIMARY_INPUT,))
        b.write("")
        st.button("Replace primary", type="primary", key="mr_replace_primary_bottom",
                              use_container_width=True, on_click=_replace_primary)
    with st.container(border=True):
        st.subheader("Compare stocks")
        with st.form("mr_add_comparison_form"):
            a, b = st.columns([5, 1])
            a.text_input("Add comparison stock", key=_COMPARE_INPUT,
                         placeholder="Add a second, third, or fourth stock")
            b.write("")
            st.form_submit_button("Add comparison", use_container_width=True,
                                  on_click=_add_comparison)

    for history in comparisons:
        left, right = st.columns([1, 5])
        left.button(f"Remove {history['symbol']}", key=f"mr_remove_{history['symbol']}",
                    on_click=_remove_comparison, args=(history["symbol"],))
        right.caption(
            f"{history['symbol']} · normalized to primary price at first common date · "
            f"true adjusted prices remain available on hover"
        )
    if st.session_state.get(_ERROR) and primary:
        st.error(st.session_state[_ERROR])

    if rows:
        _render_readouts(rows, selected)

    render_illustrated_rankings()

    if model:
        with st.expander("Mean-reversion method"):
            st.write(
                "The chart uses three fixed, straight log-price trend lines fitted "
                "to full adjusted-close history with a seven-year recency half-life. "
                "The chart, annualized slope, position and Pull calculation all "
                "use the same weighted straight mean."
            )
            st.write(
                "Daily weight = 0.5 raised to (age in years / 7). The log-price fit "
                "receives square roots of these weights. Annual slope = exp(slope) − 1. "
                "Swing and volatility use weighted standard deviations."
            )
            st.write(
                "Smooth log gaps over 20 trading sessions; split excursions when "
                "the smoothed gap crosses zero. Each excursion sums absolute gap "
                "times the daily recency weight, divided by 252. Include unfinished "
                "excursions. L is the largest weighted excursion area."
            )
            st.write(
                "Statistical Pull uses AR(1) half-life and the constant-only, AIC-lag ADF test "
                "on unsmoothed daily log-price residuals. STRONG requires ADF p < 0.05 "
                "and half-life ≤126 trading days; MODERATE requires p < 0.10 and "
                "half-life ≤252; all other cases are WEAK."
            )
            st.write(
                "Steel Hands = growth × legacy excursion factor × (1 + W). Paper Hands = "
                "growth × legacy excursion factor / (1 + 3W)^4. "
                "The legacy factor remains 1 / (1 + L / 8); the existing hand-score "
                "eligibility and normalization are unchanged and separate from the new verdict. "
                "Each score is divided by its highest reference score across "
                "SOXL, TQQQ, SOXX, QQQ and SPY, scaled to 100 and capped at 100."
            )
            st.write(
                "Validation freezes the existing fit at each completed month-end after three years. "
                "BUY requires a positive slope and a residual in the bottom 20% of prefix residuals, "
                "and blocks another signal for 126 trading sessions. Forward returns use only "
                "fully observed horizons; mean-touch success uses the frozen line within "
                "252 sessions; these longer windows may overlap. Verdict checks stop at the first match: "
                "nonpositive slope → LOSER; WEAK Pull → TRENDING, NOT MEAN-REVERTING; "
                "fewer than six selected signals → PROMISING — LIMITED TRACK RECORD; "
                "126-day hit rate ≥60% → WINNER; otherwise MEAN-REVERTING, NO PROVEN EDGE."
            )
        with st.expander("Channel and probability method"):
            st.write(
                "Chart slope is the seven-year recency-weighted log-price slope. "
                "The mean intercept is the weighted fitted intercept; upper and lower "
                "parallel lines touch the full-history maximum and minimum residual. All three remain straight "
                "and extend to the selected future date; they are not rolling bands. "
                "Touch probabilities use recency-weighted daily log-return drift and volatility "
                "with a directional first-passage model, including downward targets. "
                "They concern the fixed price shown for the selected date, not ending "
                "above that price or touching a moving channel."
            )
