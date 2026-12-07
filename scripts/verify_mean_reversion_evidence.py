"""Fetch the requested Tiingo histories and export reproducible acceptance results."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mean_reversion_evidence import analyze_evidence
from stock_chart_api import load_stock_history


def json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return "infinite" if value > 0 else None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def main():
    output = Path("generated-artifacts/mean-reversion-evidence")
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for symbol in ("TSLA", "PLTR", "SOXL", "UVXY", "UP"):
        try:
            history = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
            evidence = analyze_evidence(history)
            digest = hashlib.sha256(json.dumps(
                {"dates": history["dates"], "prices": history["prices"]},
                separators=(",", ":"), allow_nan=False,
            ).encode()).hexdigest()
            result = {
                "symbol": symbol, "source": history.get("source"),
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "adjusted_history_sha256": digest, "evidence": evidence,
            }
            # Keep the exact public-price input for reproduction, not only a hash.
            (output / f"{symbol.lower()}-tiingo-history.json").write_text(
                json.dumps(history, allow_nan=False), encoding="utf-8",
            )
            print(json.dumps(json_safe({
                "symbol": symbol, "source": result["source"], "first_date": evidence["first_date"],
                "last_date": evidence["last_date"], "slope_log_per_year": evidence["slope"],
                "growth_pct_per_year": math.expm1(evidence["slope"])*100,
                "pull": evidence["pull_strength"], "phi": evidence["phi"],
                "half_life_days": evidence["half_life_days"], "adf_statistic": evidence["adf_statistic"],
                "adf_pvalue": evidence["adf_pvalue"], "adf_lags": evidence["adf_lags"],
                "crossings_per_year": evidence["crossings_per_year"],
                "verdict": evidence["verdict"], "counts": evidence["counts_note"],
                "walk_forward": evidence["walk_forward"]["rows"],
            }), allow_nan=False), flush=True)
        except Exception as exc:
            # Provider exceptions must not print request headers or credentials.
            result = {"symbol": symbol, "error": type(exc).__name__}
            print(json.dumps(result), flush=True)
        results.append(result)
    (output / "acceptance-results.json").write_text(
        json.dumps(json_safe(results), indent=2, allow_nan=False), encoding="utf-8",
    )
    with (output / "acceptance-summary.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["ticker", "source", "first_date", "last_date", "observations",
                  "annual_trend_pct", "verdict", "pull", "phi", "half_life_days",
                  "adf_statistic", "adf_pvalue", "adf_lags",
                  "crossings_per_year", "horizon", "signals", "hit_rate",
                  "median_return", "reversion_success_252", "reversion_signals_252",
                  "buy_signal_dates"]
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        for result in results:
            evidence = result.get("evidence")
            if not evidence:
                writer.writerow({"ticker": result["symbol"], "verdict": result["error"]})
                continue
            for row in evidence["walk_forward"]["rows"]:
                writer.writerow(json_safe({
                    "ticker": result["symbol"], "source": result["source"],
                    "first_date": evidence["first_date"], "last_date": evidence["last_date"],
                    "observations": evidence["observations"],
                    "annual_trend_pct": math.expm1(evidence["slope"])*100,
                    "verdict": evidence["verdict"],
                    "pull": evidence["pull_strength"], "phi": evidence["phi"],
                    "half_life_days": evidence["half_life_days"],
                    "adf_statistic": evidence["adf_statistic"], "adf_lags": evidence["adf_lags"],
                    "adf_pvalue": evidence["adf_pvalue"],
                    "crossings_per_year": evidence["crossings_per_year"],
                    "horizon": row["horizon"], "signals": row["signals"],
                    "hit_rate": row["hit_rate"], "median_return": row["median_return"],
                    "reversion_success_252": row["reversion_success"],
                    "reversion_signals_252": row["reversion_signals"],
                    "buy_signal_dates": "; ".join(
                        signal["date"] for signal in evidence["walk_forward"]["signals"]
                    ),
                }))
    return 1 if any("error" in result for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
