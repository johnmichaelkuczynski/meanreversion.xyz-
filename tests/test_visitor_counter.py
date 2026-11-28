import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from visitor_counter import anonymous_visitor_id, normalize_visitor_id


class VisitorCounterTests(unittest.TestCase):
    def test_valid_uuid_is_normalized(self):
        value = "550E8400-E29B-41D4-A716-446655440000"
        self.assertEqual(
            normalize_visitor_id(value),
            "550e8400-e29b-41d4-a716-446655440000",
        )

    def test_invalid_identifier_is_rejected(self):
        for value in (None, "", "not-a-uuid", "<script>"):
            self.assertIsNone(normalize_visitor_id(value))

    def test_anonymous_identity_is_stable_across_header_casing(self):
        first = anonymous_visitor_id(
            {
                "X-Forwarded-For": "203.0.113.10, 10.0.0.1",
                "User-Agent": "Example Browser",
                "Accept-Language": "en-US",
            },
            secret="test-secret",
        )
        second = anonymous_visitor_id(
            {
                "x-forwarded-for": "203.0.113.10, 10.0.0.2",
                "user-agent": "Example Browser",
                "accept-language": "en-US",
            },
            secret="test-secret",
        )
        self.assertEqual(first, second)

    def test_anonymous_identity_changes_for_a_different_visitor(self):
        first = anonymous_visitor_id(
            {"x-forwarded-for": "203.0.113.10", "user-agent": "Browser"},
            secret="test-secret",
        )
        second = anonymous_visitor_id(
            {"x-forwarded-for": "203.0.113.11", "user-agent": "Browser"},
            secret="test-secret",
        )
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()


COUNTER_SCRIPT = """
import streamlit as st
from visitor_counter import render_visitor_counter
with st.container(key="public_visitor_corner"):
    render_visitor_counter()
st.button("Rerun")
"""


def test_public_counter_is_fixed_in_corner_without_requiring_login():
    with patch("visitor_counter.record_visit", return_value=(1500, 1234)) as record:
        app = AppTest.from_string(COUNTER_SCRIPT).run()
    assert not app.exception
    markup = app.markdown[0].value
    assert "Visitors <strong>1,234</strong>" in markup
    assert "position: fixed" in markup
    assert "top: 3.25rem" in markup
    assert "right: 1rem" in markup
    record.assert_called_once()
    source = Path("main.py").read_text()
    assert source.index("    render_visitor_counter()") < source.index("resume_ticker_purchase():")
    assert "render_visitor_counter" not in Path("account_header.py").read_text()


def test_reruns_refresh_total_but_never_record_the_same_session_twice():
    with patch("visitor_counter.record_visit", return_value=(10, 7)) as record, \
         patch("visitor_counter.get_visit_counts", return_value=(11, 8)) as read:
        app = AppTest.from_string(COUNTER_SCRIPT).run()
        session_id = app.session_state["_public_visit_session_id"]
        app.button[0].click().run()
        assert not app.exception
        assert "Visitors <strong>8</strong>" in app.markdown[0].value
        assert app.session_state["_public_visit_session_id"] == session_id
        record.assert_called_once()
        read.assert_called_once()


def test_older_shared_read_cannot_reduce_a_newer_count():
    with patch("visitor_counter.record_visit", return_value=(12, 9)), \
         patch("visitor_counter.get_visit_counts", return_value=(11, 8)):
        app = AppTest.from_string(COUNTER_SCRIPT).run()
        app.button[0].click().run()
        assert "Visitors <strong>9</strong>" in app.markdown[0].value


def test_unavailable_counter_is_visible_honest_and_retries():
    with patch("visitor_counter.record_visit", side_effect=[RuntimeError("offline"), (1, 1)]) as record:
        app = AppTest.from_string(COUNTER_SCRIPT).run()
        assert not app.exception
        assert "Visitors <strong>unavailable</strong>" in app.markdown[0].value
        app.button[0].click().run()
        assert not app.exception
        assert "Visitors <strong>1</strong>" in app.markdown[0].value
        assert record.call_count == 2


def test_read_failure_retains_real_previously_recorded_number():
    with patch("visitor_counter.record_visit", return_value=(12, 9)), \
         patch("visitor_counter.get_visit_counts", side_effect=RuntimeError("offline")):
        app = AppTest.from_string(COUNTER_SCRIPT).run()
        app.button[0].click().run()
        assert not app.exception
        assert "Visitors <strong>9</strong>" in app.markdown[0].value