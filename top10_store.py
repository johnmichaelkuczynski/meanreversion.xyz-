"""Persistent storage for the Top 10 snapshot and incremental daily-bar price cache."""
from __future__ import annotations

from datetime import date, timedelta
import json
import logging
from pathlib import Path

from db import database_url, get_conn
from stock_chart_api import load_stock_history

LOG = logging.getLogger(__name__)
CACHE_ROOT = Path(__file__).with_name(".cache")
HISTORY_CACHE_DIR = CACHE_ROOT / "top10_history"
LOCAL_SNAPSHOT_PATH = CACHE_ROOT / "top10_snapshot.json"
UNIVERSE_PATH = Path(__file__).with_name("top10_universe.json")


def load_universe():
    """Return (tickers_list, names_dict) from the static top10_universe.json file."""
    data = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    return list(data.get("tickers") or []), dict(data.get("names") or {})


def ensure_top10_table(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS top10_snapshots (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                run_date TEXT NOT NULL,
                payload JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )


def save_top10_snapshot(snapshot: dict):
    """Persist ONLY the Top 10 snapshot to PostgreSQL (when configured) and local cache."""
    items = list(snapshot.get("items") or [])[:10]
    clean = {
        "run_date": str(snapshot["run_date"]),
        "items": items,
    }
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = LOCAL_SNAPSHOT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    tmp.replace(LOCAL_SNAPSHOT_PATH)

    if database_url():
        try:
            with get_conn() as conn:
                ensure_top10_table(conn)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO top10_snapshots (id, run_date, payload, updated_at)
                        VALUES (1, %s, %s::jsonb, NOW())
                        ON CONFLICT (id) DO UPDATE
                        SET run_date = EXCLUDED.run_date,
                            payload = EXCLUDED.payload,
                            updated_at = NOW()
                        """,
                        (clean["run_date"], json.dumps(clean)),
                    )
                conn.commit()
        except Exception as exc:
            LOG.warning("Could not save Top 10 snapshot to DB (%s)", type(exc).__name__)


def load_top10_snapshot():
    """Load the saved Top 10 snapshot without any live computation."""
    if database_url():
        try:
            with get_conn() as conn:
                ensure_top10_table(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT payload FROM top10_snapshots WHERE id = 1")
                    row = cur.fetchone()
                if row and row[0]:
                    payload = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                    if isinstance(payload, dict) and "run_date" in payload:
                        return payload
        except Exception as exc:
            LOG.warning("Could not read Top 10 snapshot from DB (%s)", type(exc).__name__)

    if LOCAL_SNAPSHOT_PATH.exists():
        try:
            payload = json.loads(LOCAL_SNAPSHOT_PATH.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and "run_date" in payload:
                return payload
        except Exception:
            pass
    return None


def _history_cache_path(symbol: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in symbol.upper())
    return HISTORY_CACHE_DIR / f"{safe}.json"


def load_incremental_history(symbol: str, today: date | None = None) -> dict:
    """Load price history from disk cache and fetch only new daily bars after the first run."""
    today = today or date.today()
    HISTORY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _history_cache_path(symbol)

    cached = None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (
                isinstance(data, dict)
                and data.get("symbol") == symbol
                and len(data.get("dates") or []) >= 2
                and len(data["dates"]) == len(data.get("prices") or [])
            ):
                cached = data
        except Exception:
            cached = None

    if cached is None:
        history = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
        _write_cached_history(path, history)
        return history

    last_cached = date.fromisoformat(cached["dates"][-1])
    next_day = last_cached + timedelta(days=1)
    if next_day > today:
        return cached

    try:
        delta = load_stock_history(symbol, start_date=next_day.isoformat(), tiingo_only=True)
        new_dates = delta.get("dates") or []
        new_prices = delta.get("prices") or []
        last_str = cached["dates"][-1]
        appended = False
        for d, p in zip(new_dates, new_prices):
            if d > last_str:
                cached["dates"].append(d)
                cached["prices"].append(float(p))
                last_str = d
                appended = True
        if appended:
            cached["through"] = cached["dates"][-1]
            _write_cached_history(path, cached)
    except Exception:
        # No new completed bar yet (e.g., weekend/holiday) or transient fetch error: keep cached history.
        pass
    return cached


def _write_cached_history(path: Path, history: dict):
    slim = {
        "symbol": history["symbol"],
        "dates": list(history["dates"]),
        "prices": [float(p) for p in history["prices"]],
        "through": history.get("through") or history["dates"][-1],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(slim), encoding="utf-8")
    tmp.replace(path)
