"""Choose the historical interval without changing the stock feed or fit rules."""
from bisect import bisect_left, bisect_right
from datetime import date

import streamlit as st

START_DATE = "mr_workspace_analysis_start_date"
END_DATE = "mr_workspace_analysis_end_date"
START_SYMBOL = "mr_workspace_analysis_start_symbol"


def _iso(value):
    return value.isoformat() if isinstance(value, date) else date.fromisoformat(value).isoformat()


def history_for_interval(history, start, end=None):
    """Slice to trading closes on/after start and on/before end."""
    dates = history["dates"]
    start_index = bisect_left(dates, _iso(start))
    end_index = bisect_right(dates, _iso(end)) if end is not None else len(dates)
    if end_index - start_index < 2:
        raise ValueError("Choose a wider date interval: at least two trading closes are required.")
    if start_index == 0 and end_index == len(dates):
        return history
    sliced_dates = dates[start_index:end_index]
    sliced_prices = history["prices"][start_index:end_index]
    return {
        **history,
        "dates": sliced_dates,
        "prices": sliced_prices,
        "through": sliced_dates[-1],
    }


def history_from_start(history, start):
    """Include the first available trading close on or after the chosen date."""
    return history_for_interval(history, start, None)


def active_history_window(history):
    """Return the currently selected interval for this symbol, or full history."""
    if not history or len(history.get("dates", [])) < 2:
        return history
    if st.session_state.get(START_SYMBOL) != history.get("symbol"):
        return history
    start = st.session_state.get(START_DATE)
    end = st.session_state.get(END_DATE)
    if not isinstance(start, date):
        return history
    if end is not None and not isinstance(end, date):
        end = None
    try:
        return history_for_interval(history, start, end)
    except ValueError:
        return history


def _use_full_history(first, last, on_change):
    st.session_state[START_DATE] = first
    st.session_state[END_DATE] = last
    on_change()


def render_history_window(history, on_change):
    """Retain full source history; pass only the selected [start, end] interval."""
    dates = history["dates"]
    first = date.fromisoformat(dates[0])
    last = date.fromisoformat(dates[-1])
    # Keep at least two real observations, including around weekends/holidays.
    latest_start = date.fromisoformat(dates[-2])
    earliest_end = date.fromisoformat(dates[1])
    if st.session_state.get(START_SYMBOL) != history["symbol"]:
        st.session_state[START_SYMBOL] = history["symbol"]
        st.session_state[START_DATE] = first
        st.session_state[END_DATE] = last

    selected_start = st.session_state.get(START_DATE, first)
    if not isinstance(selected_start, date):
        selected_start = first
    selected_start = min(latest_start, max(first, selected_start))

    selected_end = st.session_state.get(END_DATE, last)
    if not isinstance(selected_end, date):
        selected_end = last
    selected_end = min(last, max(earliest_end, selected_end))

    adjusted = False
    start_index = bisect_left(dates, selected_start.isoformat())
    end_index = bisect_right(dates, selected_end.isoformat())
    if end_index - start_index < 2:
        if start_index + 2 <= len(dates):
            selected_end = date.fromisoformat(dates[start_index + 1])
        else:
            selected_start = date.fromisoformat(dates[end_index - 2])
        adjusted = True

    st.session_state[START_DATE] = selected_start
    st.session_state[END_DATE] = selected_end

    with st.container(border=True, key="mr_analysis_interval_box"):
        start_col, end_col, reset_col = st.columns([2.2, 2.2, 1.4], vertical_alignment="bottom")
        start_col.date_input(
            "Analysis start date",
            key=START_DATE, min_value=first, max_value=latest_start,
            format="YYYY/MM/DD", on_change=on_change,
            help=(
                "Start of the date interval used for the verdict, pull, scores, "
                "trend lines, and chart. On a weekend or holiday, uses the next trading day."
            ),
        )
        end_col.date_input(
            "Analysis end date",
            key=END_DATE, min_value=earliest_end, max_value=last,
            format="YYYY/MM/DD", on_change=on_change,
            help=(
                "End of the date interval used for the verdict, pull, scores, "
                "trend lines, and chart. On a weekend or holiday, uses the previous trading day."
            ),
        )
        reset_col.button(
            "Use full history", key="mr_workspace_use_full_history",
            on_click=_use_full_history, args=(first, last, on_change),
            use_container_width=True,
        )
        selected_history = history_for_interval(
            history, st.session_state[START_DATE], st.session_state[END_DATE],
        )
        if adjusted:
            st.warning(
                "At least two trading closes are required. Adjusted the interval "
                "to the nearest valid trading dates."
            )
        st.caption(
            f"Analyzing {history['symbol']} from {selected_history['dates'][0]} "
            f"through {selected_history['dates'][-1]} "
            f"({len(selected_history['dates']):,} daily closes). "
            "Verdict, pull, scores, trend lines, and chart use only this interval."
        )
    return selected_history


render_history_start = render_history_window
