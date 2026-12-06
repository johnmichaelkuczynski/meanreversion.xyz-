"""Residual diagnostics and strictly prefix-fitted page-one evidence.

The chart geometry and legacy hand-score calculations are deliberately untouched.
In particular, its lower channel is the historical MINIMUM log intercept, not a
standard-deviation band. Every monthly reading freezes that same envelope rule.
"""
import math
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller
from statsmodels.tools.sm_exceptions import SingularMatrixWarning

from mean_reversion_weights import CONFIG, weighted_fit
from mean_reversion_winner import _history_arrays

HORIZONS = (21, 63, 126, 252)
MIN_SIGNALS = 10
NO_PULL_NOTE = "line is descriptive only — no demonstrated pull"


def classify_pull(pvalue, half_life):
    if (pvalue is None or half_life is None or not 0 <= pvalue <= 1
            or not 0 < half_life < math.inf):
        return "WEAK"
    if pvalue < .05 and half_life <= 126:
        return "STRONG"
    if pvalue < .10 and half_life <= 252:
        return "MODERATE"
    return "WEAK"


def residual_diagnostics(residual, years):
    residual = np.asarray(residual, dtype=float)
    if residual.ndim != 1 or not np.all(np.isfinite(residual)):
        raise ValueError("Residuals must be a finite daily series.")
    result = {
        "phi": None, "ar_intercept": None, "half_life_days": None,
        "adf_statistic": None, "adf_pvalue": None, "adf_lags": None,
        "crossings": 0, "crossings_per_year": 0., "pull_strength": "WEAK",
        "error": None,
    }
    if len(residual) < 8 or np.ptp(residual) <= 1e-12:
        result["error"] = "Too few varying residuals for AR(1) and ADF diagnostics."
        return result
    signs = np.sign(residual)
    signs = signs[signs != 0]
    crossings = int(np.count_nonzero(signs[1:] != signs[:-1]))
    result["crossings"] = crossings
    result["crossings_per_year"] = float(crossings / years) if years > 0 else 0.
    design = np.column_stack((np.ones(len(residual)-1), residual[:-1]))
    coefficients, _, rank, _ = np.linalg.lstsq(design, residual[1:], rcond=None)
    if rank == 2:
        a, phi = map(float, coefficients)
        result.update(ar_intercept=a, phi=phi)
        if 0 < phi < 1:
            result["half_life_days"] = -math.log(2) / math.log(phi)
        elif phi >= 1:
            result["half_life_days"] = math.inf
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SingularMatrixWarning)
            statistic, pvalue, lags, *_ = adfuller(
                residual, regression="c", autolag="AIC", result_object=False,
            )
        if any(issubclass(item.category, SingularMatrixWarning) for item in caught):
            raise ValueError("ADF design matrix is rank-deficient")
        if not np.isfinite(statistic) or not np.isfinite(pvalue):
            raise ValueError("Non-finite ADF result")
        result.update(adf_statistic=float(statistic), adf_pvalue=float(pvalue), adf_lags=int(lags))
    except (ValueError, np.linalg.LinAlgError) as exc:
        result["error"] = f"ADF unavailable: {exc}."
    result["pull_strength"] = classify_pull(result["adf_pvalue"], result["half_life_days"])
    return result


def freeze_reading(history):
    """No future argument exists: a reading uses only this supplied prefix."""
    fit = weighted_fit(history)
    # Exactly the same full-prefix envelope used by fit_channel.
    residual = fit["residual"]
    lower_residual = float(np.min(residual))
    current_residual = float(residual[-1])
    # Numerical equality at the envelope must survive independent dot products.
    buy = bool(fit["slope"] > 0 and current_residual <= lower_residual + 1e-12)
    return {
        "date": fit["dates"][-1].date().isoformat(),
        "origin": fit["dates"][0].date().isoformat(),
        "observations": len(fit["prices"]),
        "slope": fit["slope"], "intercept": fit["intercept"],
        "residual": current_residual, "lower_residual": lower_residual,
        "frozen_mean_log": float(fit["intercept"] + fit["slope"] * fit["t"][-1]),
        "frozen_lower_log": float(fit["intercept"] + fit["slope"] * fit["t"][-1] + lower_residual),
        "buy": buy,
    }


def walk_forward(history):
    """Expanding monthly fits, a fixed 252-session embargo, and no censor bias."""
    dates, prices = _history_arrays(history)
    t = np.asarray((dates-dates[0]).days, dtype=float) / CONFIG["calendar_days"]
    log_prices = np.log(prices)
    periods = dates.to_period("M")
    month_ends = np.flatnonzero(np.r_[periods[:-1] != periods[1:], True])
    minimum_date = dates[0] + pd.DateOffset(years=3)
    readings, signals, next_eligible = [], [], 0
    for index in month_ends:
        if dates[index] < minimum_date:
            continue
        # Do not call the last observation of a still-open month a month-end.
        # Completed preceding months use their actual last supplied trading close.
        if index == len(dates)-1 and dates[index] < dates[index] + pd.offsets.BMonthEnd(0):
            continue
        prefix = {
            "symbol": history["symbol"],
            "dates": history["dates"][:index+1],
            "prices": history["prices"][:index+1],
        }
        reading = freeze_reading(prefix)
        reading["index"] = int(index)
        reading["eligible"] = bool(index >= next_eligible)
        readings.append(reading)
        if not reading["buy"] or index < next_eligible:
            continue
        returns = {
            str(h): float(prices[index+h] / prices[index] - 1)
            if index+h < len(prices) else None for h in HORIZONS
        }
        stop = min(index+253, len(prices))
        mean_log = reading["intercept"] + reading["slope"] * t[index+1:stop]
        touches = np.flatnonzero(log_prices[index+1:stop] >= mean_log)
        complete = index+252 < len(prices)
        signals.append({
            **reading, "entry_price": float(prices[index]), "returns": returns,
            "complete_252": bool(complete),
            # An early observed touch does NOT selectively admit censored wins.
            "reversion_success": bool(len(touches)) if complete else None,
            "first_touch_sessions": int(touches[0]+1) if len(touches) else None,
        })
        next_eligible = int(index)+252
    mature = [signal for signal in signals if signal["complete_252"]]
    reverted = (float(np.mean([signal["reversion_success"] for signal in mature]))
                if mature else None)
    rows = []
    for horizon in HORIZONS:
        values = [signal["returns"][str(horizon)] for signal in signals
                  if signal["returns"][str(horizon)] is not None]
        rows.append({
            "horizon": horizon, "signals": len(values),
            "hit_rate": float(np.mean(np.asarray(values) > 0)) if values else None,
            "median_return": float(np.median(values)) if values else None,
            "reversion_success": reverted, "reversion_signals": len(mature),
        })
    return {
        "rows": rows, "signals": signals, "frozen_readings": readings,
        "monthly_readings": len(readings), "selected_signals": len(signals),
        "complete_signals": len(mature),
        "evaluated_126": rows[2]["signals"], "reversion_success": reverted,
    }


def evidence_verdict(slope, history_sufficient, pull_strength, signals_126, hit_126):
    """Downward slope is always LOSER once three calendar years exist.

    Positive slopes without ten *observed* 126-session outcomes cannot establish
    the required hit rate, even when the residual diagnostics appear favorable.
    """
    if not history_sufficient:
        return "INSUFFICIENT DATA"
    if slope <= 0:
        return "LOSER"
    if signals_126 < MIN_SIGNALS:
        return "INSUFFICIENT DATA"
    if pull_strength in ("STRONG", "MODERATE") and hit_126 is not None and hit_126 >= .60:
        return "WINNER"
    return "TRENDING, NOT MEAN-REVERTING"


def analyze_evidence(history):
    fit = weighted_fit(history)
    years = float(fit["t"][-1])
    result = residual_diagnostics(fit["residual"], years)
    validation = walk_forward(history)
    sufficient = bool(fit["dates"][-1] >= fit["dates"][0] + pd.DateOffset(years=3))
    verdict = evidence_verdict(
        fit["slope"], sufficient, result["pull_strength"],
        validation["evaluated_126"], validation["rows"][2]["hit_rate"],
    )
    result.update({
        "years": years, "observations": len(fit["prices"]),
        "history_sufficient": sufficient,
        "required_signals": MIN_SIGNALS,
        "first_date": fit["dates"][0].date().isoformat(),
        "last_date": fit["dates"][-1].date().isoformat(),
        "slope": fit["slope"], "verdict": verdict, "walk_forward": validation,
        "position_note": NO_PULL_NOTE if fit["slope"] > 0 and verdict != "WINNER" else "",
        "counts_note": (
            f"{years:.2f} years / {len(fit['prices']):,} closes; "
            f"{validation['selected_signals']} non-overlapping BUY signals, "
            f"{validation['evaluated_126']} completed 126-day outcomes "
            f"(minimum {MIN_SIGNALS}); {validation['complete_signals']} completed 252-day outcomes."
        ),
    })
    return result
