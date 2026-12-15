"""Three separate workspaces; Mean Reversion is the default page."""
import streamlit as st

from clean_presentation import apply_clean_presentation
from zhi_branding import render_zhi_branding
from auth import render_google_login
from ticker_access import resume_ticker_purchase
from visitor_counter import render_visitor_counter


st.set_page_config(page_title="Mean Reversion", page_icon="static/favicon.png", layout="wide")
apply_clean_presentation()

with st.container(key="public_visitor_corner"):
    render_visitor_counter()

branding, account = st.columns([4, 2], vertical_alignment="center")
with branding:
    render_zhi_branding()
with account:
    render_google_login()
if st.query_params.get("checkout") in {"success", "cancelled"}:
    # Preserve Stripe's optional purchase-return handling; it never gates the app.
    from account_header import _handle_checkout_return
    _handle_checkout_return()

# Page-one paid ticker requests use a single Google-to-Stripe continuation.
from mean_reversion_workspace import render_mean_reversion_workspace
from backtesting_workspace import render_backtesting_workspace
from compare_backtests_workspace import render_compare_backtests_workspace
from top10_workspace import render_top10_workspace

_backtesting_page = st.Page(render_backtesting_workspace, title="4 · Backtesting", url_path="backtesting")
st.session_state["_nav_page_backtesting"] = _backtesting_page

page = st.navigation(
    [
        st.Page(render_mean_reversion_workspace, title="1 · Mean Reversion", default=True),
        st.Page("app.py", title="2 · SOXL", url_path="soxl"),
        st.Page("tqqq.py", title="3 · TQQQ", url_path="tqqq"),
        _backtesting_page,
        st.Page(render_compare_backtests_workspace, title="5 · Compare Backtests", url_path="compare-backtests"),
        st.Page(render_top10_workspace, title="Top 10", url_path="top-10"),
    ],
    position="top",
)
if not resume_ticker_purchase():
    page.run()
