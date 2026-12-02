import hashlib
import hmac
import logging
import os
import threading
import uuid
from contextlib import closing

import psycopg2
import streamlit as st
from database_config import database_url

_last_verified_counts = None
_counts_lock = threading.Lock()


def _remember_counts(counts):
    """Only retain actual database observations, never an invented total."""
    global _last_verified_counts
    with _counts_lock:
        if counts is not None and (
            _last_verified_counts is None or counts[0] >= _last_verified_counts[0]
        ):
            _last_verified_counts = counts
        return _last_verified_counts


def normalize_visitor_id(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def anonymous_visitor_id(headers, secret=None):
    """Create a stable one-way browser/network estimate without storing raw data."""
    normalized_headers = {
        str(key).lower(): str(value) for key, value in dict(headers or {}).items()
    }
    forwarded = normalized_headers.get("x-forwarded-for", "")
    network = (
        normalized_headers.get("cf-connecting-ip")
        or (forwarded.split(",")[0].strip() if forwarded else "")
        or normalized_headers.get("x-real-ip")
        or "unknown-network"
    )
    browser = normalized_headers.get("user-agent", "unknown-browser")
    language = normalized_headers.get("accept-language", "")
    raw = f"{network}|{browser}|{language}".encode("utf-8")
    signing_key = (
        secret or os.environ.get("SESSION_SECRET") or "soxlpro-counter-v1"
    ).encode("utf-8")
    digest = hmac.new(signing_key, raw, hashlib.sha256).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def _connect():
    dsn = database_url()
    if not dsn:
        raise RuntimeError("Database connection is unavailable")
    return psycopg2.connect(dsn, connect_timeout=2)


def _bound_queries(cursor):
    # The external pool rejects timeout GUCs in connection startup options.
    # Transaction-local settings work with pooling and cannot leak to others.
    cursor.execute("SET LOCAL statement_timeout = 1500")
    cursor.execute("SET LOCAL lock_timeout = 1000")


@st.cache_data(ttl=30, show_spinner=False)
def get_visit_counts():
    with closing(_connect()) as connection, connection:
        with connection.cursor() as cursor:
            _bound_queries(cursor)
            cursor.execute(
                """
                SELECT total_visits, unique_visitors
                FROM site_visit_stats
                WHERE counter_key = 'public'
                """
            )
            row = cursor.fetchone()
    return (int(row[0]), int(row[1])) if row else (0, 0)


def record_visit(visitor_id, session_id):
    visitor_id = normalize_visitor_id(visitor_id)
    session_id = normalize_visitor_id(session_id)
    if visitor_id is None or session_id is None:
        raise ValueError("Invalid anonymous visit identifier")
    with closing(_connect()) as connection, connection:
        with connection.cursor() as cursor:
            _bound_queries(cursor)
            cursor.execute(
                """
                INSERT INTO site_visitors (visitor_id)
                VALUES (%s)
                ON CONFLICT (visitor_id) DO NOTHING
                RETURNING visitor_id
                """,
                (visitor_id,),
            )
            is_unique_visitor = cursor.fetchone() is not None
            if not is_unique_visitor:
                cursor.execute(
                    """
                    UPDATE site_visitors
                    SET last_seen = NOW(), visit_count = visit_count + 1
                    WHERE visitor_id = %s
                    """,
                    (visitor_id,),
                )
            cursor.execute(
                """
                INSERT INTO site_visit_sessions (session_id, visitor_id)
                VALUES (%s, %s)
                ON CONFLICT (session_id) DO NOTHING
                RETURNING session_id
                """,
                (session_id, visitor_id),
            )
            is_new_visit = cursor.fetchone() is not None
            cursor.execute(
                """
                INSERT INTO site_visit_stats
                    (counter_key, total_visits, unique_visitors, updated_at)
                VALUES ('public', %s, %s, NOW())
                ON CONFLICT (counter_key) DO UPDATE
                SET total_visits = site_visit_stats.total_visits
                        + EXCLUDED.total_visits,
                    unique_visitors = site_visit_stats.unique_visitors
                        + EXCLUDED.unique_visitors,
                    updated_at = NOW()
                RETURNING total_visits, unique_visitors
                """,
                (1 if is_new_visit else 0, 1 if is_unique_visitor else 0),
            )
            row = cursor.fetchone()
    return int(row[0]), int(row[1])


@st.fragment(run_every="60s")
def render_visitor_counter():
    try:
        headers = st.context.headers
    except Exception:
        headers = {}
    visitor_id = anonymous_visitor_id(headers)
    if "_public_visit_session_id" not in st.session_state:
        st.session_state._public_visit_session_id = str(uuid.uuid4())
    session_id = st.session_state._public_visit_session_id
    counted = st.session_state.get("_visitor_counted_session")
    counts = st.session_state.get("_public_visit_counts") or _remember_counts(None)
    needs_record = bool(visitor_id and session_id and counted != session_id)
    try:
        if needs_record:
            counts = record_visit(visitor_id, session_id)
            st.session_state._visitor_counted_session = session_id
            st.session_state._public_visit_counts = counts
        else:
            refreshed = get_visit_counts()
            # A shared cached read must never replace a newer recorded count.
            if counts is None or refreshed[0] >= counts[0]:
                counts = refreshed
            st.session_state._public_visit_counts = counts
    except Exception as exc:
        # Log the failure category, never a DSN, address, token, or raw message.
        logging.warning("Visitor counter %s failed (%s)",
                        "record" if needs_record else "read", type(exc).__name__)
        if needs_record:
            # Recording failure does not mean the existing total is unreadable.
            # Leave the visit uncounted so the next fragment run retries it.
            try:
                refreshed = get_visit_counts()
                if counts is None or refreshed[0] >= counts[0]:
                    counts = refreshed
            except Exception as read_exc:
                logging.warning("Visitor counter fallback read failed (%s)",
                                type(read_exc).__name__)
    counts = _remember_counts(counts)
    if counts is not None:
        st.session_state._public_visit_counts = counts

    value = f"{int(counts[1]):,}" if counts is not None else "unavailable"
    st.markdown(
        """
        <style>
        /* Keep the native wrapper out of the page flow as well as its contents. */
        [data-testid="stLayoutWrapper"]:has(> .st-key-public_visitor_corner),
        .st-key-public_visitor_corner {
            position: fixed;
            top: 3.25rem;
            right: 1rem;
            width: max-content !important;
            max-width: calc(100vw - 2rem);
            z-index: 1000;
        }
        .public-visitor-counter {
            padding: .3rem .55rem;
            border: 1px solid #dbe3ec;
            border-radius: 6px;
            background: #f8fafc;
            color: #64748b;
            font-size: .78rem;
            line-height: 1.3;
            white-space: nowrap;
            font-variant-numeric: tabular-nums;
        }
        .public-visitor-counter strong { color: #475569; font-weight: 600; }
        </style>
        """
        '<div class="public-visitor-counter" role="status" '
        'title="Estimated unique visitors, using anonymous browser/network identifiers. '
        'No names or contact details are stored.">'
        f'Visitors <strong>{value}</strong></div>',
        unsafe_allow_html=True,
    )