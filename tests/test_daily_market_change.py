from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from daily_market_change import current_quote_view, period_returns, quote_day_change
from top_market_snapshot import compute_market_snapshot

NOW = datetime(2026, 12, 4, 15, 22, 14, tzinfo=timezone.utc)


def quote(**changes):
    return {
        "price": 37.315, "prev_close": 47.62,
        "observed_at": NOW.isoformat(), "stale": False,
        "session": "Regular session", "extended": False, **changes,
    }


def history():
    # Yesterday gained 13.1%; that is NOT today's move.
    return pd.DataFrame(
        {"Close": [41.0, 46.371]},
        index=pd.to_datetime(["2026-12-02", "2026-12-03"]),
    )


@pytest.mark.parametrize("extended", [False, True])
def test_provider_previous_close_is_used_in_regular_and_extended_sessions(extended):
    view, rows = period_returns(history(), quote(extended=extended), now=NOW)
    assert rows[0][0] == "Today"
    assert rows[0][1] == pytest.approx(-21.64006719865602)
    assert rows[0][2] == pytest.approx(-10.305)
    assert view["price"] == 37.315
    assert "10:22:14 AM ET" in view["context"]


def test_no_quote_cannot_relabel_yesterdays_gain_as_today():
    view, rows = period_returns(history(), None, now=NOW)
    assert rows[0] == ("Today", None, None)
    assert view["price"] is None
    assert "unavailable" in view["context"]
    assert rows[-1][1] == pytest.approx(13.1)  # Historical horizons are preserved.


@pytest.mark.parametrize("previous", [None, 0, -1, float("nan"), float("inf"), True, "invalid"])
def test_invalid_previous_close_never_falls_back_to_adjusted_history(previous):
    view, rows = period_returns(history(), quote(prev_close=previous), now=NOW)
    assert rows[0][1:] == (None, None)
    assert "Previous close unavailable" in view["context"]
    assert pd.isna(compute_market_snapshot(history(), quote(prev_close=previous))["returns"]["Day"])


@pytest.mark.parametrize("changes", [
    {"price": None}, {"price": True}, {"price": float("nan")},
    {"observed_at": None}, {"observed_at": "2026-12-04T15:22:14"},
    {"observed_at": "invalid"}, {"stale": True},
    {"observed_at": (NOW-timedelta(minutes=16)).isoformat()},
    {"observed_at": (NOW+timedelta(minutes=2)).isoformat()},
])
def test_invalid_or_stale_quotes_never_show_a_current_daily_percentage(changes):
    view, rows = period_returns(history(), quote(**changes), now=NOW)
    assert view["price"] is None
    assert rows[0] == ("Today", None, None)


def test_numeric_string_prices_and_zero_change_are_valid():
    assert quote_day_change(quote(price="47.62", prev_close="47.62")) == (0.0, 0.0)


def test_et_date_not_utc_date_determines_today_label():
    view = current_quote_view(
        quote(observed_at="2026-12-05T04:59:00+00:00"),
        now=datetime(2026, 12, 5, 5, 1, tzinfo=timezone.utc),
    )
    assert view["label"] == "Dec 04 change"
    assert view["percent"] < 0


STRIP_APP = """
import pandas as pd
from period_return_strip import render_period_return_strip
render_period_return_strip(pd.DataFrame(
    {'Close': [41., 46.371]},
    index=pd.to_datetime(['2026-12-02', '2026-12-03'])
))
"""


def test_rendered_strip_changes_from_loss_to_unavailable_without_reusing_old_gain():
    from tiingo_market_data import TiingoError
    live = quote(observed_at=datetime.now(timezone.utc).isoformat())
    with patch("live_market_quote.fetch_live_quote",
               side_effect=[live, TiingoError("temporarily unavailable"), live]):
        app = AppTest.from_string(STRIP_APP, default_timeout=10).run()
        daily = next(m.value for m in app.markdown if ">Today</div>" in m.value)
        assert "−21.6%" in daily
        assert "▼ −$10.30" in daily
        app.run()
        daily = next(m.value for m in app.markdown if ">Today</div>" in m.value)
        assert ">N/A</div>" in daily and "Current quote unavailable" in daily
        assert "+13.1%" not in daily and "−21.6%" not in daily
        app.run()
        daily = next(m.value for m in app.markdown if ">Today</div>" in m.value)
        assert "−21.6%" in daily
        assert not app.exception


def test_app_uses_independent_strip_and_tqqq_clones_use_their_own_quote():
    source = Path("app.py").read_text()
    assert "render_period_return_strip(data)" in source
    assert 'quote.get("extended") and quote.get("prev_close")' not in source
    assert '@st.fragment(run_every="20s")' in Path("period_return_strip.py").read_text()
    from tqqq_workspace import engine_module
    private = engine_module("period_return_strip")
    live = quote(observed_at=datetime.now(timezone.utc).isoformat())
    with patch("tqqq_workspace.engine.live_market_quote.fetch_live_quote", return_value=live) as own_quote, \
         patch("live_market_quote.fetch_live_quote", side_effect=AssertionError("Wrong instrument")):
        app = AppTest.from_string("""
import pandas as pd
from tqqq_workspace import engine_module
engine_module("period_return_strip").render_period_return_strip(pd.DataFrame(
    {'Close':[41.,46.371]}, index=pd.to_datetime(['2026-12-02','2026-12-03'])))
""", default_timeout=10).run()
    assert not app.exception
    assert "TQQQ (" in app.markdown[0].value
    own_quote.assert_called_once()
