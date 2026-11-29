"""The third page uses the real research engine with instrument isolation."""
import ast
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import tqqq_workspace as clone
from tqqq_workspace.state import InstrumentState, PREFIX, widget_key


def test_all_legacy_features_and_area_research_are_included_and_compile():
    required = {
        "app", "vol_surface", "call_risk_reward", "dislocation", "strategy_builder",
        "backtest_ui", "backtest_engine", "area_lab.ui", "area_lab.jobs",
        "area_lab.channel_report_ui", "diagnostic", "synthetic_user",
        "quality_control", "options_projection_ui", "market_chat",
    }
    assert required <= clone.SOURCES.keys()
    for name in clone.TARGETS:
        clone.compile_clone(name)


def test_third_route_does_not_replace_the_existing_two_pages():
    tree = ast.parse(Path("main.py").read_text())
    pages = [node for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "Page"]
    assert len(pages) == 3
    assert pages[1].args[0].value == "app.py"
    assert pages[2].args[0].value == "tqqq.py"
    assert any(k.arg == "url_path" and k.value.value == "tqqq" for k in pages[2].keywords)


def test_soxl_tqqq_exchange_is_symmetric_including_benchmark_fields():
    text = "SOXL TQQQ soxl tqqq SOXLCustomStocks show_tqqq soxl_dates"
    swapped = clone.exchange_tickers(text)
    assert swapped == "TQQQ SOXL tqqq soxl TQQQCustomStocks show_soxl tqqq_dates"
    assert clone.exchange_tickers(swapped) == text


def test_page_state_and_drawings_cannot_leak_to_soxl():
    native = {"lines": ["SOXL line"], "prob_result": {"symbol": "SOXL"}}
    state = InstrumentState(native)
    state.lines = ["TQQQ line"]
    state["prob_result"] = {"symbol": "TQQQ"}
    state.setdefault("area_lab_session_id", "tqqq-owner")
    assert native["lines"] == ["SOXL line"]
    assert native["prob_result"] == {"symbol": "SOXL"}
    assert state.lines == ["TQQQ line"]
    assert state.to_dict()["area_lab_session_id"] == "tqqq-owner"
    assert native[PREFIX + "lines"] == ["TQQQ line"]
    state.clear()
    assert native == {"lines": ["SOXL line"], "prob_result": {"symbol": "SOXL"}}
    assert widget_key(widget_key("lines")) == widget_key("lines")


def test_auth_billing_tokens_and_environment_configuration_remain_shared():
    for name in ("auth", "billing", "db", "google_oauth", "schwab_token_store",
                 "stripe_webhook", "purchase_store", "database_config"):
        assert name not in clone.SOURCES
        assert clone.private_module(name) == name


def test_independent_market_records_fallback_and_lock():
    store = clone.engine_module("market_state_store")
    worker = clone.engine_module("market_state_worker")
    import market_state_store as soxl_store
    import market_state_worker as soxl_worker
    assert "CREATE TABLE IF NOT EXISTS tqqq_market_state" in store._SCHEMA
    assert "CREATE TABLE IF NOT EXISTS tqqq_market_state" not in soxl_store._SCHEMA
    assert store._DISK_SNAPSHOT != soxl_store._DISK_SNAPSHOT
    assert store._BUNDLED_SNAPSHOT != soxl_store._BUNDLED_SNAPSHOT
    assert worker.LOCK_ID != soxl_worker.LOCK_ID
    with pytest.raises(ValueError, match="another instrument"):
        worker.recompute({"instrument": "SOXL"})


def test_snapshot_is_actual_tqqq_and_cannot_be_used_as_soxl_fallback():
    store = clone.engine_module("market_state_store")
    state = clone.read_bundled_snapshot()
    assert state["instrument"] == "TQQQ"
    assert store._valid_state(state)
    assert len(state["history"]["prices"]) >= 4000
    altered = {**state, "instrument": "SOXL"}
    assert not store._valid_state(altered)
    assert "TQQQ" not in state["overlays"]
    assert "SOXL" in state["overlays"]
    assert state["history"]["prices"] != state["overlays"]["SOXL"]["prices"]


def test_tqqq_quotes_request_tqqq_not_soxl():
    provider = clone.engine_module("tiingo_market_data")
    live = clone.engine_module("live_market_quote")
    live.fetch_live_quote.clear()
    with patch.object(provider, "fetch_quote", return_value={"price": 48.85}) as fetch:
        assert live.fetch_live_quote()["price"] == 48.85
        fetch.assert_called_once_with("TQQQ")
    live.fetch_live_quote.clear()


def test_soxl_quote_is_available_only_as_a_named_comparison():
    quotes = clone.engine_module("benchmark_quotes")
    with patch.object(quotes, "query", return_value=[]), \
            patch("market_state_store.load_state", return_value={
                "quote": {"price": 36.57, "observed_at": "2026-11-27T21:00:00+00:00",
                          "source": "Tiingo", "stale": True}}):
        result = quotes._read_quotes()
    assert result["SOXL"]["price"] == 36.57
    assert result["SOXL"]["stale"] is True
    assert "TQQQ" not in result


def test_same_snapshot_calculations_are_applied_to_the_given_tqqq_prices():
    from top_market_snapshot import compute_market_snapshot
    tqqq = clone.engine_module("top_market_snapshot")
    closes = pd.DataFrame({"Close": np.exp(np.linspace(2, 4, 3000))},
                          index=pd.bdate_range("2014-01-01", periods=3000))
    quote = {"price": 60.0, "prev_close": 55.0, "session": "Regular session"}
    expected = compute_market_snapshot(closes, quote)
    actual = tqqq.compute_market_snapshot(closes, quote)
    for key in ("current_price", "returns", "week_52_high", "week_52_low"):
        assert actual[key] == expected[key]


def test_daily_reading_calculations_are_identical_to_existing_engine():
    from landing_signal import compute_timeframe_readings
    tqqq = clone.engine_module("landing_signal")
    data = pd.DataFrame({"Close": np.exp(np.linspace(1, 3, 3000))},
                        index=pd.bdate_range("2010-01-01", periods=3000))
    expected, closes = compute_timeframe_readings(data)
    actual, actual_closes = tqqq.compute_timeframe_readings(data)
    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_series_equal(actual_closes, closes)


def test_tqqq_validation_has_its_own_training_prices_and_never_inherits_soxl_evidence():
    signal = clone.engine_module("short_term_signal")
    own = json.loads(signal.MANIFEST.read_text())
    original = json.loads(Path("docs/short_term_rule.json").read_text())
    assert own["instrument"] == "TQQQ"
    assert own["training_sha256"] != original["training_sha256"]
    assert own["evaluated"] is True
    assert "Retrospective" in own["evidence_scope"]
    assert "docs/tqqq" in str(signal.MANIFEST)


def test_actual_chart_assets_are_cloned_with_separate_protocol_and_storage_keys():
    before = hashlib.sha256(Path("components/chart_draw/index.html").read_bytes()).hexdigest()
    assets = dict(clone.prepare_components())
    html = (assets["chart_draw"] / "index.html").read_text()
    assert "Interactive TQQQ historical price chart" in html
    assert "TQQQCustomStocks.install" in html
    assert "tqqq:market-update" in html
    assert "tqqq-clear-undo" in html
    assert "SOXLCustomStocks.install" not in html
    assert "soxl_dates: args.soxl_dates" in html
    assert hashlib.sha256(Path("components/chart_draw/index.html").read_bytes()).hexdigest() == before
    diagnostics = (assets["app_diagnostics"] / "index.html").read_text()
    assert "instrument:'TQQQ'" in diagnostics


def test_benchmark_buttons_and_slider_use_matching_tqqq_frontends():
    assets = dict(clone.prepare_components())
    controls = clone.engine_module("benchmark_controls")
    slider = clone.engine_module("price_probability_slider")
    assert controls._directory == assets["benchmark_controls"]
    assert (controls._directory.parent / "chart_draw/benchmark_visibility.js").is_file()
    html = (controls._directory / "index.html").read_text()
    assert "TQQQ Historical Price" in html
    assert "const visibility = TQQQBenchmarkVisibility" in html
    script = (assets["chart_draw"] / "benchmark_visibility.js").read_text()
    assert "['QQQ', 'SOXL'," in script
    assert Path(slider._slider.path) == assets["price_probability_slider"]


def test_existing_hosts_and_contact_addresses_are_not_rebranded():
    text = 'SOXL https://soxlpro.xyz/soxl contact@soxlpro.xyz'
    result = clone._rewrite_text(text, name="seo")
    assert result == 'TQQQ https://soxlpro.xyz/tqqq contact@soxlpro.xyz'


def test_historical_soxl_reports_are_never_loaded_as_tqqq_reports():
    module = clone.engine_module("area_lab.channel_report_ui")
    assert module.REPORT_DIR.is_relative_to(clone.GENERATED)
    original = clone.SOURCES["k_validation_ui"].read_text()
    tree = clone.CloneSource("k_validation_ui", {}).visit(ast.parse(clone.exchange_tickers(original)))
    values = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)]
    assert str(clone.report_directory() / "k_validation") in values


def test_options_and_strategies_use_tqqq_underlying_and_description():
    options = clone.engine_module("options_projection_data")
    constants = repr(options.load_chain.__wrapped__.__code__.co_consts)
    assert "snapshot/options/TQQQ" in constants
    source = clone._rewrite_text(clone.SOURCES["strategy_builder"].read_text(),
                                 name="strategy_builder")
    assert "TQQQ (ProShares UltraPro QQQ)" in source
    assert "Direxion Daily Semiconductor" not in source


def test_complete_page_renders_with_real_tqqq_snapshot_and_keeps_soxl_drawings(monkeypatch):
    from streamlit.testing.v1 import AppTest
    store = clone.engine_module("market_state_store")
    saved = clone.read_bundled_snapshot()
    monkeypatch.setattr(store, "load_state", lambda: saved)
    monkeypatch.setattr(clone.engine_module("live_market_quote"),
                        "fetch_live_quote", lambda: saved["quote"])
    monkeypatch.setattr(clone.engine_module("benchmark_quotes"),
                        "read_quotes", lambda *args: {})
    script = """
import streamlit as st
from tqqq_workspace import render_page
st.session_state["lines"] = ["SOXL drawing retained"]
render_page()
"""
    app = AppTest.from_string(script, default_timeout=45).run()
    assert not app.exception
    labels = {tab.label for tab in app.tabs}
    assert {"📊 Chart & Probabilities", "🌊 Vol Surface", "Call Risk/Reward",
            "⚖️ TQQQ-QQQ Dislocation", "🎯 Strategy Builder", "🔬 Backtest",
            "Area Research", "🩺 Diagnostic", "Options Projection"} <= labels
    assert app.session_state["lines"] == ["SOXL drawing retained"]
    assert app.session_state[PREFIX + "lines"] == []
    chart = next(item for item in app.get("component_instance")
                 if ".chart_draw_" in item.proto.component_name)
    args = json.loads(chart.proto.json_args)
    assert args["prices"][-1] == saved["history"]["prices"][-1]
    assert args["dates"][-1] == saved["history"]["dates"][-1]
