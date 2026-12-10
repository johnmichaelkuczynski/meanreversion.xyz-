"""Walk-forward historical outcomes at the stock's current distance from its mean."""
from html import escape
from math import isfinite

import numpy as np
import pandas as pd

from mean_reversion_weights import CONFIG

HORIZONS = (
    ("1M", 21, "1-month"),
    ("3M", 63, "3-month"),
    ("6M", 126, "6-month"),
    ("12M", 252, "12-month"),
)
PRIMARY_BAND = 5.0
WIDENED_BAND = 10.0
MIN_PRIMARY_EPISODES = 5
MIN_DISPLAY_EPISODES = 3
EPISODE_GAP_DAYS = 20
WARMUP_YEARS = 3


def walk_forward_pct_deviations(history):
    """Daily walk-forward % deviation from the 7-year recency-weighted straight mean.

    Uses only data available up to each trading day (zero lookahead).
    Algebraically equivalent to calling weighted_fit on each prefix [:k+1],
    because the common decay factor 0.5**(t[k]/H) cancels in weighted least squares.
    """
    prices = np.asarray(history["prices"], dtype=float)
    dates = pd.DatetimeIndex(
        pd.to_datetime(history["dates"], utc=True)
    ).tz_localize(None).normalize()
    n = len(prices)
    if n != len(dates) or n < 2:
        raise ValueError("At least two adjusted daily closes are required.")
    if not np.all(np.isfinite(prices) & (prices > 0)):
        raise ValueError("Adjusted closes must be positive and finite.")
    if dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("History must have distinct ascending dates.")

    t = np.asarray((dates - dates[0]).days, dtype=float) / CONFIG["calendar_days"]
    y = np.log(prices)
    u = np.exp(t * (np.log(2.0) / CONFIG["half_life_years"]))

    w = np.cumsum(u)
    wt = np.cumsum(u * t)
    wy = np.cumsum(u * y)
    wtt = np.cumsum(u * t * t)
    wty = np.cumsum(u * t * y)

    mean_t = wt / w
    mean_y = wy / w
    var_t = wtt / w - mean_t * mean_t
    cov_ty = wty / w - mean_t * mean_y

    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.where(var_t > 1e-18, cov_ty / var_t, np.nan)
        intercept = mean_y - slope * mean_t
        fitted = intercept + slope * t
        pct_dev = np.expm1(y - fitted) * 100.0
    return dates, prices, pct_dev


def _cluster_episodes(indices, gap_days=EPISODE_GAP_DAYS):
    """Group matched trading days < gap_days apart; keep each episode's first day."""
    entries = []
    last_match = None
    for idx in indices:
        idx = int(idx)
        if last_match is None or (idx - last_match) >= gap_days:
            entries.append(idx)
        last_match = idx
    return entries


def _match_episodes(pct_dev, current_pct, band, start_idx, stop_idx):
    """Find separated past episode entries on the same side within ±band pp."""
    if start_idx >= stop_idx:
        return []
    window = pct_dev[start_idx:stop_idx]
    valid = np.isfinite(window)
    if current_pct < 0:
        same_side = window < 0
    elif current_pct > 0:
        same_side = window > 0
    else:
        same_side = np.ones_like(window, dtype=bool)
    within_band = np.abs(window - current_pct) <= band
    matched = np.flatnonzero(valid & same_side & within_band) + start_idx
    return _cluster_episodes(matched)


def _stats(values):
    if len(values) == 0:
        return {
            "count": 0,
            "median": None,
            "avg": None,
            "pct_positive": None,
            "worst": None,
        }
    arr = np.asarray(values, dtype=float)
    return {
        "count": int(len(arr)),
        "median": float(np.median(arr)),
        "avg": float(np.mean(arr)),
        "pct_positive": float(np.mean(arr > 0)),
        "worst": float(np.min(arr)),
    }


def _fmt_signed_pct(value):
    if value is None or not isfinite(value):
        return "—"
    return f"{value * 100:+.1f}%"


def _fmt_pos_pct(value):
    if value is None or not isfinite(value):
        return "—"
    return f"{value * 100:.0f}%"


def _build_summary_line(symbol, start_year, current_pct, band, widened, episode_count, horizons):
    if episode_count < MIN_DISPLAY_EPISODES:
        return f"Too few past instances at this distance to judge ({episode_count} found)"

    if current_pct == 0:
        distance_phrase = f"within {int(round(band))}% of its mean"
    else:
        side = "below" if current_pct < 0 else "above"
        low = max(0, int(round(abs(current_pct) - band)))
        high = int(round(abs(current_pct) + band))
        distance_phrase = f"{low}–{high}% {side} its mean"

    widened_note = ", widened to ±10 percentage points" if widened else ""
    chosen = None
    for item in reversed(horizons):
        if item["episodes"] > 0 and item["median"] is not None:
            chosen = item
            break

    if chosen is None:
        return f"Too few past instances at this distance to judge ({episode_count} found)"

    ep_word = "episode" if chosen["episodes"] == 1 else "episodes"
    return (
        f"When {symbol} was {distance_phrase} "
        f"({chosen['episodes']} {ep_word} since {start_year}{widened_note}), "
        f"the median {chosen['long_label']} return was {_fmt_signed_pct(chosen['median'])} "
        f"vs. {_fmt_signed_pct(chosen['baseline_median'])} on a typical day."
    )


def compute_distance_outcomes(history, current_pct):
    """Compute walk-forward forward-return outcomes at the current % deviation."""
    if not history or len(history.get("dates", [])) < 2 or current_pct is None or not isfinite(current_pct):
        return {
            "sufficient": False,
            "episode_count": 0,
            "widened": False,
            "band": PRIMARY_BAND,
            "summary": "Too few past instances at this distance to judge (0 found)",
            "horizons": [],
        }

    dates, prices, pct_dev = walk_forward_pct_deviations(history)
    n = len(prices)
    min_horizon = HORIZONS[0][1]
    warmup_date = dates[0] + pd.DateOffset(years=WARMUP_YEARS)
    start_idx = int(np.searchsorted(dates, warmup_date, side="left"))
    stop_idx = max(start_idx, n - min_horizon)

    band = PRIMARY_BAND
    widened = False
    episodes = _match_episodes(pct_dev, float(current_pct), band, start_idx, stop_idx)
    if len(episodes) < MIN_PRIMARY_EPISODES:
        band = WIDENED_BAND
        widened = True
        episodes = _match_episodes(pct_dev, float(current_pct), band, start_idx, stop_idx)

    horizon_results = []
    for label, days, long_label in HORIZONS:
        ep_returns = [
            float(prices[idx + days] / prices[idx] - 1.0)
            for idx in episodes
            if idx + days < n
        ]
        ep_stats = _stats(ep_returns)
        if n > days:
            base_returns = prices[days:] / prices[:-days] - 1.0
            base_stats = _stats(base_returns)
        else:
            base_stats = _stats([])
        horizon_results.append({
            "label": label,
            "days": days,
            "long_label": long_label,
            "episodes": ep_stats["count"],
            "median": ep_stats["median"],
            "avg": ep_stats["avg"],
            "pct_positive": ep_stats["pct_positive"],
            "worst": ep_stats["worst"],
            "baseline_count": base_stats["count"],
            "baseline_median": base_stats["median"],
            "baseline_avg": base_stats["avg"],
            "baseline_pct_positive": base_stats["pct_positive"],
            "baseline_worst": base_stats["worst"],
        })

    episode_count = len(episodes)
    sufficient = episode_count >= MIN_DISPLAY_EPISODES
    start_year = int(dates[0].year)
    symbol = str(history.get("symbol", ""))
    summary = _build_summary_line(
        symbol, start_year, float(current_pct), band, widened, episode_count, horizon_results,
    )
    return {
        "sufficient": sufficient,
        "episode_count": episode_count,
        "episode_dates": [dates[idx].date().isoformat() for idx in episodes],
        "band": band,
        "widened": widened,
        "current_pct": float(current_pct),
        "start_year": start_year,
        "summary": summary,
        "horizons": horizon_results,
    }


def render_distance_outcomes_html(outcome):
    """Render the compact Historical Outcome at This Distance block as HTML."""
    if not isinstance(outcome, dict):
        return ""
    style = (
        "<style>"
        ".mr-distance-outcomes{margin:0.55rem 0 0.7rem;max-width:640px;}"
        ".mr-distance-heading{font-size:0.85rem;font-weight:750;text-transform:uppercase;"
        "letter-spacing:0.04em;color:#334155;margin-bottom:0.2rem;}"
        ".mr-distance-summary{font-size:0.96rem;color:#111;line-height:1.35;margin-bottom:0.4rem;}"
        ".mr-distance-insufficient{font-size:0.93rem;color:#64748b;line-height:1.35;}"
        ".mr-distance-table{width:100%;border-collapse:collapse;font-size:0.88rem;"
        "font-variant-numeric:tabular-nums;background:#fff;border:1px solid #e2e8f0;}"
        ".mr-distance-table th,.mr-distance-table td{padding:0.32rem 0.55rem;"
        "border-bottom:1px solid #e2e8f0;text-align:right;color:#111;}"
        ".mr-distance-table thead th{background:#f8fafc;font-weight:700;color:#334155;}"
        ".mr-distance-table tbody th{text-align:left;font-weight:600;color:#334155;}"
        ".mr-distance-table tr.mr-distance-baseline th,.mr-distance-table tr.mr-distance-baseline td{"
        "background:#f8fafc;color:#475569;border-bottom:none;}"
        "</style>"
    )
    summary = escape(str(outcome.get("summary", "")))
    if not outcome.get("sufficient"):
        return (
            f"{style}"
            '<section class="mr-distance-outcomes" aria-label="Historical Outcome at This Distance">'
            '<div class="mr-distance-heading">Historical Outcome at This Distance</div>'
            f'<div class="mr-distance-insufficient">{summary}</div>'
            "</section>"
        )

    horizons = outcome.get("horizons") or []
    headers = "".join(f"<th>{escape(h['label'])}</th>" for h in horizons)
    rows_spec = (
        ("Episodes", lambda h: str(h["episodes"])),
        ("Median return", lambda h: _fmt_signed_pct(h["median"])),
        ("Avg return", lambda h: _fmt_signed_pct(h["avg"])),
        ("% positive", lambda h: _fmt_pos_pct(h["pct_positive"])),
        ("Worst", lambda h: _fmt_signed_pct(h["worst"])),
        ("Baseline median (any day)", lambda h: _fmt_signed_pct(h["baseline_median"])),
    )
    body_rows = []
    for row_label, getter in rows_spec:
        cells = "".join(f"<td>{escape(getter(h))}</td>" for h in horizons)
        cls = ' class="mr-distance-baseline"' if row_label.startswith("Baseline") else ""
        body_rows.append(f"<tr{cls}><th>{escape(row_label)}</th>{cells}</tr>")

    return (
        f"{style}"
        '<section class="mr-distance-outcomes" aria-label="Historical Outcome at This Distance">'
        '<div class="mr-distance-heading">Historical Outcome at This Distance</div>'
        f'<div class="mr-distance-summary">{summary}</div>'
        f'<table class="mr-distance-table"><thead><tr><th></th>{headers}</tr></thead>'
        f"<tbody>{''.join(body_rows)}</tbody></table>"
        "</section>"
    )
