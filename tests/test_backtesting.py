import numpy as np
import pandas as pd

from backtesting_engine import backtest_oversold_level, render_backtest_readout_html, walk_forward_pct_deviations
from mean_reversion_weights import weighted_fit


def _synthetic_history(n_days=3400, amplitude=0.55, period=260.0):
    dates = pd.bdate_range("2010-01-04", periods=n_days)
    t = np.arange(n_days, dtype=float)
    log_prices = np.log(20.0) + 0.0005 * t + amplitude * np.sin(2 * np.pi * t / period)
    return {
        "symbol": "SYN",
        "dates": [d.date().isoformat() for d in dates],
        "prices": np.exp(log_prices).tolist(),
    }


def test_walk_forward_deviations_have_no_lookahead():
    history = _synthetic_history(1200)
    _, _, vec_dev = walk_forward_pct_deviations(history)
    for idx in (600, 900, 1199):
        prefix = {
            "symbol": "SYN",
            "dates": history["dates"][:idx + 1],
            "prices": history["prices"][:idx + 1],
        }
        fit = weighted_fit(prefix)
        exact = float(np.expm1(fit["residual"][-1]) * 100.0)
        assert abs(vec_dev[idx] - exact) < 1e-9

    mutated = {
        **history,
        "prices": history["prices"][:801] + [p * 4.0 for p in history["prices"][801:]],
    }
    _, _, mutated_dev = walk_forward_pct_deviations(mutated)
    assert abs(mutated_dev[800] - vec_dev[800]) < 1e-12


def test_backtest_reports_all_six_horizons_and_html():
    history = _synthetic_history(3400)
    result = backtest_oversold_level(history, 30.0)
    assert result["episode_count"] >= 3
    assert [h["long_label"] for h in result["horizons"]] == [
        "1 Month", "6 Months", "1 Year", "3 Years", "5 Years", "10 Years",
    ]
    for h in result["horizons"]:
        assert h["episodes"] > 0
        assert h["median"] is not None
        assert h["baseline_median"] is not None
    html = render_backtest_readout_html(result, "Test heading")
    for label in ("1 Month", "6 Months", "1 Year", "3 Years", "5 Years", "10 Years"):
        assert label in html
    assert "Any-day median" in html


def test_backtest_handles_never_reached_level_cleanly():
    history = _synthetic_history(1500, amplitude=0.2)
    result = backtest_oversold_level(history, 90.0)
    assert result["episode_count"] == 0
    assert "no historical walk-forward episodes" in result["summary"]
    html = render_backtest_readout_html(result, "Extreme level")
    assert "<table" not in html


def test_backtesting_workspace_defaults_to_soxl_and_accepts_custom_pct():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_string("""
from backtesting_workspace import render_backtesting_workspace
render_backtesting_workspace()
""", default_timeout=60).run()
    assert not app.exception, app.exception
    html = "\n".join(m.value for m in app.markdown)
    assert "BACKTESTING: SOXL" in html
    assert "10 Years" in html
    assert "1 Month" in html

    # Enter custom oversold percentage 30.0 below the chart
    app.number_input("bt_workspace_custom_oversold_pct").set_value(30.0).run()
    assert not app.exception, app.exception
    updated_html = "\n".join(m.value for m in app.markdown)
    assert "at least 30.0% below its mean" in updated_html
