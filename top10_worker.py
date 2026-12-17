"""Nightly Top 10 worker: runs once after market close (~6 PM ET) and saves only the top 10."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
import logging
import math
import time
from zoneinfo import ZoneInfo

from backtesting_engine import backtest_oversold_level, compute_reversion_adjusted_returns
from db import database_url, get_conn
from mean_reversion_channels import fit_channel
from mean_reversion_evidence import analyze_evidence
from mean_reversion_readout import chart_position
from risk_metrics import compute_risk_metrics
from stock_chart_api import load_stock_name
from top10_store import (
    load_incremental_history,
    load_top10_snapshot,
    load_universe,
    save_top10_snapshot,
)

LOG = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
LOCK_ID = 736_853_010
NIGHTLY_HOUR_ET = 18
POLL_SECONDS = 60


def evaluate_ticker_for_top10(symbol: str, known_name: str = "", today: date | None = None):
    """Evaluate one ticker using ONLY existing app functions; return dict if below mean with valid 1Y adjusted return."""
    history = load_incremental_history(symbol, today=today)
    if not history or len(history.get("dates") or []) < 60:
        return None
    last = date.fromisoformat(history["dates"][-1])
    model = fit_channel(history, end_date=last.isoformat())
    _, current_gap, _ = chart_position(history, model, last)
    if current_gap is None or not math.isfinite(float(current_gap)) or float(current_gap) >= 0.0:
        return None

    oversold_pct = round(abs(float(current_gap)), 1)
    if oversold_pct <= 0.0:
        return None

    evidence = analyze_evidence(history)
    adf_pvalue = evidence.get("adf_pvalue")
    bt = backtest_oversold_level(history, oversold_pct)
    if not bt.get("episode_count"):
        return None
    adj = compute_reversion_adjusted_returns(bt, adf_pvalue)
    hmap = {h["short_label"]: h["adjusted"] for h in adj.get("horizons") or []}
    adj_1y = hmap.get("1Y")
    adj_3y = hmap.get("3Y")
    if adj_1y is None or not math.isfinite(float(adj_1y)):
        return None

    name = known_name
    if not name:
        try:
            name = load_stock_name(symbol)
        except Exception:
            name = symbol

    verdict_str = str(evidence.get("verdict") or "—")
    risk = compute_risk_metrics(
        history["prices"],
        float(adj_1y),
        verdict=verdict_str,
        adf_pvalue=adf_pvalue,
    )

    return {
        "ticker": symbol,
        "name": name,
        "pct_below_mean": oversold_pct,
        "verdict": verdict_str,
        "adjusted_1y": float(adj_1y),
        "adjusted_3y": float(adj_3y) if (adj_3y is not None and math.isfinite(float(adj_3y))) else None,
        "volatility_ann": risk["volatility_ann"],
        "sharpe_1y": risk["sharpe_1y"],
        "kelly_fraction": risk["kelly_fraction"],
    }


def run_top10_scan(limit: int | None = None, max_workers: int = 6, run_date_str: str | None = None):
    """Scan the static universe, skip any ticker that errors, and save ONLY the top 10."""
    tickers, names = load_universe()
    if limit is not None:
        tickers = tickers[:limit]
    now_et = datetime.now(ET)
    today_et = now_et.date()
    run_date = run_date_str or today_et.isoformat()

    candidates = []
    errors = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(evaluate_ticker_for_top10, sym, names.get(sym, ""), today_et): sym
            for sym in tickers
        }
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                item = fut.result()
                if item is not None:
                    candidates.append(item)
            except Exception as exc:
                errors += 1
                LOG.debug("Top 10 skipped %s (%s)", sym, type(exc).__name__)

    candidates.sort(key=lambda row: row["adjusted_1y"], reverse=True)
    top10 = []
    for rank, row in enumerate(candidates[:10], start=1):
        top10.append({"rank": rank, **row})

    snapshot = {"run_date": run_date, "items": top10}
    save_top10_snapshot(snapshot)
    print(
        f"Top 10 scan complete for {run_date}: scanned {len(tickers)}, "
        f"eligible {len(candidates)}, skipped_errors {errors}, saved {len(top10)}",
        flush=True,
    )
    return snapshot


def _should_run_nightly(now_et: datetime, saved_run_date: str | None) -> bool:
    if now_et.weekday() >= 5:
        return False
    if now_et.hour < NIGHTLY_HOUR_ET:
        return False
    return saved_run_date != now_et.date().isoformat()


def _acquire_advisory_lock():
    if not database_url():
        return None
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_ID,))
            got = cur.fetchone()
            if got and got[0]:
                return conn
        conn.close()
        return False
    except Exception:
        return None


def serve_forever():
    """Run continuously and execute the Top 10 scan once per weekday after 6 PM ET."""
    lock_conn = _acquire_advisory_lock()
    if lock_conn is False:
        print("Top 10 worker: another instance already holds the advisory lock; exiting.", flush=True)
        return
    try:
        while True:
            now_et = datetime.now(ET)
            snap = load_top10_snapshot()
            saved_date = snap.get("run_date") if isinstance(snap, dict) else None
            if _should_run_nightly(now_et, saved_date):
                try:
                    run_top10_scan()
                except Exception as exc:
                    LOG.exception("Top 10 nightly scan failed: %s", exc)
            time.sleep(POLL_SECONDS)
    finally:
        if lock_conn:
            try:
                lock_conn.close()
            except Exception:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nightly Top 10 oversold backtest scanner.")
    parser.add_argument("--once", action="store_true", help="Run one scan immediately and exit.")
    parser.add_argument("--limit", type=int, default=None, help="Optional max tickers to scan.")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent fetch workers.")
    args = parser.parse_args()
    if args.once:
        run_top10_scan(limit=args.limit, max_workers=args.workers)
    else:
        serve_forever()
