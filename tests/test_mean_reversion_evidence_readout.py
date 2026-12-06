import json

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture(autouse=True)
def no_live_quote(monkeypatch):
    import mean_reversion_readout
    monkeypatch.setattr(mean_reversion_readout, "_current_quote", lambda symbol: None)


def readout(evidence, n=1800):
    script = """
import json
import numpy as np
import pandas as pd
from datetime import date
import mean_reversion_readout as readout
from mean_reversion_winner import analyze_winner
from mean_reversion_channels import fit_channel
n = N_CLOSES
dates = pd.bdate_range("2010-01-01", periods=n)
history = {"symbol":"TEST", "dates":dates.strftime("%Y-%m-%d").tolist(),
 "prices":np.exp(4+.002*np.arange(n)+.1*np.sin(np.arange(n)/10)).tolist()}
analysis = analyze_winner(history)
analysis["mean_reversion_evidence"] = json.loads(EVIDENCE_JSON)
scores = {"steel":45.6, "paper":12.3}
readout.render_stock_readout(history, "Test company", analysis, scores,
                            fit_channel(history, date(2029,1,1)))
readout.render_score_details(analysis, scores, "test_score_style", history)
"""
    script = script.replace("N_CLOSES", str(n)).replace("EVIDENCE_JSON", repr(json.dumps(evidence)))
    app = AppTest.from_string(script, default_timeout=20).run()
    assert not app.exception
    facts = next(item.value for item in app.markdown if '<section class="mr-priority-readout"' in item.value)
    return app, facts


def payload():
    return {
        "phi": .98, "half_life_days": 34.3, "adf_statistic": -3.42,
        "adf_pvalue": .02, "adf_lags": 2, "crossings": 25,
        "crossings_per_year": 3.2, "years": 7, "observations": 1800,
        "pull_strength": "STRONG", "verdict": "WINNER",
        "counts_note": "10 completed BUY outcomes", "position_note": "", "error": None,
        "walk_forward": {
            "complete_signals": 10, "evaluated_126": 10, "monthly_readings": 50,
            "reversion_success": .5,
            "rows": [{"horizon": h, "signals": 10, "hit_rate": .8,
                      "median_return": .05, "reversion_success": .5}
                     for h in (21, 63, 126, 252)],
        },
    }


def test_new_evidence_populates_stats_and_the_expander_without_changing_hands():
    app, facts = readout(payload())
    assert "Pull: STRONG — half-life 34.3 days, ADF p = 0.02, crossings 3.2/yr" in facts
    assert "Verdict: WINNER" in facts
    assert "Steel hands: 45.6 / 100" in facts
    assert "Paper hands: 12.3 / 100" in facts
    assert any(item.label == "Mean reversion evidence" for item in app.expander)
    table = app.dataframe[0].value
    assert len(table) == 4
    assert table.iloc[2]["Horizon"] == "126 days"
    assert table.iloc[2]["Hit rate"] == "80.0%"
    assert table.iloc[2]["Reversion success"] == "50.0%"
    assert "AR(1) phi: 0.98" in "\n".join(item.value for item in app.markdown)
    assert not any("Pull = 1 /" in item.value for item in app.markdown)


def test_insufficient_signal_counts_and_descriptive_note_are_visible():
    data = payload()
    data.update(verdict="INSUFFICIENT DATA", pull_strength="WEAK",
                counts_note="0 completed 126-day outcomes (minimum 10)",
                position_note="line is descriptive only — no demonstrated pull")
    data["walk_forward"]["evaluated_126"] = 0
    app, facts = readout(data)
    assert "Verdict: INSUFFICIENT DATA" in facts
    assert "0/10 evaluated BUY signals" in facts
    assert "line is descriptive only — no demonstrated pull" in facts
    assert "Pull: WEAK" in facts
    assert "Steel hands: 45.6 / 100" in facts


def test_evidence_is_not_hidden_behind_the_legacy_five_year_gate():
    data = payload()
    data.update(verdict="INSUFFICIENT DATA", years=1.5, observations=400,
                pull_strength="WEAK", half_life_days=None, adf_pvalue=None,
                error="Too little residual variation for ADF diagnostics.")
    app, facts = readout(data, n=400)
    assert "Verdict: INSUFFICIENT DATA" in facts
    assert "Pull: WEAK" in facts
    assert "ADF p = Unavailable" in facts
    assert any(item.label == "Mean reversion evidence" for item in app.expander)
    assert app.warning


def test_failed_evidence_does_not_fall_back_to_the_legacy_winner_or_decimal_pull():
    app, facts = readout(None)
    assert "Verdict: UNAVAILABLE" in facts
    assert "Pull: Unavailable" in facts
    assert "Verdict: WINNER" not in facts
