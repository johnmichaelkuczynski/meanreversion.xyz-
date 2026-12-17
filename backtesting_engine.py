"""Walk-forward oversold backtesting engine for the Backtesting page."""
from html import escape
from math import isfinite

import numpy as np
import pandas as pd

from mean_reversion_evidence import residual_diagnostics
from mean_reversion_weights import CONFIG, weighted_fit
from risk_metrics import compute_risk_metrics, render_risk_metrics_rows_html

HORIZONS = (
    ("1M", 21, "1 Month"),
    ("6M", 126, "6 Months"),
    ("1Y", 252, "1 Year"),
    ("3Y", 756, "3 Years"),
    ("5Y", 1260, "5 Years"),
    ("10Y", 2520, "10 Years"),
)
DEFAULT_WARMUP_YEARS = 2
DEFAULT_EPISODE_GAP_DAYS = 20


def walk_forward_pct_deviations(history):
    """Daily walk-forward % deviation from the 7-year recency-weighted straight mean.

    Uses only data available up to each trading day (zero lookahead).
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


def _cluster_episodes(indices, gap_days=DEFAULT_EPISODE_GAP_DAYS):
    """Group matched trading days < gap_days apart; keep each episode's first day."""
    entries = []
    last_match = None
    for idx in indices:
        idx = int(idx)
        if last_match is None or (idx - last_match) >= gap_days:
            entries.append(idx)
        last_match = idx
    return entries


def _stats(values):
    if len(values) == 0:
        return {
            "count": 0,
            "median": None,
            "avg": None,
            "pct_positive": None,
            "worst": None,
            "best": None,
        }
    arr = np.asarray(values, dtype=float)
    return {
        "count": int(len(arr)),
        "median": float(np.median(arr)),
        "avg": float(np.mean(arr)),
        "pct_positive": float(np.mean(arr > 0)),
        "worst": float(np.min(arr)),
        "best": float(np.max(arr)),
    }


def _fmt_signed_pct(value):
    if value is None or not isfinite(value):
        return "—"
    return f"{value * 100:+,.1f}%"


def _fmt_win_rate(value):
    if value is None or not isfinite(value):
        return "—"
    return f"{value * 100:.0f}%"


def backtest_oversold_level(
    history,
    oversold_pct,
    warmup_years=DEFAULT_WARMUP_YEARS,
    episode_gap_days=DEFAULT_EPISODE_GAP_DAYS,
):
    """Backtest buying whenever the stock is at least oversold_pct% below its walk-forward mean."""
    symbol = str((history or {}).get("symbol", ""))
    if (
        not history
        or len(history.get("dates", [])) < 2
        or oversold_pct is None
        or not isfinite(float(oversold_pct))
        or float(oversold_pct) <= 0
    ):
        return {
            "symbol": symbol,
            "oversold_pct": float(oversold_pct) if oversold_pct is not None else 0.0,
            "episode_count": 0,
            "episodes": [],
            "horizons": [],
            "summary": "Enter a positive percentage below the mean trendline to run the backtest.",
        }

    threshold = float(oversold_pct)
    dates, prices, pct_dev = walk_forward_pct_deviations(history)
    n = len(prices)
    min_horizon = HORIZONS[0][1]
    warmup_date = dates[0] + pd.DateOffset(years=warmup_years)
    start_idx = int(np.searchsorted(dates, warmup_date, side="left"))
    stop_idx = max(start_idx, n - min_horizon)

    if start_idx < stop_idx:
        window = pct_dev[start_idx:stop_idx]
        matched = np.flatnonzero(np.isfinite(window) & (window <= -threshold)) + start_idx
        entry_indices = _cluster_episodes(matched, gap_days=episode_gap_days)
    else:
        entry_indices = []

    horizon_rows = []
    for short_label, days, long_label in HORIZONS:
        ep_returns = [
            float(prices[idx + days] / prices[idx] - 1.0)
            for idx in entry_indices
            if idx + days < n
        ]
        ep_stats = _stats(ep_returns)
        if n > days:
            base_returns = prices[days:] / prices[:-days] - 1.0
            base_stats = _stats(base_returns)
        else:
            base_stats = _stats([])
        horizon_rows.append({
            "short_label": short_label,
            "long_label": long_label,
            "days": days,
            "episodes": ep_stats["count"],
            "median": ep_stats["median"],
            "avg": ep_stats["avg"],
            "pct_positive": ep_stats["pct_positive"],
            "worst": ep_stats["worst"],
            "best": ep_stats["best"],
            "baseline_median": base_stats["median"],
        })

    from crypto_assets import format_asset_price
    episode_details = []
    for idx in entry_indices:
        row = {
            "Entry date": dates[idx].date().isoformat(),
            "Entry price": format_asset_price(prices[idx]),
            "Below mean": f"{abs(pct_dev[idx]):.1f}%",
        }
        for short_label, days, _ in HORIZONS:
            if idx + days < n:
                ret = float(prices[idx + days] / prices[idx] - 1.0)
                row[short_label] = _fmt_signed_pct(ret)
            else:
                row[short_label] = "—"
        episode_details.append(row)

    start_year = int(dates[0].year)
    ep_count = len(entry_indices)
    if ep_count == 0:
        summary = (
            f"{symbol} has no historical walk-forward episodes at least "
            f"{threshold:.1f}% below its mean trendline since {start_year}."
        )
    else:
        highlight = next((h for h in horizon_rows if h["short_label"] == "1Y" and h["episodes"] > 0), None)
        if highlight is None:
            highlight = next((h for h in reversed(horizon_rows) if h["episodes"] > 0), None)
        ep_word = "episode" if ep_count == 1 else "episodes"
        if highlight is not None:
            summary = (
                f"Historically, buying {symbol} when it was at least {threshold:.1f}% below its mean "
                f"({ep_count} separate {ep_word} since {start_year}) produced a median "
                f"{highlight['long_label'].lower()} return of {_fmt_signed_pct(highlight['median'])} "
                f"({_fmt_win_rate(highlight['pct_positive'])} profitable), vs. "
                f"{_fmt_signed_pct(highlight['baseline_median'])} on a typical day."
            )
        else:
            summary = f"Found {ep_count} {ep_word} for {symbol} at least {threshold:.1f}% below its mean."

    return {
        "symbol": symbol,
        "oversold_pct": threshold,
        "start_year": start_year,
        "episode_count": ep_count,
        "episodes": episode_details,
        "horizons": horizon_rows,
        "summary": summary,
    }


def render_backtest_readout_html(result, heading):
    """Render the 6-horizon backtest summary and table as crisp HTML."""
    if not isinstance(result, dict):
        return ""
    style = (
        "<style>"
        ".bt-readout-box{margin:0.45rem 0 0.8rem;}"
        ".bt-readout-heading{font-size:0.9rem;font-weight:800;text-transform:uppercase;"
        "letter-spacing:0.04em;color:#1e293b;margin-bottom:0.25rem;}"
        ".bt-readout-summary{font-size:1.02rem;font-weight:600;color:#111;line-height:1.38;"
        "margin-bottom:0.5rem;}"
        ".bt-readout-empty{font-size:0.96rem;color:#64748b;line-height:1.38;}"
        ".bt-table{width:100%;max-width:860px;border-collapse:collapse;font-size:0.92rem;"
        "font-variant-numeric:tabular-nums;background:#fff;border:1px solid #cbd5e1;}"
        ".bt-table th,.bt-table td{padding:0.42rem 0.65rem;border-bottom:1px solid #e2e8f0;"
        "text-align:right;color:#111;}"
        ".bt-table thead th{background:#f1f5f9;font-weight:750;color:#1e293b;}"
        ".bt-table tbody th{text-align:left;font-weight:650;color:#334155;}"
        ".bt-table tr.bt-median td{font-weight:750;}"
        ".bt-table tr.bt-baseline th,.bt-table tr.bt-baseline td{"
        "background:#f8fafc;color:#475569;border-bottom:none;}"
        "</style>"
    )
    summary = escape(str(result.get("summary", "")))
    if not result.get("episode_count"):
        return (
            f"{style}"
            '<section class="bt-readout-box">'
            f'<div class="bt-readout-heading">{escape(heading)}</div>'
            f'<div class="bt-readout-empty">{summary}</div>'
            "</section>"
        )

    horizons = result.get("horizons") or []
    headers = "".join(f"<th>{escape(h['long_label'])}</th>" for h in horizons)
    rows_spec = (
        ("Episodes", "", lambda h: str(h["episodes"])),
        ("Median return", "bt-median", lambda h: _fmt_signed_pct(h["median"])),
        ("Average return", "", lambda h: _fmt_signed_pct(h["avg"])),
        ("% Profitable", "", lambda h: _fmt_win_rate(h["pct_positive"])),
        ("Worst return", "", lambda h: _fmt_signed_pct(h["worst"])),
        ("Best return", "", lambda h: _fmt_signed_pct(h["best"])),
        ("Any-day median", "bt-baseline", lambda h: _fmt_signed_pct(h["baseline_median"])),
    )
    body = []
    for label, css_cls, getter in rows_spec:
        cells = "".join(f"<td>{escape(getter(h))}</td>" for h in horizons)
        cls_attr = f' class="{css_cls}"' if css_cls else ""
        body.append(f"<tr{cls_attr}><th>{escape(label)}</th>{cells}</tr>")

    return (
        f"{style}"
        '<section class="bt-readout-box">'
        f'<div class="bt-readout-heading">{escape(heading)}</div>'
        f'<div class="bt-readout-summary">{summary}</div>'
        f'<table class="bt-table"><thead><tr><th>Holding period</th>{headers}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
        "</section>"
    )


def compute_adf_pvalue(history):
    """Return the ADF p-value for this history using the app's existing residual diagnostics."""
    if not history or len(history.get("dates", [])) < 2:
        return None
    try:
        fit = weighted_fit(history)
        diag = residual_diagnostics(fit["residual"], float(fit["t"][-1]))
        return diag.get("adf_pvalue")
    except Exception:
        return None


def compute_reversion_adjusted_returns(result, adf_pvalue):
    """Compute reversion-adjusted expected returns per horizon."""
    valid_p = adf_pvalue is not None and isfinite(float(adf_pvalue))
    strength = (
        max(0.0, min(1.0, 1.0 - float(adf_pvalue) / 0.5))
        if valid_p else None
    )
    rows = []
    for h in (result or {}).get("horizons") or []:
        n = int(h.get("episodes") or 0)
        baseline = h.get("baseline_median")
        dip = h.get("median")
        if (
            strength is None
            or n <= 0
            or baseline is None or not isfinite(baseline)
            or dip is None or not isfinite(dip)
        ):
            adjusted = None
        else:
            weight = strength * n / (n + 5.0)
            adjusted = float(baseline) + weight * (float(dip) - float(baseline))
        rows.append({
            "short_label": h["short_label"],
            "long_label": h["long_label"],
            "episodes": n,
            "adjusted": adjusted,
        })
    return {
        "adf_pvalue": float(adf_pvalue) if valid_p else None,
        "reversion_strength": strength,
        "horizons": rows,
    }


def render_reversion_adjusted_html(result, adf_pvalue, prices=None):
    """Render the Reversion-Adjusted Expected Return table matching .bt-table styling."""
    if not isinstance(result, dict) or not result.get("episode_count"):
        return ""
    calc = compute_reversion_adjusted_returns(result, adf_pvalue)
    horizons = calc["horizons"]
    if not horizons:
        return ""
    if calc["reversion_strength"] is not None and calc["adf_pvalue"] is not None:
        meta = (
            f"Reversion strength: {calc['reversion_strength']:.2f} "
            f"(from ADF p = {calc['adf_pvalue']:.3f})"
        )
    else:
        meta = "Reversion strength: — (ADF p unavailable)"
    headers = "".join(f"<th>{escape(h['long_label'])}</th>" for h in horizons)
    cells = "".join(
        f"<td>{escape('—' if h['episodes'] == 0 else _fmt_signed_pct(h['adjusted']))}</td>"
        for h in horizons
    )
    risk_rows = ""
    if prices is not None:
        h1y = next((h for h in horizons if h["short_label"] == "1Y"), None)
        adj_1y = h1y["adjusted"] if (h1y and h1y["episodes"] > 0) else None
        risk_rows = render_risk_metrics_rows_html(
            compute_risk_metrics(prices, adj_1y, adf_pvalue=adf_pvalue),
            colspan=len(horizons),
        )
    return (
        "<style>"
        ".bt-adj-box{margin:0.55rem 0 0.85rem;}"
        ".bt-adj-meta{font-size:0.84rem;color:#64748b;margin:0 0 0.35rem;}"
        "</style>"
        '<section class="bt-adj-box">'
        '<div class="bt-readout-heading">Reversion-Adjusted Expected Return</div>'
        f'<div class="bt-adj-meta">{escape(meta)}</div>'
        f'<table class="bt-table"><thead><tr><th>Holding period</th>{headers}</tr></thead>'
        f'<tbody><tr class="bt-median"><th>Adjusted expected return</th>{cells}</tr>{risk_rows}</tbody></table>'
        "</section>"
    )
