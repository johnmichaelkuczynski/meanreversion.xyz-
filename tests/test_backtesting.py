import numpy as np
import pandas as pd

from backtesting_engine import (
    backtest_oversold_level,
    compute_reversion_adjusted_returns,
    render_backtest_readout_html,
    render_reversion_adjusted_html,
    walk_forward_pct_deviations,
)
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
    assert updated_html.count("Reversion-Adjusted Expected Return") >= 1
    assert "Adjusted expected return" in updated_html
    assert "Reversion strength:" in updated_html


def test_reversion_adjusted_formula_and_zero_episode_dash():
    mock_result = {
        "episode_count": 5,
        "horizons": [
            {"short_label": "1M", "long_label": "1 Month", "episodes": 5, "median": 0.20, "baseline_median": 0.04},
            {"short_label": "6M", "long_label": "6 Months", "episodes": 0, "median": None, "baseline_median": 0.12},
            {"short_label": "1Y", "long_label": "1 Year", "episodes": 10, "median": 0.80, "baseline_median": 0.20},
            {"short_label": "3Y", "long_label": "3 Years", "episodes": 3, "median": 1.50, "baseline_median": 0.60},
            {"short_label": "5Y", "long_label": "5 Years", "episodes": 0, "median": None, "baseline_median": 1.10},
            {"short_label": "10Y", "long_label": "10 Years", "episodes": 0, "median": None, "baseline_median": 2.50},
        ],
    }
    # ADF p = 0.10 -> S = 1 - 0.10/0.5 = 0.80
    calc = compute_reversion_adjusted_returns(mock_result, 0.10)
    assert abs(calc["reversion_strength"] - 0.80) < 1e-12
    # 1M: W = 0.80 * 5 / 10 = 0.40 -> 0.04 + 0.40 * (0.20 - 0.04) = 0.104
    assert abs(calc["horizons"][0]["adjusted"] - 0.104) < 1e-12
    # 6M: n = 0 -> None
    assert calc["horizons"][1]["adjusted"] is None
    # 1Y: W = 0.80 * 10 / 15 = 0.533333... -> 0.20 + (8/15) * 0.60 = 0.52
    assert abs(calc["horizons"][2]["adjusted"] - 0.52) < 1e-12

    # Clamp S at 0 when ADF p >= 0.50
    calc_zero = compute_reversion_adjusted_returns(mock_result, 0.75)
    assert calc_zero["reversion_strength"] == 0.0
    assert abs(calc_zero["horizons"][0]["adjusted"] - 0.04) < 1e-12

    html = render_reversion_adjusted_html(mock_result, 0.10)
    assert "Reversion-Adjusted Expected Return" in html
    assert "Reversion strength: 0.80 (from ADF p = 0.100)" in html
    assert "Adjusted expected return" in html
    assert "+10.4%" in html
    assert "+52.0%" in html
    assert "<td>—</td>" in html
