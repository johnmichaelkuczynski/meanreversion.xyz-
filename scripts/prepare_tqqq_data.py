"""Seed only TQQQ's real data, with a separately frozen/evaluated rule.

No billing settings or SOXL market records are modified. Re-running this
command never selects or re-evaluates an already frozen TQQQ rule.
"""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = json.loads(json.dumps(value), parse_constant=lambda _: None)
    path.write_text(json.dumps(clean, allow_nan=False, separators=(",", ":")))


def prepare():
    import pandas as pd
    from stock_chart_api import load_stock_history
    from market_state_store import load_state as original_state
    from tqqq_workspace import DATA, engine_module

    signal = engine_module("short_term_signal")
    worker = engine_module("market_state_worker")
    store = engine_module("market_state_store")
    raw = load_stock_history("TQQQ", start_date="1900-01-01", tiingo_only=True)
    frame = pd.DataFrame({"Close": raw["prices"]}, index=pd.to_datetime(raw["dates"]))
    closes = frame.Close

    if signal.MANIFEST.exists():
        manifest = json.loads(signal.MANIFEST.read_text())
        if manifest.get("instrument") != "TQQQ":
            raise ValueError("Refusing another instrument's validation manifest.")
    else:
        # Persist the training-only choice before inspecting held-out outcomes.
        manifest = signal.freeze_training(closes.loc[:signal.TRAIN_END])
        manifest["instrument"] = "TQQQ"
        manifest["evidence_scope"] = "Retrospective TQQQ study, not a prospective live trial."
        write_json(signal.MANIFEST, manifest)
        manifest = json.loads(signal.MANIFEST.read_text())
    if not manifest.get("evaluated"):
        manifest = signal.evaluate_frozen(closes, manifest)
        manifest["data_end"] = str(closes.index[-1].date())
        write_json(signal.MANIFEST, manifest)

    # Reuse actual histories only for unchanged comparison tickers. The SOXL
    # primary is permitted solely as the explicitly labelled SOXL comparison.
    baseline = original_state() or {}
    overlays = deepcopy(baseline.get("overlays", {}))
    overlays.pop("TQQQ", None)
    if baseline.get("history"):
        overlays["SOXL"] = baseline["history"]
    original_download, original_feed = worker.download_history, worker.refresh_feed
    mapping = {"^VIX": "VIX", "^SOX": "SOX", "BTC-USD": "BTC"}

    def available_history(symbol):
        if symbol == "TQQQ":
            return frame
        history = overlays.get(mapping.get(symbol, symbol))
        if history:
            return pd.DataFrame({"Close": history["prices"]},
                                index=pd.to_datetime(history["dates"]))
        return original_download(symbol)

    def pending_intraday():
        raise worker.ProviderUnavailable("The independent TQQQ intraday worker has not refreshed yet.")

    worker.download_history, worker.refresh_feed = available_history, pending_intraday
    try:
        state = worker.recompute()
    finally:
        worker.download_history, worker.refresh_feed = original_download, original_feed
    if state is None or state.get("instrument") != "TQQQ":
        raise RuntimeError("No usable TQQQ snapshot; no other market state was replaced.")
    state["status"]["source"] = "TQQQ primary from Tiingo; saved comparison histories"
    state["seeded_at"] = datetime.now(timezone.utc).isoformat()
    store.ensure_schema()
    store.save_state(state)
    DATA.mkdir(parents=True, exist_ok=True)
    with gzip.open(DATA / "last_known_market_state.json.gz", "wt", compresslevel=9) as bundled:
        json.dump(state, bundled, allow_nan=False, separators=(",", ":"))
    print(json.dumps({
        "instrument": "TQQQ", "daily_closes": len(state["history"]["prices"]),
        "last_date": state["history"]["dates"][-1],
        "last_close": state["history"]["prices"][-1],
        "quote_price": (state.get("quote") or {}).get("price"),
        "rule_evaluated": manifest.get("evaluated"),
        "rule_passed": manifest.get("passed"),
        "comparison_tickers": sorted(state["overlays"]),
        "soxl_records_modified": False,
    }))


if __name__ == "__main__":
    prepare()
