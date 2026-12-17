"""Shared Volatility (ann.), Sharpe (1Y), and Kelly fraction helper across all tabs."""
from __future__ import annotations

from datetime import date
from html import escape
import math

import numpy as np

RISK_FREE = 0.04


def annualized_log_volatility(prices) -> float | None:
    """Return stdev(daily log returns over full history) * sqrt(252)."""
    arr = np.asarray(prices if prices is not None else [], dtype=float)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if len(arr) < 3:
        return None
    log_returns = np.diff(np.log(arr))
    vol = float(np.std(log_returns, ddof=1) * math.sqrt(252.0))
    return vol if (math.isfinite(vol) and vol > 0) else None


def is_non_reverting(verdict: str | None = None, adf_pvalue: float | None = None) -> bool:
    """Return True when verdict is TRENDING, NOT MEAN-REVERTING or ADF p >= 0.05."""
    if str(verdict or "").strip().upper() == "TRENDING, NOT MEAN-REVERTING":
        return True
    if (
        adf_pvalue is not None
        and isinstance(adf_pvalue, (int, float))
        and math.isfinite(float(adf_pvalue))
        and float(adf_pvalue) >= 0.05
    ):
        return True
    return False


def compute_risk_metrics(
    prices,
    adjusted_1y: float | None,
    *,
    verdict: str | None = None,
    adf_pvalue: float | None = None,
) -> dict:
    """Compute Volatility (ann.), Sharpe (1Y), and Kelly fraction."""
    vol = annualized_log_volatility(prices)
    valid_adj = (
        adjusted_1y is not None
        and isinstance(adjusted_1y, (int, float))
        and math.isfinite(float(adjusted_1y))
    )
    if vol is not None and valid_adj and not is_non_reverting(verdict=verdict, adf_pvalue=adf_pvalue):
        excess = float(adjusted_1y) - RISK_FREE
        sharpe = excess / vol
        kelly = excess / (vol ** 2)
    else:
        sharpe = None
        kelly = None
    return {
        "volatility_ann": vol,
        "sharpe_1y": sharpe,
        "kelly_fraction": kelly,
    }


def format_volatility(vol: float | None) -> str:
    if vol is None or not math.isfinite(float(vol)):
        return "—"
    return f"{float(vol) * 100:.1f}%"


def format_sharpe(sharpe: float | None) -> str:
    if sharpe is None or not math.isfinite(float(sharpe)):
        return "—"
    return f"{float(sharpe):.2f}"


def format_kelly(kelly: float | None) -> str:
    if kelly is None or not math.isfinite(float(kelly)):
        return "—"
    return f"{float(kelly) * 100:.1f}%"


def render_risk_metrics_rows_html(metrics: dict, colspan: int = 1) -> str:
    """Render the 3 risk-metric rows for embedding directly beneath an adjusted-return table."""
    span = f' colspan="{int(colspan)}"' if colspan > 1 else ""
    vol_txt = escape(format_volatility(metrics.get("volatility_ann")))
    sharpe_txt = escape(format_sharpe(metrics.get("sharpe_1y")))
    kelly_txt = escape(format_kelly(metrics.get("kelly_fraction")))
    return (
        f'<tr><th>Volatility (ann.)</th><td{span}>{vol_txt}</td></tr>'
        f'<tr><th>Sharpe (1Y)</th><td{span}>{sharpe_txt}</td></tr>'
        f'<tr><th>Kelly fraction</th><td{span}>{kelly_txt}</td></tr>'
    )


def render_risk_metrics_table_html(metrics: dict) -> str:
    """Render a compact 3-row risk-metrics table matching .bt-table styling."""
    return (
        "<style>"
        ".rm-table{width:100%;max-width:460px;border-collapse:collapse;font-size:0.92rem;"
        "font-variant-numeric:tabular-nums;background:#fff;border:1px solid #cbd5e1;margin:0.45rem 0 0.85rem;}"
        ".rm-table th,.rm-table td{padding:0.42rem 0.65rem;border-bottom:1px solid #e2e8f0;color:#111;}"
        ".rm-table tbody th{text-align:left;font-weight:650;color:#334155;}"
        ".rm-table tbody td{text-align:right;font-weight:750;}"
        ".rm-table tbody tr:last-child th,.rm-table tbody tr:last-child td{border-bottom:none;}"
        "</style>"
        '<table class="rm-table"><tbody>'
        f"{render_risk_metrics_rows_html(metrics, colspan=1)}"
        "</tbody></table>"
    )


def compute_history_risk_metrics(
    history: dict,
    model: dict | None = None,
    adf_pvalue: float | None = None,
    verdict: str | None = None,
) -> dict:
    """Compute Volatility (ann.), Sharpe (1Y), and Kelly fraction for a ticker's history.

    Uses current-deviation Reversion-Adjusted Expected Return 1Y when the ticker is below its
    mean; otherwise Sharpe and Kelly are None ('—') while Volatility is still computed.
    """
    prices = (history or {}).get("prices") or []
    dates = (history or {}).get("dates") or []
    if len(prices) < 3 or len(dates) != len(prices):
        return compute_risk_metrics(prices, None, verdict=verdict, adf_pvalue=adf_pvalue)

    from backtesting_engine import (
        backtest_oversold_level,
        compute_adf_pvalue,
        compute_reversion_adjusted_returns,
    )
    from mean_reversion_channels import fit_channel
    from mean_reversion_readout import chart_position

    last = date.fromisoformat(dates[-1])
    ch = model if (isinstance(model, dict) and model.get("has_mean")) else fit_channel(history, end_date=last.isoformat())
    _, current_gap, _ = chart_position(history, ch, last)
    adj_1y = None
    p_val = adf_pvalue
    if current_gap is not None and math.isfinite(float(current_gap)) and float(current_gap) < 0.0:
        oversold_pct = round(abs(float(current_gap)), 1)
        if oversold_pct > 0.0:
            p_val = adf_pvalue if adf_pvalue is not None else compute_adf_pvalue(history)
            bt = backtest_oversold_level(history, oversold_pct)
            if bt.get("episode_count"):
                adj = compute_reversion_adjusted_returns(bt, p_val)
                h1y = next((h for h in adj.get("horizons") or [] if h["short_label"] == "1Y"), None)
                if h1y is not None:
                    adj_1y = h1y.get("adjusted")
    return compute_risk_metrics(prices, adj_1y, verdict=verdict, adf_pvalue=p_val)
