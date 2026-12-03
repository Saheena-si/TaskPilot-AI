"""TaskPilot AI — Streamlit Entrypoint and SaaS Workspace Shell."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from agent.agent import TaskPilotAgent
from agent.tools import ToolRegistry
from database.db import Database
from ui.components import render_mode_badge
from ui.pages import (
    NAV_AGENT,
    NAV_DASHBOARD,
    NAV_HISTORY,
    NAV_SETTINGS,
    NAV_TASKS,
    render_activity_history,
    render_ai_agent,
    render_dashboard,
    render_my_tasks,
    render_settings,
)
from ui.theme import inject_theme

load_dotenv(override=False)

st.set_page_config(
    page_title="TaskPilot AI",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme()


def get_db() -> Database:
    """Initialize and cache the SQLite Database manager in session state."""
    db_path = os.getenv("TASKPILOT_DB_PATH", "taskpilot.db").strip() or "taskpilot.db"
    if "db" not in st.session_state or st.session_state.get("db_path") != db_path:
        st.session_state["db"] = Database(db_path)
        st.session_state["db_path"] = db_path
    return st.session_state["db"]


def _logo_data_uri() -> str:
    logo_path = Path(__file__).parent / "assets" / "logo.svg"
    if not logo_path.exists():
        return ""
    encoded = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


db = get_db()
registry = ToolRegistry(db)

# Handle cross-page navigation triggers before instantiating sidebar radio
nav_items = [NAV_DASHBOARD, NAV_AGENT, NAV_TASKS, NAV_HISTORY, NAV_SETTINGS]
if "nav_page" not in st.session_state:
    st.session_state["nav_page"] = NAV_DASHBOARD
if "pending_nav" in st.session_state:
    target = st.session_state.pop("pending_nav")
    if target in nav_items:
        st.session_state["nav_page"] = target

with st.sidebar:
    logo_uri = _logo_data_uri()
    logo_html = (
        f'<img src="{logo_uri}" width="36" height="36" style="border-radius:10px;" alt="TaskPilot AI"/>'
        if logo_uri
        else ""
    )
    st.markdown(
        f"""
        <div class="tp-brand">
            {logo_html}
            <div>
                <div class="tp-brand-title">TaskPilot AI</div>
                <div class="tp-brand-sub">AI Productivity Workspace</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    page = st.radio(
        "Workspace Navigation",
        nav_items,
        key="nav_page",
        label_visibility="collapsed",
    )

    st.divider()

    probe_agent = TaskPilotAgent(db=db, force_demo=False)
    if probe_agent.has_api_key:
        force_demo = st.toggle(
            "Force Demo Mode",
            value=st.session_state.get("force_demo", False),
            help="Use local deterministic planning instead of calling Gemini.",
        )
        st.session_state["force_demo"] = force_demo
    else:
        force_demo = True
        st.session_state["force_demo"] = True

    agent = TaskPilotAgent(db=db, force_demo=force_demo)
    status = agent.status_summary()
    render_mode_badge(status["mode"], status["model_name"], status["has_api_key"])

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
    quick_prog = db.get_progress()
    s1, s2 = st.columns(2)
    s1.metric("Tasks", quick_prog["total_tasks"])
    s2.metric("Done", f"{quick_prog['completion_percentage']}%")
    if quick_prog["overdue_tasks"] > 0:
        st.warning(f"{quick_prog['overdue_tasks']} overdue task(s)")


if page == NAV_DASHBOARD:
    render_dashboard(db, agent)
elif page == NAV_AGENT:
    render_ai_agent(db, agent)
elif page == NAV_TASKS:
    render_my_tasks(db, registry)
elif page == NAV_HISTORY:
    render_activity_history(db)
elif page == NAV_SETTINGS:
    render_settings(db, agent, registry)
