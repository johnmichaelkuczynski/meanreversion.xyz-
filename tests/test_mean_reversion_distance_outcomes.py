import numpy as np
import pandas as pd

from mean_reversion_distance_outcomes import (
    _cluster_episodes,
    compute_distance_outcomes,
    render_distance_outcomes_html,
    walk_forward_pct_deviations,
)
from mean_reversion_weights import weighted_fit


def _synthetic_history(n_days=2200, amplitude=0.35, period=200.0):
    dates = pd.bdate_range("2015-01-02", periods=n_days)
    t = np.arange(n_days, dtype=float)
    log_prices = np.log(50.0) + 0.0004 * t + amplitude * np.sin(2 * np.pi * t / period)
    return {
        "symbol": "SYN",
        "dates": [d.date().isoformat() for d in dates],
        "prices": np.exp(log_prices).tolist(),
    }


def test_walk_forward_deviations_match_prefix_weighted_fit_with_no_lookahead():
    history = _synthetic_history(1200)
    _, _, vec_dev = walk_forward_pct_deviations(history)

    # Check exact agreement with calling weighted_fit on each prefix
    for idx in (800, 950, 1199):
        prefix = {
            "symbol": "SYN",
            "dates": history["dates"][:idx + 1],
            "prices": history["prices"][:idx + 1],
        }
        fit = weighted_fit(prefix)
        exact = float(np.expm1(fit["residual"][-1]) * 100.0)
        assert abs(vec_dev[idx] - exact) < 1e-9

    # Mutating future prices after day 900 must not change day 900's deviation
    mutated = {
        **history,
        "prices": history["prices"][:901] + [p * 5.0 for p in history["prices"][901:]],
    }
    _, _, mutated_dev = walk_forward_pct_deviations(mutated)
    assert abs(mutated_dev[900] - vec_dev[900]) < 1e-12


def test_episode_clustering_uses_first_day_and_20_day_separation():
    indices = [100, 101, 105, 119, 138, 160, 165, 200]
    # 100..138 are each <20 days from previous match -> single episode starting at 100
    # 160 is 22 days after 138 -> new episode starting at 160 (165 stays in it)
    # 200 is 35 days after 165 -> new episode starting at 200
    assert _cluster_episodes(indices, gap_days=20) == [100, 160, 200]


def test_widening_to_ten_points_and_insufficient_fallback():
    short_history = _synthetic_history(500)
    out = compute_distance_outcomes(short_history, -25.0)
    assert out["sufficient"] is False
    assert out["episode_count"] == 0
    assert out["summary"] == "Too few past instances at this distance to judge (0 found)"
    html = render_distance_outcomes_html(out)
    assert "Too few past instances at this distance to judge (0 found)" in html
    assert "mr-distance-insufficient" in html
    assert "<table" not in html


def test_synthetic_oscillator_produces_table_and_baseline():
    history = _synthetic_history(2400, amplitude=0.35, period=180.0)
    out = compute_distance_outcomes(history, -25.0)
    assert out["sufficient"] is True
    assert out["episode_count"] >= 3
    assert [h["label"] for h in out["horizons"]] == ["1M", "3M", "6M", "12M"]
    for h in out["horizons"]:
        assert h["baseline_median"] is not None
        assert h["episodes"] <= out["episode_count"]
    html = render_distance_outcomes_html(out)
    assert "Historical Outcome at This Distance" in html
    assert "Baseline median (any day)" in html
    assert "Median return" in html
    assert "Avg return" in html
    assert "% positive" in html
    assert "Worst" in html
