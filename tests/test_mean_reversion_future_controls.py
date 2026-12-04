"""Future-space actions only change the current stock's projection date."""
from copy import deepcopy
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

import mean_reversion_workspace as workspace


@pytest.fixture
def state(monkeypatch):
    state = {
        workspace._PRIMARY: {"symbol": "SOXL", "dates": ["2026-12-03"], "prices": [47.62]},
        workspace._COMPARISONS: [{"symbol": "QQQ", "dates": ["2026-12-03"], "prices": [500]}],
        workspace._SCORE_STYLE: "Steel hands",
    }
    monkeypatch.setattr(workspace.st, "session_state", state)
    return state


@pytest.mark.parametrize("days", [0, 1, 17, 180, 365, 1095, 1643, 3651, 7300])
def test_every_day_in_the_range_is_accepted_without_changing_the_stock_or_comparisons(state, days):
    anchor, maximum = workspace._projection_control_limits(state[workspace._PRIMARY])
    selected = min(anchor + timedelta(days=days), maximum)
    before = deepcopy(state)
    workspace._apply_chart_control({
        "action": "projection", "date": selected.isoformat(), "symbol": "SOXL", "id": f"day-{days}",
    })
    assert state[workspace._DATE_INPUT] == selected
    assert state[workspace._CONTROL_ACK] == f"day-{days}"
    for key in (workspace._PRIMARY, workspace._COMPARISONS, workspace._SCORE_STYLE):
        assert state[key] == before[key]


def test_maximum_and_restore_match_the_existing_buttons(state):
    _, maximum = workspace._projection_control_limits(state[workspace._PRIMARY])
    workspace._apply_chart_control({
        "action": "projection", "date": maximum.isoformat(), "symbol": "SOXL", "id": "maximum",
    })
    assert state[workspace._DATE_INPUT] == maximum
    workspace._extend_projection_twenty_years()
    assert state[workspace._DATE_INPUT] == maximum
    workspace._apply_chart_control({"action": "restore_view", "symbol": "SOXL", "id": "restore"})
    assert state[workspace._DATE_INPUT] == workspace._default_projection_date(date(2026, 12, 3))
    assert state[workspace._VIEW_REVISION] == 1
    workspace._apply_chart_control({"action": "restore_view", "symbol": "SOXL", "id": "restore"})
    assert state[workspace._VIEW_REVISION] == 1  # No callback echo/repeated action.


@pytest.mark.parametrize("value", [
    None, [], {}, {"id": "old", "symbol": "AAPL", "action": "restore_view"},
    {"id": "unknown", "symbol": "SOXL", "action": "remove_chart"},
])
def test_invalid_or_other_stock_actions_do_not_touch_the_view(state, value):
    before = deepcopy(state)
    workspace._apply_chart_control(value)
    assert state == before


@pytest.mark.parametrize("day", [None, "not-a-date", "2000-01-01", "2200-01-01"])
def test_invalid_dates_are_acknowledged_with_an_explicit_error_not_applied(state, day):
    state[workspace._DATE_INPUT] = date(2029, 12, 4)
    workspace._apply_chart_control({
        "id": "invalid-date", "action": "projection", "date": day, "symbol": "SOXL",
    })
    assert state[workspace._DATE_INPUT] == date(2029, 12, 4)
    assert state[workspace._CONTROL_ACK] == "invalid-date"
    assert state[workspace._CONTROL_ERROR]


def test_future_payload_reuses_fitted_history_and_backend_hover_probabilities(state):
    dates = pd.bdate_range(end="2026-12-03", periods=2100)
    prices = np.exp(3 + np.arange(len(dates)) * .0003 + .05*np.sin(np.arange(len(dates))/30))
    primary = {
        "symbol": "SOXL", "dates": dates.strftime("%Y-%m-%d").tolist(),
        "prices": prices.tolist(),
    }
    default = workspace._default_projection_date(date(2026, 12, 3)).isoformat()
    model = workspace._cached_channel(primary, default)
    original = workspace._make_figure(primary, [], model, []).to_plotly_json()
    future, controls = workspace._future_control_payload(primary, [])
    assert controls["default_date"] == default
    assert controls["error"] is None
    original_lines = {t["name"]: t for t in original["data"]}
    future_lines = {t["name"]: t for t in future["data"]}
    assert future_lines["SOXL · actual"] == original_lines["SOXL · actual"]
    for label in ("Upper trend", "Mean trend", "Lower trend"):
        old, new = original_lines[label], future_lines[label]
        assert new["x"][-1] == controls["maximum_date"]
        assert new["y"][:len(dates)] == old["y"][:len(dates)]
        assert new["customdata"][:len(dates)] == old["customdata"][:len(dates)]
        assert len(new["customdata"][-1]) == 7


def test_no_stock_has_no_future_controls_or_actions(state):
    state[workspace._PRIMARY] = None
    assert workspace._future_control_payload(None, []) == (None, None)
    before = deepcopy(state)
    workspace._apply_chart_control({"action": "restore_view", "symbol": "SOXL", "id": "removed"})
    assert state == before


def test_component_registers_a_pre_rerun_callback_with_the_widget_value(state, monkeypatch):
    import plotly.graph_objects as go
    import mean_reversion_chart as component
    captured = {}
    monkeypatch.setattr(component, "_channel_panel", lambda **kwargs: captured.update(kwargs))
    actions = []
    future = {"data": [], "layout": {}}
    component.render_channel_chart(
        go.Figure(), state[workspace._PRIMARY], {"last_date": "2026-12-03"}, [],
        date(2029, 12, 4), future_figure=future,
        future_controls={"anchor_date": "2026-12-04"}, on_action=actions.append,
    )
    payload = {"action": "projection", "symbol": "SOXL", "date": "2033-03-17", "id": "commit"}
    state[captured["key"]] = payload
    captured["on_change"]()
    assert actions == [payload]
    assert captured["future_figure"] is future
    assert captured["selected_date"] == "2029-12-04"


def test_numeric_projection_limit_is_reported_without_inventing_forecast_data(state, monkeypatch):
    def unavailable(*args):
        raise ValueError("Projection exceeds numeric bounds")
    monkeypatch.setattr(workspace, "_cached_future_figure", unavailable)
    before = deepcopy(state)
    figure, controls = workspace._future_control_payload(state[workspace._PRIMARY], [])
    assert figure is None
    assert "numerical price range" in controls["error"]
    assert state == before
