"""Choose the historical window without changing the stock feed or fit rules."""
from bisect import bisect_left
from datetime import date

import streamlit as st

START_DATE = "mr_workspace_analysis_start_date"
START_SYMBOL = "mr_workspace_analysis_start_symbol"


def history_from_start(history, start):
    """Include the first available trading close on or after the chosen date."""
    chosen = start.isoformat() if isinstance(start, date) else date.fromisoformat(start).isoformat()
    index = bisect_left(history["dates"], chosen)
    if len(history["dates"]) - index < 2:
        raise ValueError("Choose an earlier start date: at least two trading closes are required.")
    if index == 0:
        return history
    return {**history, "dates": history["dates"][index:], "prices": history["prices"][index:]}


def _use_full_history(first, on_change):
    st.session_state[START_DATE] = first
    on_change()


def render_history_start(history, on_change):
    """Retain full source history; pass only the selected window to the analysis."""
    first = date.fromisoformat(history["dates"][0])
    # Keep at least two real observations, including around weekends/holidays.
    latest_start = date.fromisoformat(history["dates"][-2])
    if st.session_state.get(START_SYMBOL) != history["symbol"]:
        st.session_state[START_SYMBOL] = history["symbol"]
        st.session_state[START_DATE] = first
    selected = st.session_state.get(START_DATE, first)
    if not isinstance(selected, date):
        selected = first
    st.session_state[START_DATE] = min(latest_start, max(first, selected))
    picker, reset = st.columns([4, 1.4], vertical_alignment="bottom")
    picker.date_input(
        "Analysis start date",
        key=START_DATE, min_value=first, max_value=latest_start,
        format="YYYY/MM/DD", on_change=on_change,
        help=(
            "Recalculate this stock's trend lines and mean-reversion analysis using "
            "only prices from this date through the latest available close. "
            "On a market holiday or weekend, use the next available trading day."
        ),
    )
    reset.button(
        "Use full history", key="mr_workspace_use_full_history",
        on_click=_use_full_history, args=(first, on_change),
        use_container_width=True,
    )
    selected_history = history_from_start(history, st.session_state[START_DATE])
    st.caption(
        f"Analyzing {history['symbol']} from {selected_history['dates'][0]} "
        f"through {selected_history['dates'][-1]} "
        f"({len(selected_history['dates']):,} daily closes). "
        "The trend lines and analysis use this period."
    )
    return selected_history
