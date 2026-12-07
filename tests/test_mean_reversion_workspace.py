"""Chart-first layout and immediate removal without market requests in tests."""
import ast
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture(autouse=True)
def no_live_quote_requests(monkeypatch):
    import mean_reversion_readout
    monkeypatch.setattr(mean_reversion_readout, "_current_quote", lambda symbol: None)


SCRIPT = """
import mean_reversion_workspace as workspace
import pandas as pd
import numpy as np
def fixture_history(symbol):
    if symbol == "BAD":
        raise ValueError("No daily price history was found for BAD.")
    dates = pd.bdate_range(end="2026-11-18", periods=3024)
    values = np.exp(4 + .002*np.arange(3024) + .1*np.sin(np.arange(3024)/10))
    if symbol == "AAPL":
        values *= 2
    elif symbol == "MSFT":
        values *= 3
    elif symbol == "VWAV":
        dates, values = dates[-342:], values[-342:]/5
    return {"symbol": symbol, "dates": dates.strftime("%Y-%m-%d").tolist(),
            "prices": values.tolist(), "through": "2026-11-18", "source": "test fixture"}
workspace._cached_stock_history = fixture_history
workspace._cached_company_name = lambda s: {"AAPL": "Apple Inc.", "MSFT": "Microsoft Corporation"}.get(s, s + " security")
workspace._cached_reference_analyses = lambda: ({s: workspace.analyze_winner(fixture_history(s)) for s in workspace.CONFIG["reference_symbols"]}, [])
workspace.render_mean_reversion_workspace()
"""


def chart(app):
    figure = chart_args(app)["figure"]
    figure["data"] = [t for t in figure["data"]
                      if t["name"] not in ("Buy-zone plot floor", "Below buy zone")]
    return figure


def chart_args(app):
    component = next(item for item in app.get("component_instance")
                     if item.proto.component_name.endswith("mean_reversion_channel_panel"))
    return json.loads(component.proto.json_args)


def top_facts(app):
    """The selected stock has one prominent, semantic, live readout."""
    return next(m.value for m in app.markdown
                if '<section class="mr-priority-readout"' in m.value)


def test_mean_reversion_and_soxl_have_separate_pages():
    tree = ast.parse(Path("main.py").read_text())
    pages = [node for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == "Page"]
    assert len(pages) == 3
    assert pages[0].args[0].id == "render_mean_reversion_workspace"
    assert any(kw.arg == "default" and kw.value.value is True for kw in pages[0].keywords)
    assert pages[1].args[0].value == "app.py"
    assert any(kw.arg == "url_path" and kw.value.value == "soxl" for kw in pages[1].keywords)
    assert pages[2].args[0].value == "tqqq.py"
    assert any(kw.arg == "url_path" and kw.value.value == "tqqq" for kw in pages[2].keywords)
    assert "render_mean_reversion_workspace" not in Path("app.py").read_text()
    assert 'with_name("main.py")' in Path("streamlit_backend.py").read_text()


def test_start_date_refits_soxx_chart_readout_and_future_panel_and_restores_all_history():
    from datetime import date
    from mean_reversion_history import START_DATE
    from mean_reversion_channels import fit_channel
    script = SCRIPT.replace("3024", "4200")
    app = AppTest.from_string(script, default_timeout=20).run()
    app.text_input("mr_workspace_top_primary_input").set_value("SOXX").run()
    assert not app.exception
    original = chart(app)
    full = app.session_state["mr_workspace_primary"]
    assert full["dates"][0] < "2015-01-01"
    app.date_input(START_DATE).set_value(date(2015, 1, 1)).run()
    assert not app.exception
    selected = chart_args(app)
    from mean_reversion_history import history_from_start
    expected_history = history_from_start(full, date(2015, 1, 1))
    plotted = next(t for t in selected["figure"]["data"] if t["name"] == "SOXX · actual")
    assert plotted["x"] == expected_history["dates"]
    assert plotted["y"] == expected_history["prices"]
    assert any("Analyzing SOXX from 2015-01-01" in c.value for c in app.caption)
    assert any(f"({len(expected_history['dates'])} observations)" in m.value for m in app.markdown)
    expected_model = fit_channel(expected_history, app.date_input("mr_workspace_projection_date").value)
    mean_trace = next(t for t in selected["figure"]["data"] if t["name"] == "Mean trend")
    assert mean_trace["y"] == pytest.approx(expected_model["lines"]["median"])
    assert f"Annualized slope: {expected_model['slope_pct']:+.2f}% per year" in top_facts(app)
    future_actual = next(t for t in selected["future_figure"]["data"] if t["name"] == "SOXX · actual")
    assert future_actual["x"] == expected_history["dates"]
    assert app.session_state["mr_workspace_primary"] == full
    app.button("mr_extend_twenty_years").click().run()
    assert chart(app)["data"][0]["x"] == expected_history["dates"]
    app.button("mr_workspace_use_full_history").click().run()
    assert not app.exception
    assert app.date_input(START_DATE).value == date.fromisoformat(full["dates"][0])
    assert chart(app)["data"][0] == original["data"][0]


def test_start_date_is_safe_for_short_windows_and_switching_stocks():
    from datetime import date
    from mean_reversion_history import START_DATE
    app = AppTest.from_string(SCRIPT, default_timeout=20).run()
    full = app.session_state["mr_workspace_primary"]
    recent_start = date.fromisoformat(full["dates"][-100])
    app.date_input(START_DATE).set_value(recent_start).run()
    assert not app.exception
    assert len(chart(app)["data"][0]["x"]) == 100
    assert "Insufficient" in top_facts(app) or "Unavailable" in top_facts(app)
    app.text_input("mr_workspace_top_primary_input").set_value("VWAV").run()
    assert not app.exception
    short = app.session_state["mr_workspace_primary"]
    assert app.date_input(START_DATE).value == date.fromisoformat(short["dates"][0])
    assert len(chart(app)["data"][0]["x"]) == 342
    assert "TICKER: VWAV" in top_facts(app)


def test_soxl_and_three_lines_load_without_input():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    assert not app.exception
    assert not app.title
    assert "TICKER: SOXL" in top_facts(app)
    assert "Company: SOXL security" in top_facts(app)
    assert "Verdict: TRENDING, NOT MEAN-REVERTING" in top_facts(app)
    assert len(app.get("component_instance")) == 1
    assert len(app.metric) == 8
    figure = chart(app)
    assert len(figure["data"]) == 4
    assert figure["data"][0]["name"] == "SOXL · actual"
    assert [trace["name"] for trace in figure["data"][1:]] == [
        "Upper trend", "Mean trend", "Lower trend"]
    assert figure["layout"]["height"] >= 500
    assert " / 100" in next(m for m in app.metric if m.label == "Steel hands score · 0–100").value
    assert all(label.startswith("$") for label in figure["layout"]["yaxis"]["ticktext"])
    app.radio[0].set_value("Paper hands").run()
    assert next(m for m in app.metric if m.label == "Paper hands score · 0–100")
    source = Path("mean_reversion_workspace.py").read_text()
    assert source.index('key="mr_replace_primary_top_form"') < source.index("render_channel_chart(")
    assert source.index("render_channel_chart(") < source.index('key="mr_replace_primary_form"')


def test_replacement_comparisons_and_removal_are_separate():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    previous_prices = chart(app)["data"][0]["y"]
    app.text_input(key="mr_workspace_top_primary_input").input("AAPL")
    next(b for b in app.button if b.label == "Replace primary").click().run()
    assert not app.exception
    data = chart(app)["data"]
    assert len(data) == 4
    assert data[0]["name"] == "AAPL · actual"
    assert "TICKER: AAPL" in top_facts(app)
    assert "Company: Apple Inc." in top_facts(app)
    assert data[0]["y"] != previous_prices
    assert not any("SOXL" in trace["name"] for trace in data)
    for symbol in ["MSFT", "KO", "SPY"]:
        app.text_input("mr_workspace_compare_input").input(symbol)
        next(b for b in app.button if b.label == "Add comparison").click().run()
    assert len(chart(app)["data"]) == 7
    assert "TICKER: AAPL" in top_facts(app)
    next(b for b in app.button if b.label == "Remove KO").click().run()
    assert len(chart(app)["data"]) == 6
    next(b for b in app.button if b.label == "Remove last added").click().run()
    data = chart(app)["data"]
    assert len(data) == 5 and data[-1]["name"] == "MSFT · normalized"
    next(b for b in app.button if b.label == "Remove all comparisons").click().run()
    assert len(chart(app)["data"]) == 4
    next(b for b in app.button if b.label == "Remove chart").click().run()
    assert not any('<section class="mr-priority-readout"' in m.value
                   for m in app.markdown)
    assert not chart_args(app)["figure"]["data"]
    app.run()
    assert not chart_args(app)["figure"]["data"]
    assert not app.exception


def test_company_lookup_keeps_chart_until_result_selected(monkeypatch):
    monkeypatch.setattr("stock_ticker_lookup.search_stock_tickers", lambda query: [
        {"symbol": "DIS", "name": "Walt Disney Co (The)"},
    ])
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    app.text_input(key="mr_ticker_lookup_query").input("Disney")
    next(button for button in app.button if button.label == "Look up").click().run()
    assert not app.exception
    assert "TICKER: SOXL" in top_facts(app)
    assert chart(app)["data"][0]["name"] == "SOXL · actual"
    next(button for button in app.button if button.label.startswith("DIS —")).click().run()
    assert not app.exception
    assert "TICKER: DIS" in top_facts(app)
    assert chart(app)["data"][0]["name"] == "DIS · actual"
    assert app.text_input(key="mr_workspace_top_primary_input").value == "DIS"
    assert not any(button.label.startswith("DIS —") for button in app.button)


def test_bad_replacement_keeps_last_good_chart():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    app.text_input(key="mr_workspace_top_primary_input").input("BAD")
    next(b for b in app.button if b.label == "Replace primary").click().run()
    assert not app.exception
    assert app.error
    assert chart(app)["data"][0]["name"] == "SOXL · actual"
    feedback = next(m.value for m in app.markdown if "mr-input-feedback" in m.value)
    assert "Could not load BAD. Still showing SOXL." in feedback


def test_both_ticker_forms_replace_the_same_chart():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    assert len([b for b in app.button if b.label == "Replace primary"]) == 2
    for input_key, symbol, button_index in [
        ("mr_workspace_top_primary_input", "TQQQ", 0),
        ("mr_workspace_primary_input", "MSFT", 1),
    ]:
        app.text_input(input_key).input(symbol)
        [b for b in app.button if b.label == "Replace primary"][button_index].click().run()
        assert not app.exception
        assert chart(app)["data"][0]["name"] == f"{symbol} · actual"
        assert f"TICKER: {symbol}" in top_facts(app)
        assert app.text_input(input_key).value == symbol
        assert len(chart(app)["data"]) == 4


def test_committing_either_ticker_field_applies_without_a_submit_click():
    app = AppTest.from_string(SCRIPT, default_timeout=45).run()
    for key, symbol in [
        ("mr_workspace_top_primary_input", "AAPL"),
        ("mr_workspace_primary_input", "MSFT"),
    ]:
        app.text_input(key).input(symbol).run()
        assert not app.exception
        assert chart(app)["data"][0]["name"] == f"{symbol} · actual"
        assert f"TICKER: {symbol}" in top_facts(app)
        assert app.text_input(key).value == symbol
        # Clicking after the Enter/blur commit is safe and does not erase input.
        button = "mr_replace_primary_top" if key.endswith("top_primary_input") else "mr_replace_primary_bottom"
        app.button(button).click().run()
        assert not app.exception
        assert chart(app)["data"][0]["name"] == f"{symbol} · actual"
        assert not any("Could not load" in m.value for m in app.markdown)


def test_failed_initial_load_retries_and_recovers_existing_blank_sessions():
    flaky = SCRIPT.replace(
        "workspace.render_mean_reversion_workspace()",
        """
original_load = workspace._load_history
def load_with_one_failure(symbol):
    attempts = workspace.st.session_state.get("load_attempts", 0) + 1
    workspace.st.session_state["load_attempts"] = attempts
    if attempts == 1:
        raise RuntimeError("Temporary provider failure")
    return original_load(symbol)
workspace._load_history = load_with_one_failure
workspace.render_mean_reversion_workspace()
workspace._load_history = original_load
""",
    )
    app = AppTest.from_string(flaky, default_timeout=15).run()
    assert not app.exception
    assert not chart(app)["data"]
    assert app.session_state["mr_workspace_auto_initialized"] is False
    # Simulate the stale initialized flag retained by the previous version.
    app.session_state["mr_workspace_auto_initialized"] = True
    app.run()
    assert not app.exception
    assert chart(app)["data"][0]["name"] == "SOXL · actual"
    assert len(chart(app)["data"]) == 4
    assert not app.error


def test_removed_chart_can_restore_the_soxl_example():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    next(b for b in app.button if b.label == "Remove chart").click().run()
    assert not chart(app)["data"]
    next(b for b in app.button if b.label == "Show SOXL example").click().run()
    assert not app.exception
    assert chart(app)["data"][0]["name"] == "SOXL · actual"
    assert len(chart(app)["data"]) == 4
    assert next(m for m in app.metric if m.label == "Steel hands score · 0–100")


def test_date_changes_all_targets_and_hover_uses_each_hovered_date():
    from datetime import date
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    prior = [metric.value for metric in app.metric if metric.label == "Target stock price"]
    app.date_input("mr_workspace_projection_date").set_value(date(2028, 11, 18)).run()
    assert not app.exception
    assert prior != [metric.value for metric in app.metric if metric.label == "Target stock price"]
    figure = chart(app)
    trend = figure["data"][1]
    assert trend["x"][-1] == "2028-11-18"
    assert trend["customdata"][-1][0] == "2028-11-18"
    assert trend["customdata"][-1][1] != trend["customdata"][-2][1]


def test_reference_outage_keeps_chart_and_pull_but_never_invents_normalized_scores():
    broken = SCRIPT.replace(
        "workspace.render_mean_reversion_workspace()",
        "workspace._cached_reference_analyses = lambda: ({}, ['QQQ'])\n"
        "workspace.render_mean_reversion_workspace()",
    )
    app = AppTest.from_string(broken, default_timeout=15).run()
    assert not app.exception
    assert next(m for m in app.metric if m.label == "Steel hands score · 0–100").value == "Unavailable"
    assert "Pull: WEAK" in top_facts(app)
    assert "Annualized slope: +" in top_facts(app)
    assert len(chart(app)["data"]) == 4


def test_top_readout_has_identity_individual_facts_scores_and_selected_date():
    from datetime import date
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    app.text_input("mr_workspace_top_primary_input").input("APPL")
    next(b for b in app.button if b.label == "Replace primary").click().run()
    assert not app.exception
    assert "TICKER: AAPL" in top_facts(app)
    assert "Company: Apple Inc." in top_facts(app)
    assert app.text_input(key="mr_workspace_top_primary_input").label == "Enter stock ticker"
    facts = top_facts(app)
    assert "Pull: WEAK" in facts
    assert "Steel hands: " in facts and "Paper hands: " in facts
    assert "Mean-reverting: YES" not in facts
    assert "Mean trend: UP" in facts
    assert "Annualized slope: +" in facts
    assert "Position: 2026-11-18:" in facts
    assert "color: #111" in facts
    assert "font-size: clamp(" in facts
    assert facts.index("TICKER:") < facts.index("Verdict:") < facts.index("Pull:")
    assert any("Steel hands score:" in caption.value for caption in app.caption)
    app.date_input("mr_workspace_position_date").set_value(date(2025, 11, 15)).run()
    assert not app.exception
    assert "Position: 2025-11-14:" in top_facts(app)
    assert "TICKER: AAPL" in top_facts(app)


def test_nonwinner_verdict_is_the_first_page_fact_and_tracks_replacement():
    script = SCRIPT.replace(
        'values = np.exp(4 + .002*np.arange(3024) + .1*np.sin(np.arange(3024)/10))',
        'values = np.full(3024, 100.) if symbol == "KO" else np.exp(4 + .002*np.arange(3024) + .1*np.sin(np.arange(3024)/10))',
    )
    app = AppTest.from_string(script, default_timeout=15).run()
    assert "Verdict: TRENDING, NOT MEAN-REVERTING" in top_facts(app)
    assert "TICKER: SOXL" in top_facts(app)
    app.text_input("mr_workspace_top_primary_input").input("KO")
    next(b for b in app.button if b.label == "Replace primary").click().run()
    assert not app.exception
    assert "Verdict: LOSER" in top_facts(app)
    assert "TICKER: KO" in top_facts(app)
    assert "SOXL" not in top_facts(app)
    assert "Pull: WEAK" in top_facts(app)
    assert "Mean trend: NOT UP" in top_facts(app)


def test_channel_panel_receives_one_set_of_real_targets_and_readable_hover_data():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    assert not app.exception
    payload = chart_args(app)
    assert payload["symbol"] == "SOXL"
    assert payload["readout_height"] >= 600
    assert [row["kind"] for row in payload["rows"]] == ["upper", "median", "lower"]
    figure = chart(app)
    assert figure["layout"]["hovermode"] == "closest"
    assert figure["layout"]["dragmode"] == "pan"
    assert figure["layout"]["hoverlabel"]["font"]["size"] >= 18
    for trace in figure["data"][1:]:
        assert trace["hoverinfo"] == "none"
        assert "hovertemplate" not in trace
        assert trace["customdata"][0][2] == "Historical date — not a forecast"
        assert all(value != "Not available" for value in trace["customdata"][-1])
    # Hovered future-date values and initial panel use the same computed targets.
    last_point = figure["data"][1]["customdata"][-1]
    for row, price_index in zip(payload["rows"], (1, 3, 5)):
        assert last_point[price_index] == f"${row['target_price']:,.2f}"
    next(b for b in app.button if b.label == "Remove chart").click().run()
    empty = chart_args(app)
    assert empty["symbol"] == ""
    assert empty["rows"] == []
    assert empty["selected_date"] is None


def test_short_history_replaces_chart_with_fixed_lines_without_inventing_scores():
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    app.text_input("mr_workspace_top_primary_input").input("VWAV")
    [b for b in app.button if b.label == "Replace primary"][0].click().run()
    assert not app.exception
    data = chart(app)["data"]
    assert len(data) == 4
    assert data[0]["name"] == "VWAV · actual"
    assert len(data[0]["x"]) == 342
    facts = top_facts(app)
    assert "TICKER: VWAV" in facts
    assert "SOXL" not in facts
    assert "TRENDING, NOT MEAN-REVERTING" in facts
    assert "Pull: WEAK" in facts
    assert "Annualized slope: +" in facts
    assert len(chart_args(app)["rows"]) == 3


def test_projection_extends_one_hundred_years_with_three_straight_log_lines():
    import numpy as np
    from datetime import date
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    scores = [metric.value for metric in app.metric if "hands score" in metric.label]
    app.date_input("mr_workspace_projection_date").set_value(date(2126, 11, 18)).run()
    assert not app.exception
    figure = chart(app)
    assert figure["layout"]["yaxis"]["type"] == "log"
    for trace in figure["data"][1:]:
        assert trace["x"][-1] == "2126-11-18"
        elapsed = np.array([(date.fromisoformat(d)-date.fromisoformat(trace["x"][0])).days
                            for d in trace["x"]])
        log_prices = np.log(trace["y"])
        slope = (log_prices[-1]-log_prices[0])/elapsed[-1]
        assert np.max(np.abs(log_prices-(log_prices[0]+slope*elapsed))) < 1e-10
    assert [metric.value for metric in app.metric if "hands score" in metric.label] == scores
    assert all(row["target_price"] > 0 for row in chart_args(app)["rows"])


def test_twenty_year_shortcut_extends_all_lines_without_changing_history_or_scores():
    from datetime import date
    import mean_reversion_workspace as workspace
    maximum = workspace._projection_control_limits({"dates": ["2026-11-18"]})[1]
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    before = chart(app)
    scores = [metric.value for metric in app.metric if "hands score" in metric.label]
    app.button("mr_extend_twenty_years").click().run()
    assert not app.exception
    assert app.date_input("mr_workspace_projection_date").value == maximum
    after = chart(app)
    assert after["data"][0] == before["data"][0]
    assert [metric.value for metric in app.metric if "hands score" in metric.label] == scores
    assert len(after["data"][1:]) == 3
    historical_count = len(before["data"][0]["x"])
    for previous, extended in zip(before["data"][1:], after["data"][1:]):
        assert extended["x"][-1] == maximum.isoformat()
        assert extended["y"][:historical_count] == previous["y"][:historical_count]
    assert chart_args(app)["selected_date"] == maximum.isoformat()
    assert len(chart_args(app)["rows"]) == 3
    # This is a preset measured from the last close, not twenty more years per click.
    app.button("mr_extend_twenty_years").click().run()
    assert app.date_input("mr_workspace_projection_date").value == maximum
    # Custom dates and shorter horizons remain available after using the shortcut.
    app.date_input("mr_workspace_projection_date").set_value(date(2036, 11, 18)).run()
    assert all(trace["x"][-1] == "2036-11-18" for trace in chart(app)["data"][1:])


def test_default_has_three_future_years_and_restore_undoes_extension_and_zoom():
    from datetime import date
    import mean_reversion_workspace as workspace
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    default_date = workspace._default_projection_date(date(2026, 11, 18))
    assert default_date >= workspace._add_calendar_years(date.today(), 3)
    assert app.date_input(workspace._DATE_INPUT).value == default_date
    before = chart(app)
    assert all(trace["x"][-1] == default_date.isoformat() for trace in before["data"][1:])
    scores = [metric.value for metric in app.metric if "hands score" in metric.label]
    app.button("mr_extend_twenty_years").click().run()
    extended_revision = chart(app)["layout"]["uirevision"]
    app.button("mr_restore_projection_view").click().run()
    assert not app.exception
    restored = chart(app)
    assert app.date_input(workspace._DATE_INPUT).value == default_date
    assert restored["data"] == before["data"]
    assert restored["layout"]["yaxis"] == before["layout"]["yaxis"]
    assert restored["layout"]["uirevision"] != extended_revision
    assert [metric.value for metric in app.metric if "hands score" in metric.label] == scores
    # Even at the default date, this action must reset a user's manual zoom.
    revision = restored["layout"]["uirevision"]
    app.button("mr_restore_projection_view").click().run()
    assert chart(app)["layout"]["uirevision"] != revision


def test_replacing_primary_and_restoring_keep_the_selected_ticker_and_comparisons():
    from datetime import date
    import mean_reversion_workspace as workspace
    app = AppTest.from_string(SCRIPT, default_timeout=15).run()
    app.text_input("mr_workspace_top_primary_input").input("AAPL")
    app.button("mr_replace_primary_top").click().run()
    app.text_input("mr_workspace_compare_input").input("MSFT").run()
    next(b for b in app.button if b.label == "Add comparison").click().run()
    before = chart(app)
    app.button("mr_extend_twenty_years").click().run()
    app.button("mr_restore_projection_view").click().run()
    assert not app.exception
    assert chart(app)["data"] == before["data"]
    assert "TICKER: AAPL" in top_facts(app)
    assert app.date_input(workspace._DATE_INPUT).value == workspace._default_projection_date(
        date(2026, 11, 18)
    )


def test_three_year_default_handles_leap_days_and_does_not_lock_custom_dates():
    from datetime import date
    import mean_reversion_workspace as workspace
    assert workspace._add_calendar_years(date(2024, 2, 29), 3) == date(2027, 2, 28)
    script = SCRIPT.replace(
        "workspace.render_mean_reversion_workspace()",
        'workspace.st.session_state.setdefault(workspace._DATE_INPUT, date(2027, 11, 18))\n'
        "workspace.render_mean_reversion_workspace()",
    )
    app = AppTest.from_string("from datetime import date\n"+script, default_timeout=15).run()
    assert app.date_input(workspace._DATE_INPUT).value == workspace._default_projection_date(
        date(2026, 11, 18)
    )
    app.date_input(workspace._DATE_INPUT).set_value(date(2027, 11, 18)).run()
    assert app.date_input(workspace._DATE_INPUT).value == date(2027, 11, 18)


def test_twenty_year_shortcut_handles_february_29_and_missing_chart(monkeypatch):
    from datetime import date
    import mean_reversion_workspace as workspace
    state = {}
    monkeypatch.setattr(workspace.st, "session_state", state)
    workspace._extend_projection_twenty_years()
    assert workspace._DATE_INPUT not in state
    state[workspace._PRIMARY] = {"dates": ["2080-02-29"]}
    workspace._extend_projection_twenty_years()
    assert state[workspace._DATE_INPUT] == date(2100, 2, 28)
    state[workspace._PRIMARY] = {"dates": ["2024-02-29"]}
    workspace._extend_projection_twenty_years()
    assert state[workspace._DATE_INPUT] == workspace._projection_control_limits(
        state[workspace._PRIMARY]
    )[1]
    assert workspace._add_calendar_years(date(2024, 2, 29), 20) == date(2044, 2, 29)


def test_mismatched_price_feed_cannot_silently_show_a_different_stock():
    script = SCRIPT.replace(
        'return {"symbol": symbol, "dates":',
        'return {"symbol": "SOXL" if symbol == "WRONG" else symbol, "dates":',
    )
    app = AppTest.from_string(script, default_timeout=15).run()
    app.text_input("mr_workspace_top_primary_input").input("WRONG")
    [b for b in app.button if b.label == "Replace primary"][0].click().run()
    assert not app.exception
    feedback = next(m.value for m in app.markdown if "mr-input-feedback" in m.value)
    assert "Still showing SOXL" in feedback
    assert "different ticker" in feedback
    assert chart(app)["data"][0]["name"] == "SOXL · actual"
