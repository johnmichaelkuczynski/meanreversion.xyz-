"""Tests for Page 5 (5 · Compare Backtests)."""
from compare_backtests_workspace import render_compare_backtests_table_html


def _sample_snapshot(symbol, is_oversold=True, slope=25.0, gap=-40.0, hl=45.0, adf_p=0.02, verdict="WINNER", vol=0.50):
    if is_oversold:
        bt = {
            "episode_count": 6,
            "horizons": [
                {"short_label": "1M", "long_label": "1 Month", "episodes": 6, "median": 0.12, "pct_positive": 0.67, "worst": -0.20, "baseline_median": 0.03},
                {"short_label": "6M", "long_label": "6 Months", "episodes": 6, "median": 0.35, "pct_positive": 0.83, "worst": -0.10, "baseline_median": 0.14},
                {"short_label": "1Y", "long_label": "1 Year", "episodes": 6, "median": 0.90, "pct_positive": 0.83, "worst": -0.05, "baseline_median": 0.30},
                {"short_label": "3Y", "long_label": "3 Years", "episodes": 5, "median": 2.10, "pct_positive": 1.00, "worst": 0.40, "baseline_median": 1.20},
            ],
        }
        adj = {
            "horizons": [
                {"short_label": "1Y", "long_label": "1 Year", "episodes": 6, "adjusted": 0.65},
                {"short_label": "3Y", "long_label": "3 Years", "episodes": 5, "adjusted": 1.75},
            ],
        }
    else:
        bt, adj = None, None
    return {
        "symbol": symbol,
        "verdict": verdict,
        "pull_strength": "STRONG" if adf_p < 0.05 else "WEAK",
        "half_life_days": hl,
        "adf_pvalue": adf_p,
        "slope_pct": slope,
        "current_gap": gap,
        "is_oversold": is_oversold,
        "backtest": bt,
        "adjusted": adj,
        "volatility_ann": vol,
    }


def test_compare_table_bolds_better_values_and_handles_not_oversold():
    snap_a = _sample_snapshot("SOXL", is_oversold=True, slope=35.0, gap=-63.4, hl=40.0, adf_p=0.019, verdict="WINNER", vol=0.80)
    snap_b = _sample_snapshot("AAPL", is_oversold=False, slope=22.0, gap=+12.5, hl=110.0, adf_p=0.450, verdict="TRENDING, NOT MEAN-REVERTING", vol=0.30)
    html = render_compare_backtests_table_html(snap_a, snap_b)

    for label in (
        "Verdict",
        "Pull (half-life, ADF p)",
        "Mean slope %/yr",
        "Current % vs mean",
        "Episodes at ≥ current deviation",
        "Median return 1M",
        "Median return 6M",
        "Median return 1Y",
        "Median return 3Y",
        "% profitable 1Y",
        "Worst 1Y",
        "Any-day median 1Y",
        "Adjusted expected return 1Y",
        "Adjusted expected return 3Y",
        "Volatility (ann.)",
        "Sharpe (1Y)",
        "Kelly fraction",
    ):
        assert label in html

    # Better values bolded for SOXL: verdict, lower half-life, lower ADF p, higher slope
    assert "<strong>WINNER</strong>" in html
    assert "<strong>40.0d</strong>" in html
    assert "<strong>0.019</strong>" in html
    assert "<strong>+35.00%</strong>" in html
    # Above-mean ticker shows "not oversold" with no failure text
    assert html.count("not oversold") == 10
    # Volatility shown for both (lower 30.0% bolded); Sharpe & Kelly show "—" for not-oversold ticker
    assert "80.0%" in html
    assert "<strong>30.0%</strong>" in html
    # SOXL: (0.65 - 0.04) / 0.80 = 0.7625 -> 0.76; (0.65 - 0.04) / 0.64 = 0.953125 -> 95.3%
    assert "<td>0.76</td><td>—</td>" in html
    assert "<td>95.3%</td><td>—</td>" in html

    # Oversold ticker with TRENDING, NOT MEAN-REVERTING (ADF p >= 0.05) still shows Volatility, "—" for Sharpe & Kelly
    snap_btc = _sample_snapshot("BTC", is_oversold=True, slope=55.0, gap=-70.0, hl=800.0, adf_p=0.636, verdict="TRENDING, NOT MEAN-REVERTING", vol=0.55)
    html2 = render_compare_backtests_table_html(snap_a, snap_btc)
    assert "<strong>55.0%</strong>" in html2
    assert "<td>0.76</td><td>—</td>" in html2
    assert "<td>95.3%</td><td>—</td>" in html2


def test_compare_backtests_page_renders_and_compares_soxl_and_btc():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string("""
from compare_backtests_workspace import render_compare_backtests_workspace
render_compare_backtests_workspace()
""", default_timeout=90).run()
    assert not app.exception, app.exception
    # Submit the Compare form with default SOXL vs BTC
    app.button[0].click().run()
    assert not app.exception, app.exception
    html = "\n".join(m.value for m in app.markdown)
    assert "cb-compare-table" in html
    assert "<th>SOXL</th><th>BTC</th>" in html
    assert "Adjusted expected return 1Y" in html
    assert "Adjusted expected return 3Y" in html
    assert "Volatility (ann.)" in html
    assert "Sharpe (1Y)" in html
    assert "Kelly fraction" in html
    assert "<strong>" in html
