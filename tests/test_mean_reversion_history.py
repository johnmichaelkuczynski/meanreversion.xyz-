import copy
from datetime import date

import pytest

from mean_reversion_history import history_from_start


@pytest.fixture
def history():
    return {
        "symbol": "SOXX", "source": "fixture", "through": "2015-01-06",
        "dates": ["2014-12-30", "2014-12-31", "2015-01-02", "2015-01-05", "2015-01-06"],
        "prices": [88., 89., 90., 92., 91.],
    }


def test_january_first_uses_actual_next_trading_day_and_keeps_metadata(history):
    original = copy.deepcopy(history)
    selected = history_from_start(history, date(2015, 1, 1))
    assert selected["dates"] == ["2015-01-02", "2015-01-05", "2015-01-06"]
    assert selected["prices"] == [90., 92., 91.]
    assert selected["symbol"] == "SOXX"
    assert selected["source"] == history["source"]
    assert selected["through"] == history["through"]
    assert history == original


def test_weekend_uses_monday_without_fabricating_prices(history):
    selected = history_from_start(history, "2015-01-03")
    assert selected["dates"] == ["2015-01-05", "2015-01-06"]
    assert selected["prices"] == [92., 91.]


@pytest.mark.parametrize("start", ["2014-12-30", "2010-01-01"])
def test_full_history_is_unchanged(history, start):
    assert history_from_start(history, start) is history


@pytest.mark.parametrize("start", ["2015-01-06", "2016-01-01"])
def test_unusable_windows_are_rejected_instead_of_using_old_prices(history, start):
    with pytest.raises(ValueError, match="at least two"):
        history_from_start(history, start)


def test_empty_date_input_recovers_without_breaking_the_page():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_string("""
import streamlit as st
from mean_reversion_history import START_DATE, render_history_start
history = {"symbol": "TEST", "dates": ["2015-01-02", "2015-01-05", "2015-01-06"],
           "prices": [90., 92., 91.]}
selected = render_history_start(history, lambda: None)
st.write("First close: " + selected["dates"][0])
""").run()
    app.date_input("mr_workspace_analysis_start_date").set_value(None).run()
    assert not app.exception
    assert app.date_input("mr_workspace_analysis_start_date").value == date(2015, 1, 2)
