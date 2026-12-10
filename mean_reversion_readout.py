"""One-fact-per-line readout for the recency-weighted straight-mean model."""
from bisect import bisect_right
from datetime import date, datetime
from html import escape
from math import isfinite
from zoneinfo import ZoneInfo

import numpy as np
import streamlit as st

from mean_reversion_winner import CONFIG
from mean_reversion_channels import YEAR_DAYS
from mean_reversion_distance_outcomes import compute_distance_outcomes, render_distance_outcomes_html

POSITION_DATE = "mr_workspace_position_date"


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_distance_outcomes(history, current_pct_rounded):
    return compute_distance_outcomes(history, current_pct_rounded)


@st.cache_data(ttl=20, show_spinner=False)
def _current_quote(symbol):
    from tiingo_market_data import TiingoError, fetch_quote
    try:
        return fetch_quote(symbol)
    except TiingoError:
        return None


def headline_price(history, quote):
    """Keep an unavailable live quote distinct from an available daily close."""
    if quote:
        price = quote.get("price")
        if isinstance(price, (int, float)) and isfinite(price) and price > 0:
            return (
                f"Current price: ${price:,.2f}",
                " · ".join(str(p) for p in (
                    quote.get("source"), quote.get("observed_label") or quote.get("observed_at")
                ) if p),
            )
    prices, dates = history.get("prices", []), history.get("dates", [])
    if len(prices) and len(dates):
        price = float(prices[-1])
        if isfinite(price) and price > 0:
            return f"Latest close: ${price:,.2f}", f"As of {dates[-1]} · Not a live quote"
    return "Current price: unavailable", ""


def headline_day_change(history, quote):
    """Quote-to-previous-close, or daily close-to-close; never mix price bases."""
    def positive(value):
        try:
            number = float(value) if not isinstance(value, bool) else 0
            return number if isfinite(number) and number > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    current = positive((quote or {}).get("price"))
    if current is not None:
        # Use the quote provider's previous close, not adjusted historical bars.
        previous = positive(quote.get("prev_close"))
        try:
            observed = datetime.fromisoformat(quote["observed_at"].replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("Observation requires a timezone")
            day = observed.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        except (KeyError, TypeError, ValueError, AttributeError):
            return "Day change: unavailable", "Quote date unavailable"
        if previous is None:
            return "Day change: unavailable", f"{day} · Previous close unavailable"
        context = f"{day} · vs previous trading day's close"
    else:
        prices, dates = history.get("prices", []), history.get("dates", [])
        if len(prices) < 2 or len(dates) < 2:
            return "Day change: unavailable", "Two trading-day closes required"
        current, previous = positive(prices[-1]), positive(prices[-2])
        if current is None or previous is None:
            return "Day change: unavailable", "Valid trading-day closes unavailable"
        context = f"{dates[-1]} · close-to-close"

    change = current - previous
    percent = 100 * change / previous
    sign = "+" if change >= 0 else "−"
    return f"Day change: {percent:+.2f}% ({sign}${abs(change):,.2f})", context


def dated_position(history, analysis, selected):
    index = bisect_right(analysis["trend_dates"], selected.isoformat()) - 1
    if index < 0:
        raise ValueError("Five years of history are required for a scored mean.")
    day = analysis["trend_dates"][index]
    price = history["prices"][bisect_right(history["dates"], day)-1]
    gap = float(price/analysis["trend_prices"][index]-1)
    percentile = float(100*np.mean(np.asarray(analysis["historical_gaps"]) <= gap+1e-12))
    return day, gap*100, percentile


def chart_position(history, channel, selected):
    """Above/below the same fixed straight mean that is actually plotted."""
    index = max(0, bisect_right(history["dates"], selected.isoformat())-1)
    day = history["dates"][index]
    origin = date.fromisoformat(channel["origin"])
    years = (date.fromisoformat(day)-origin).days/YEAR_DAYS
    log_gap = (np.log(history["prices"][index])-channel["intercepts"]["median"]
               -channel["slope"]*years)
    elapsed = np.array([(date.fromisoformat(d)-origin).days/YEAR_DAYS
                        for d in history["dates"]])
    residuals = (np.log(history["prices"])-channel["intercepts"]["median"]
                 -channel["slope"]*elapsed)
    return day, float(np.expm1(log_gap)*100), float(100*np.mean(residuals <= log_gap+1e-12))


def _score(value):
    return f"{value:.1f} / 100" if value is not None else "Unavailable"


def _percent(value):
    return f"{value:.1%}" if value is not None else "Insufficient year-end history"


def _evidence_value(value, suffix=""):
    if value is None:
        return "Unavailable"
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return "Unavailable"
    if not isfinite(number):
        return "Infinite" if number > 0 else "Unavailable"
    return f"{number:g}{suffix}"


def _evidence_pull(evidence, evidence_present=True):
    if not evidence_present:
        return "Unavailable — statistical evidence not supplied; legacy hand scores unchanged"
    if not isinstance(evidence, dict):
        return "Unavailable — evidence calculation failed"
    strength = evidence.get("pull_strength")
    if strength not in ("STRONG", "MODERATE", "WEAK"):
        return "Unavailable — evidence calculation failed"
    half_life = evidence.get("half_life_days")
    if half_life is None:
        half_life_text = "Unavailable"
    else:
        try:
            half_life_number = float(half_life)
            half_life_text = (
                "infinite (no reversion)" if half_life_number > 0 and not isfinite(half_life_number)
                else f"{half_life_number:.1f} days" if isfinite(half_life_number)
                else "Unavailable"
            )
        except (TypeError, ValueError, OverflowError):
            half_life_text = "Unavailable"
    raw_pvalue = evidence.get("adf_pvalue")
    raw_crossings = evidence.get("crossings_per_year")
    pvalue = f"{raw_pvalue:.3f}" if raw_pvalue is not None else "Unavailable"
    crossings = f"{raw_crossings:.1f}" if raw_crossings is not None else "Unavailable"
    return (
        f"{strength} — half-life {half_life_text}, ADF p={pvalue}, "
        f"crossings {crossings}/yr"
    )


def _render_mean_reversion_evidence(evidence):
    """Render parent-computed statistical evidence without deriving new statistics."""
    with st.expander("Mean reversion evidence"):
        if not isinstance(evidence, dict):
            st.write("Statistical evidence is unavailable.")
            return

        if evidence.get("error"):
            st.warning(str(evidence["error"]))

        verdict = evidence.get("verdict") or "UNAVAILABLE — evidence calculation failed"
        st.write(f"Evidence verdict: {verdict}")
        counts_note = evidence.get("counts_note")
        if counts_note:
            st.caption(str(counts_note))
        if "INSUFFICIENT" in str(verdict).upper():
            walk_forward = evidence.get("walk_forward") or {}
            st.caption(
                "Counts: "
                f"{walk_forward.get('complete_signals', 'Unavailable')} complete signals; "
                f"{walk_forward.get('evaluated_126', 'Unavailable')} evaluated at 126 days; "
                f"{walk_forward.get('monthly_readings', 'Unavailable')} monthly readings."
            )

        st.write(f"AR(1) phi: {_evidence_value(evidence.get('phi'))}")
        st.write(f"Half-life: {_evidence_pull_half_life(evidence)}")
        st.write(
            f"ADF statistic: {_evidence_value(evidence.get('adf_statistic'))}; "
            f"ADF p-value: {_evidence_value(evidence.get('adf_pvalue'))}; "
            f"ADF lags: {_evidence_value(evidence.get('adf_lags'))}"
        )
        st.write(
            f"Crossings: {evidence.get('crossings', 'Unavailable')} total; "
            f"{_evidence_value(evidence.get('crossings_per_year'))}/yr over "
            f"{_evidence_value(evidence.get('years'))} years "
            f"({evidence.get('observations', 'Unavailable')} observations)."
        )
        st.write(f"Pull rating: {_evidence_pull(evidence)}")

        walk_forward = evidence.get("walk_forward") or {}
        st.caption(
            f"Walk-forward counts: {walk_forward.get('complete_signals', 'Unavailable')} "
            f"complete signals; {walk_forward.get('evaluated_126', 'Unavailable')} "
            f"evaluated at 126 days; {walk_forward.get('monthly_readings', 'Unavailable')} "
            "monthly readings."
        )
        rows = walk_forward.get("rows") or []
        table = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            table.append({
                "Horizon": f"{row.get('horizon', '—')} days",
                "Signals": row.get("signals", "—"),
                "Hit rate": _evidence_percent(row.get("hit_rate")),
                "Median return": _evidence_percent(row.get("median_return")),
                "Reversion success": _evidence_percent(row.get("reversion_success")),
            })
        if table:
            st.dataframe(table, hide_index=True, use_container_width=True)
        else:
            st.write("Walk-forward horizon results unavailable.")
        st.write(
            "Overall walk-forward reversion success: "
            f"{_evidence_percent(walk_forward.get('reversion_success'))}."
        )
        st.caption(
            "Reversion success is the same 252-trading-day measure in every row, "
            f"based on {walk_forward.get('complete_signals', 0)} fully observed signals. "
            "Incomplete 252-day paths are excluded even if an early touch was observed."
        )
        if not rows and walk_forward.get("signals"):
            st.caption(
                f"{len(walk_forward['signals'])} frozen signal readings are available; "
                "per-horizon results were not supplied."
            )
        st.caption(
            "Expanding prefixes after three calendar years; existing seven-year weighting unchanged. "
            "BUY requires positive slope and a residual in the bottom 20% of that prefix. "
            "Signals are spaced at least 126 trading days apart; 252-day outcome windows may overlap. "
            "each mean is frozen and extended forward. Incomplete horizons are excluded per row. "
            "Statistical evidence is not a profit guarantee."
        )
        st.caption(
            "ADF uses a constant, no trend, and AIC-selected lags on the fitted residuals. "
            "Its standard p-value is not a calibrated probability of a profitable trade. "
            "Verdict order: nonpositive slope is LOSER; WEAK Pull is TRENDING, NOT MEAN-REVERTING; "
            "fewer than six selected BUY signals is PROMISING — LIMITED TRACK RECORD; "
            "otherwise a 126-day hit rate of at least 60% is WINNER, and other cases are "
            "MEAN-REVERTING, NO PROVEN EDGE. Counts at each horizon include only observed outcomes."
        )


def _evidence_percent(value):
    if value is None:
        return "Unavailable"
    try:
        return f"{float(value):.1%}" if isfinite(float(value)) else "Unavailable"
    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _evidence_pull_half_life(evidence):
    value = evidence.get("half_life_days")
    if value is None:
        return "Unavailable"
    try:
        number = float(value)
        if number > 0 and not isfinite(number):
            return "Infinite (no reversion)"
        return f"{number:.1f} trading days" if isfinite(number) and number > 0 else "Unavailable"
    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _headline_evidence_verdict(evidence):
    if not isinstance(evidence, dict):
        return "UNAVAILABLE — evidence calculation failed"
    verdict = evidence.get("verdict") or "UNAVAILABLE — evidence calculation failed"
    if verdict == "PROMISING — LIMITED TRACK RECORD":
        validation = evidence.get("walk_forward") or {}
        count = validation.get("selected_signals", 0)
        row = next((row for row in validation.get("rows", []) if row.get("horizon") == 126), {})
        hit = _evidence_percent(row.get("hit_rate"))
        return (
            f"{verdict} — {count} BUY signals; "
            f"126-day hit rate {hit} ({row.get('signals', 0)} evaluated)"
        )
    if verdict != "INSUFFICIENT DATA":
        return verdict
    validation = evidence.get("walk_forward") or {}
    evaluated = validation.get("evaluated_126")
    if evidence.get("history_sufficient") is False:
        counts = (f"{evidence['years']:.2f}/3 years; "
                  f"{evidence['observations']:,} closes")
    elif evaluated is not None:
        counts = f"{evaluated}/{evidence.get('required_signals', 10)} evaluated BUY signals"
    else:
        counts = evidence.get("counts_note")
    return f"{verdict} — {counts}" if counts else verdict


def summary_lines(analysis, scores, position, evidence=None, evidence_present=False):
    if not evidence_present and "mean_reversion_evidence" in analysis:
        evidence_present = True
        evidence = analysis["mean_reversion_evidence"]
    if not analysis["has_mean"]:
        return [("Trend", "Insufficient history — five years required"),
                ("Pull", _evidence_pull(evidence, evidence_present)),
                ("Deep-dip flag", "No — insufficient history")]
    day, gap, percentile = position
    direction = "ABOVE" if gap > 0 else "BELOW" if gap < 0 else "ON"
    return [
        ("Pull", _evidence_pull(evidence, evidence_present)),
        ("Weighted excursion size L", f"{analysis['longest_excursion']:.6f} log-years"),
        ("Weighted swing W", f"{analysis['swing']:.6f}"),
        ("Weighted annualized volatility", _percent(analysis["volatility"])),
        ("Mean trend growth", f"{analysis['slope_pct']:+.2f}% per year"),
        (f"Position on {day}", f"{abs(gap):.1f}% {direction} trend — higher than {percentile:.1f}% of historical gaps"),
        ("Steel hands score", _score(scores["steel"])),
        ("Paper hands score", _score(scores["paper"])),
        ("Deep-dip flag", "YES" if analysis["deep_dip"] else "No"),
    ]


def render_stock_readout(history, company_name, analysis, scores, channel=None):
    """Render the primary decision facts before any supporting controls."""
    symbol = escape(str(history.get("symbol", "Ticker unavailable")))
    company = escape(str(company_name or "Company name unavailable"))
    quote = _current_quote(str(history["symbol"])) if history.get("symbol") else None
    price, price_time = headline_price(history, quote)
    day_change, day_context = headline_day_change(history, quote)
    evidence_present = isinstance(analysis, dict) and "mean_reversion_evidence" in analysis
    evidence = analysis.get("mean_reversion_evidence") if isinstance(analysis, dict) else None
    position = None
    has_chart_mean = channel is not None and channel.get("has_mean")
    has_scoring_mean = analysis is not None and analysis.get("has_mean")
    if has_chart_mean or has_scoring_mean:
        first = date.fromisoformat(history["dates"][0] if has_chart_mean else analysis["trend_dates"][0])
        last = date.fromisoformat(history["dates"][-1] if has_chart_mean else analysis["trend_dates"][-1])
        chosen = st.session_state.get(POSITION_DATE, last)
        if not isinstance(chosen, date):
            chosen = last
        st.session_state[POSITION_DATE] = min(last, max(first, chosen))
        selected = st.session_state[POSITION_DATE]
        position = (chart_position(history, channel, selected) if has_chart_mean
                    else dated_position(history, analysis, selected))

    if analysis is None:
        verdict = "UNAVAILABLE — analysis could not be calculated"
        reversion = _evidence_pull(evidence, evidence_present)
        trend = slope = "Insufficient — analysis unavailable"
        dated = "Unavailable — no dated trend analysis"
    elif not analysis.get("has_mean"):
        verdict = (
            _headline_evidence_verdict(evidence)
            if evidence_present and isinstance(evidence, dict)
            else "UNAVAILABLE — evidence calculation failed"
            if evidence_present else analysis["verdict"]
        )
        reversion = (
            _evidence_pull(evidence, evidence_present) if evidence_present
            else "Unavailable — five years of history required"
        )
        trend = slope = "Insufficient five-year trend history"
        dated = "Insufficient five-year trend history"
    else:
        verdict = (
            _headline_evidence_verdict(evidence)
            if evidence_present and isinstance(evidence, dict)
            else "UNAVAILABLE — evidence calculation failed"
            if evidence_present else analysis["verdict"]
        )
        reversion = (
            _evidence_pull(evidence, evidence_present) if evidence_present
            else "Unavailable — statistical evidence not supplied; legacy hand scores unchanged"
        )
        trend = "UP" if analysis["slope_pct"] > 0 else "NOT UP"
        slope = f"{analysis['slope_pct']:+.2f}% per year"
        day, gap, _percentile = position
        direction = "ABOVE" if gap > 0 else "BELOW" if gap < 0 else "ON"
        dated = (
            f"{day}: {abs(gap):.1f}% {direction} the mean"
        )

    if has_chart_mean:
        trend = "UP" if channel["slope_pct"] > 0 else "NOT UP"
        slope = f"{channel['slope_pct']:+.2f}% per year"
        day, gap, _percentile = position
        direction = "ABOVE" if gap > 0 else "BELOW" if gap < 0 else "ON"
        dated = f"{day}: {abs(gap):.1f}% {direction} the mean"

    position_note = evidence.get("position_note") if isinstance(evidence, dict) else None
    if position_note and dated and dated != "Insufficient five-year trend history":
        dated = f"{dated} — {position_note}"

    st.markdown(
        f"""
        <style>
        .mr-priority-readout {{
            color: #111;
            margin: 0.15rem 0 0.5rem;
            line-height: 1.14;
        }}
        .mr-priority-readout .mr-ticker {{
            color: #111;
            font-size: clamp(2.35rem, 7vw, 4.5rem);
            font-weight: 900;
            letter-spacing: -0.055em;
            line-height: 0.98;
            overflow-wrap: anywhere;
        }}
        .mr-priority-readout .mr-fact {{
            color: #111;
            font-size: clamp(1.2rem, 2.7vw, 1.85rem);
            font-weight: 800;
            letter-spacing: -0.025em;
            line-height: 1.2;
            margin-top: 0.28rem;
            overflow-wrap: anywhere;
        }}
        .mr-priority-readout .mr-company {{
            color: #111;
            font-size: clamp(1.1rem, 2.4vw, 1.55rem);
            font-weight: 750;
            line-height: 1.2;
            margin-top: 0.12rem;
            overflow-wrap: anywhere;
        }}
        .mr-priority-readout .mr-current-price {{
            color: #111;
            font-size: clamp(1.6rem, 3.4vw, 2.25rem);
            font-weight: 800;
            line-height: 1.2;
            margin-top: 0.35rem;
            font-variant-numeric: tabular-nums;
        }}
        .mr-priority-readout .mr-price-time {{
            color: #475569;
            font-size: 0.85rem;
            margin: 0.15rem 0 0.3rem;
        }}
        </style>
        <section class="mr-priority-readout" aria-label="Selected stock analysis">
          <div class="mr-ticker">TICKER: {symbol}</div>
          <div class="mr-current-price">{escape(price)}</div>
          <div class="mr-price-time">{escape(price_time)}</div>
          <div class="mr-fact mr-day-change">{escape(day_change)}</div>
          <div class="mr-price-time">{escape(day_context)}</div>
          <div class="mr-company">Company: {company}</div>
          <div class="mr-fact">Verdict: {escape(verdict)}</div>
          <div class="mr-fact">Pull: {escape(reversion)}</div>
          <div class="mr-fact">Steel hands: {escape(_score(scores['steel']) if scores else 'Unavailable')}</div>
          <div class="mr-fact">Paper hands: {escape(_score(scores['paper']) if scores else 'Unavailable')}</div>
          <div class="mr-fact">Mean trend: {escape(trend)}</div>
          <div class="mr-fact">Annualized slope: {escape(slope)}</div>
          <div class="mr-fact">Position: {escape(dated)}</div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    if position is not None and (has_chart_mean or has_scoring_mean):
        distance_outcome = _cached_distance_outcomes(history, round(float(position[1]), 4))
        st.markdown(render_distance_outcomes_html(distance_outcome), unsafe_allow_html=True)
    if evidence_present:
        _render_mean_reversion_evidence(evidence)
    if has_chart_mean or has_scoring_mean:
        st.date_input(
            "Date for above/below-mean position",
            min_value=first,
            max_value=last,
            key=POSITION_DATE,
            help=(
                "Uses the last available close on or before this date and "
                "the fixed recency-weighted straight mean shown on the chart."
            ),
        )


def render_score_details(analysis, scores, style_key, history=None):
    st.subheader("Mean-reversion components")
    evidence_present = "mean_reversion_evidence" in analysis
    evidence = analysis.get("mean_reversion_evidence")
    if not analysis["has_mean"]:
        st.write("Five years of adjusted daily closes are required for a scored mean.")
        return
    first = date.fromisoformat(analysis["trend_dates"][0])
    last = date.fromisoformat(analysis["trend_dates"][-1])
    chosen = st.session_state.get(POSITION_DATE, last)
    chosen = min(last, max(first, chosen))
    with st.expander("Additional model facts"):
        if history is not None:
            position = dated_position(history, analysis, chosen)
            for label, value in summary_lines(
                analysis, scores, position, evidence=evidence,
                evidence_present=evidence_present,
            ):
                st.caption(f"{label}: {value}")
    style = st.radio("Score emphasis", ("Steel hands", "Paper hands"),
                     horizontal=True, key=style_key)
    keys = ("steel", "paper") if style == "Steel hands" else ("paper", "steel")
    cols = st.columns(2)
    for column, key in zip(cols, keys):
        column.metric(f"{key.title()} hands score · 0–100", _score(scores[key]))
    if evidence_present:
        evidence_verdict = (
            evidence.get("verdict") if isinstance(evidence, dict)
            else None
        )
        st.write(f"Evidence verdict: {evidence_verdict or 'UNAVAILABLE — evidence calculation failed'}.")
    else:
        st.write(f"Legacy shared growth qualifier for hand scores: {analysis['verdict']}.")
    st.write(f"Statistical Pull: {_evidence_pull(evidence, evidence_present)}.")
    st.write(f"Mean line rising {analysis['slope_pct']:.2f}% per year."
             if analysis["slope_pct"] >= 0 else
             f"Mean line falling {abs(analysis['slope_pct']):.2f}% per year.")
    st.write(f"Typical swing: {np.expm1(analysis['swing']):.1%} from the mean.")
    longest = analysis["largest_excursion"]
    if longest:
        st.write(f"Largest weighted excursion: {longest['size']:.4f} log-years; "
                 f"{longest['years']:.2f} years, up to {longest['maximum_gap_pct']:.1f}% away.")
    st.write("Clearly below the mean." if analysis["deep_dip"] else "Not currently clearly below the mean.")
    if analysis["range_tradeable"]:
        st.write("Range-tradeable: buy only when clearly below the mean.")
    st.caption("Ranking scores are heuristic scores, not probabilities.")
    with st.expander("Method and weighted excursions"):
        st.write("All available adjusted daily closes. Seven-year recency half-life. "
                 "The straight mean uses weighted least squares; swing and daily-return "
                 "volatility use weighted population standard deviations. "
                 "After 20-session smoothing, excursion areas sum absolute log gaps "
                 "times each day's recency weight, divided by 252. "
                 "The legacy excursion factor is 1 / (1 + L / 8). "
                 f"The unchanged hand-score growth qualifier is {CONFIG['minimum_growth']:.0%} per year.")
        st.write("Steel = growth × legacy excursion factor × (1 + W). "
                 "Paper = growth × legacy excursion factor / (1 + 3W)^4. "
                 "Steel and Paper retain this legacy excursion factor and normalization; "
                 "they are separate from the statistical Pull and evidence verdict, and are not gated by that verdict. "
                 "Each is normalized to its maximum across SOXL, TQQQ, SOXX, QQQ and SPY, capped at 100.")
        st.write("Statistical evidence uses expanding prefixes; the existing seven-year weighting is unchanged. "
                 "The channel lower envelope is the actual historical lower envelope, not a sigma band. "
                 "Walk-forward signals are non-overlapping for 252 trading days, and each signal's mean is frozen "
                 "and extended forward. Incomplete horizons are excluded from their respective table rows. "
                 "Statistical evidence is not a profit guarantee.")
        st.dataframe(analysis["excursions"], hide_index=True, use_container_width=True)
