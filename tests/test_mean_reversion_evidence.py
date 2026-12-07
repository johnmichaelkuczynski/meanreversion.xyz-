import copy
import math

import numpy as np
import pandas as pd
import pytest
from statsmodels.tsa.stattools import adfuller

import mean_reversion_evidence as evidence
from mean_reversion_channels import fit_channel
from mean_reversion_weights import weighted_fit


def synthetic_history(n=2200, *, seed=2026, slope=.2, pulses=False):
    dates = pd.bdate_range("1980-01-01", periods=n)
    t = np.asarray((dates-dates[0]).days)/365.25
    rng = np.random.default_rng(seed)
    residual = np.zeros(n)
    for i in range(1, n):
        residual[i] = .8*residual[i-1] + rng.normal(0, .02)
    y = 4 + slope*t + residual
    if pulses:
        months = dates.to_period("M")
        ends = np.flatnonzero(np.r_[months[:-1] != months[1:], True])
        for sequence, index in enumerate(ends):
            if sequence >= 36 and sequence % 13 == 0:
                y[index] -= 2 + .03*sequence
    return {"symbol": "SYNTHETIC", "dates": dates.strftime("%Y-%m-%d").tolist(),
            "prices": np.exp(y).tolist()}


@pytest.fixture(scope="module")
def long_history():
    return synthetic_history(9000, slope=.4, pulses=True)


def test_ar1_is_ols_with_constant_and_adf_is_constant_only_aic():
    rng = np.random.default_rng(55)
    residual = np.zeros(1600)
    for i in range(1, len(residual)):
        residual[i] = .04 + .8*residual[i-1] + rng.normal(0, .1)
    result = evidence.residual_diagnostics(residual, 6.4)
    expected_phi = np.cov(residual[:-1], residual[1:], ddof=0)[0, 1] / np.var(residual[:-1])
    expected_a = residual[1:].mean() - expected_phi*residual[:-1].mean()
    expected_adf = adfuller(residual, regression="c", autolag="AIC", result_object=False)
    assert result["phi"] == pytest.approx(expected_phi)
    assert result["ar_intercept"] == pytest.approx(expected_a)
    assert result["half_life_days"] == pytest.approx(-math.log(2)/math.log(expected_phi))
    assert result["adf_statistic"] == pytest.approx(expected_adf[0])
    assert result["adf_pvalue"] == pytest.approx(expected_adf[1])
    assert result["adf_lags"] == expected_adf[2]
    assert result["pull_strength"] == "STRONG"


@pytest.mark.parametrize("phi, expected", [(1.001, math.inf), (-.5, math.inf)])
def test_non_reverting_or_nonpositive_phi_has_no_valid_half_life(phi, expected):
    rng = np.random.default_rng(7)
    values = [1.]
    for _ in range(1200):
        values.append(phi*values[-1] + rng.normal(0, .001))
    result = evidence.residual_diagnostics(values, 5.)
    assert result["half_life_days"] == expected
    assert result["pull_strength"] == "WEAK"


def test_crossings_bridge_exact_zeros_but_constant_residuals_are_not_evidence():
    residual = np.array([1., 0, -1., 0, 1., 0, -1., 0, 1.])
    result = evidence.residual_diagnostics(residual, 2)
    assert result["crossings"] == 4
    assert result["crossings_per_year"] == 2
    constant = evidence.residual_diagnostics(np.ones(300), 2)
    assert constant["error"]
    assert constant["pull_strength"] == "WEAK"
    assert constant["half_life_days"] is None


@pytest.mark.parametrize("pvalue,half_life,expected", [
    (.049, 126, "STRONG"), (.05, 126, "MODERATE"),
    (.099, 252, "MODERATE"), (.10, 1, "WEAK"),
    (.049, 126.00001, "MODERATE"), (.049, 252.00001, "WEAK"),
    (None, 10, "WEAK"), (.01, math.inf, "WEAK"), (.01, None, "WEAK"),
])
def test_exact_pull_thresholds_are_not_tuned(pvalue, half_life, expected):
    assert evidence.classify_pull(pvalue, half_life) == expected


def test_frozen_reading_uses_bottom_quintile_without_changing_the_chart_envelope(long_history):
    prefix = {key: value[:2001] if isinstance(value, list) else value
              for key, value in long_history.items()}
    before = copy.deepcopy(prefix)
    frozen = evidence.freeze_reading(prefix)
    model = fit_channel(prefix, prefix["dates"][-1])
    assert frozen["frozen_mean_log"] == pytest.approx(math.log(model["lines"]["median"][-1]))
    assert frozen["frozen_lower_log"] == pytest.approx(math.log(model["lines"]["lower"][-1]))
    assert frozen["slope"] == model["slope"]
    assert frozen["buy_residual_threshold"] == pytest.approx(
        np.quantile(weighted_fit(prefix)["residual"], .20)
    )
    assert frozen["buy_residual_threshold"] > frozen["lower_residual"]
    assert frozen["buy"] == (
        frozen["slope"] > 0 and frozen["residual"] <= frozen["buy_residual_threshold"]
    )
    assert prefix == before


def test_future_prices_cannot_change_any_previously_frozen_monthly_reading(long_history):
    original = evidence.walk_forward(long_history)
    changed = copy.deepcopy(long_history)
    cutoff = 4000
    changed["prices"][cutoff+1:] = (np.asarray(changed["prices"][cutoff+1:])*math.exp(15)).tolist()
    after = evidence.walk_forward(changed)
    before_rows = [row for row in original["frozen_readings"] if row["index"] <= cutoff]
    after_rows = [row for row in after["frozen_readings"] if row["index"] <= cutoff]
    assert before_rows
    assert before_rows == after_rows


@pytest.mark.parametrize("rank,slope,buy", [
    (399, .2, True), (400, .2, True), (401, .2, False), (399, -.2, False),
])
def test_buy_uses_inclusive_twentieth_percentile_not_the_minimum(monkeypatch, long_history, rank, slope, buy):
    prefix = {key: value[:2001] if isinstance(value, list) else value
              for key, value in long_history.items()}
    fit = weighted_fit(prefix)
    residuals = np.linspace(-2, 2, 2001)
    residuals[rank], residuals[-1] = residuals[-1], residuals[rank]
    monkeypatch.setattr(evidence, "weighted_fit", lambda _: {**fit, "slope": slope, "residual": residuals})
    result = evidence.freeze_reading(prefix)
    assert result["buy"] is buy
    assert result["residual"] > result["lower_residual"]


def test_signals_do_not_overlap_and_returns_are_exact_trading_session_offsets(long_history):
    result = evidence.walk_forward(long_history)
    signals = result["signals"]
    assert len(signals) >= 10
    assert all(right["index"] >= left["index"]+126 for left, right in zip(signals, signals[1:]))
    assert any(right["index"] < left["index"]+252 for left, right in zip(signals, signals[1:]))
    for signal in signals:
        for horizon in evidence.HORIZONS:
            target = signal["index"] + horizon
            expected = (long_history["prices"][target] / signal["entry_price"] - 1
                        if target < len(long_history["prices"]) else None)
            assert signal["returns"][str(horizon)] == expected
        origin = pd.Timestamp(signal["origin"])
        end = min(signal["index"]+253, len(long_history["prices"]))
        future_dates = pd.DatetimeIndex(long_history["dates"][signal["index"]+1:end])
        future_t = np.asarray((future_dates-origin).days)/365.25
        frozen_mean = signal["intercept"] + signal["slope"]*future_t
        future_logs = np.log(long_history["prices"][signal["index"]+1:end])
        if signal["complete_252"]:
            assert signal["reversion_success"] == bool(np.any(future_logs >= frozen_mean))


def test_censored_early_reversion_does_not_selectively_count_as_a_win(long_history):
    result = evidence.walk_forward(long_history)
    last_signal = result["signals"][-1]
    stop = last_signal["index"]+11
    shortened = {key: value[:stop] if isinstance(value, list) else value
                 for key, value in long_history.items()}
    result = evidence.walk_forward(shortened)
    last = result["signals"][-1]
    assert last["first_touch_sessions"] is not None
    assert last["complete_252"] is False
    assert last["reversion_success"] is None
    assert last["returns"]["21"] is None
    assert result["rows"][0]["signals"] == len(result["signals"])-1
    assert result["complete_signals"] == sum(s["complete_252"] for s in result["signals"])
    assert result["reversion_success"] == pytest.approx(np.mean([
        s["reversion_success"] for s in result["signals"] if s["complete_252"]
    ]))


@pytest.mark.parametrize("slope,pull,n,hit,expected", [
    (-.1, "STRONG", 0, None, "LOSER"),
    (-.1, "WEAK", 10, 1., "LOSER"),
    (0., "WEAK", 10, 1., "LOSER"),
    (.1, "STRONG", 5, 1., "PROMISING — LIMITED TRACK RECORD"),
    (.1, "MODERATE", 0, None, "PROMISING — LIMITED TRACK RECORD"),
    (.1, "WEAK", 0, None, "TRENDING, NOT MEAN-REVERTING"),
    (.1, "WEAK", 10, 1., "TRENDING, NOT MEAN-REVERTING"),
    (.1, "MODERATE", 6, .599, "MEAN-REVERTING, NO PROVEN EDGE"),
    (.1, "STRONG", 6, None, "MEAN-REVERTING, NO PROVEN EDGE"),
    (.1, "MODERATE", 6, .6, "WINNER"),
])
def test_verdict_thresholds_and_exact_order(slope, pull, n, hit, expected):
    assert evidence.evidence_verdict(slope, pull, n, hit) == expected


def test_three_calendar_years_not_the_legacy_five_year_gate():
    history = synthetic_history(1040)
    result = evidence.analyze_evidence(history)
    assert result["history_sufficient"]
    assert not (weighted_fit(history)["t"][-1] >= 5)
    assert result["verdict"] == "PROMISING — LIMITED TRACK RECORD"
    assert "(minimum 6)" in result["counts_note"]
    assert result["position_note"] == ""


def test_monthly_training_starts_after_three_years_and_skips_partial_final_month(long_history):
    result = evidence.walk_forward(long_history)
    first = pd.Timestamp(long_history["dates"][0])
    assert all(pd.Timestamp(row["date"]) >= first + pd.DateOffset(years=3)
               for row in result["frozen_readings"])
    final = pd.Timestamp(long_history["dates"][-1])
    if final < final + pd.offsets.BMonthEnd(0):
        assert result["frozen_readings"][-1]["date"] != final.date().isoformat()


def test_ticker_identity_does_not_change_any_evidence_or_threshold():
    history = synthetic_history()
    first = evidence.analyze_evidence(history)
    second = evidence.analyze_evidence({**history, "symbol": "UVXY"})
    assert first == second


def test_workspace_adds_evidence_only_after_normalizing_unchanged_hand_scores(monkeypatch):
    import mean_reversion_workspace as workspace
    history = synthetic_history()
    legacy = workspace.analyze_winner(history)
    refs = {symbol: workspace.analyze_winner({**history, "symbol": symbol})
            for symbol in workspace.CONFIG["reference_symbols"]}
    expected = workspace.normalize_scores(legacy, refs.values())
    monkeypatch.setattr(workspace, "_cached_reference_analyses", lambda: (refs, []))
    monkeypatch.setattr(workspace, "_cached_reversion_evidence", lambda _: {"verdict": "INSUFFICIENT DATA"})
    result, scores, missing = workspace._winner_reading(history)
    assert scores == expected
    assert not missing
    assert result["mean_reversion_evidence"]["verdict"] == "INSUFFICIENT DATA"
    for key in ("pull", "raw_scores", "scores", "winner", "slope", "intercept"):
        assert result[key] == legacy[key]


def test_bad_history_is_not_silently_repaired_or_replaced():
    history = synthetic_history()
    history["prices"][30] = math.nan
    with pytest.raises(ValueError):
        evidence.analyze_evidence(history)
