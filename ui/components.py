"""Reusable UI components and data formatting helpers for TaskPilot AI."""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from agent.planner import GoalPlan
from database.db import VALID_PRIORITIES, VALID_STATUSES
from ui.theme import svg_icon


def dynamic_greeting(now: datetime | None = None) -> str:
    """Return a time-of-day greeting."""
    current = now or datetime.now()
    hour = current.hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def priority_pill(priority: str) -> str:
    safe_p = priority if priority in VALID_PRIORITIES else "medium"
    return f'<span class="tp-pill tp-prio-{safe_p}">{safe_p.title()}</span>'


def status_pill(status: str) -> str:
    safe_s = status if status in VALID_STATUSES else "pending"
    label = "In Progress" if safe_s == "in_progress" else safe_s.title()
    return f'<span class="tp-pill tp-status-{safe_s}">{label}</span>'


def due_pill(due_date: str | None, is_overdue: bool = False) -> str:
    if not due_date:
        return '<span class="tp-pill tp-due-pill">No due date</span>'
    safe_date = html.escape(due_date)
    if is_overdue:
        return f'<span class="tp-pill tp-overdue-pill">Overdue · {safe_date}</span>'
    return f'<span class="tp-pill tp-due-pill">Due · {safe_date}</span>'


def render_kpi_card(
    label: str,
    value: str | int,
    foot: str,
    icon_name: str,
    icon_bg: str,
    icon_color: str,
) -> None:
    """Render a polished SaaS KPI card."""
    st.markdown(
        f"""
        <div class="tp-kpi-card">
            <div class="tp-kpi-top">
                <span class="tp-kpi-label">{html.escape(label)}</span>
                <span class="tp-kpi-icon" style="background:{icon_bg};">
                    {svg_icon(icon_name, color=icon_color, size=17)}
                </span>
            </div>
            <div class="tp-kpi-value">{html.escape(str(value))}</div>
            <div class="tp-kpi-foot">{html.escape(foot)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, subtitle: str, icon_name: str = "sparkles") -> None:
    """Render a clean SaaS empty-state panel."""
    st.markdown(
        f"""
        <div class="tp-empty-state">
            <div>{svg_icon(icon_name, color="#6366F1", size=30)}</div>
            <div class="tp-empty-title">{html.escape(title)}</div>
            <div class="tp-empty-sub">{html.escape(subtitle)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_mode_badge(mode: str, model_name: str, has_api_key: bool) -> None:
    """Render the sidebar Live Gemini vs Demo Mode status indicator."""
    if mode == "live_gemini":
        st.markdown(
            f"""
            <div class="tp-mode-badge tp-mode-live">
                <strong>Live Gemini Mode</strong><br/>
                <span>Model: <code>{html.escape(model_name)}</code></span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        reason = "Demo override enabled" if has_api_key else "Offline deterministic planner"
        st.markdown(
            f"""
            <div class="tp-mode-badge tp-mode-demo">
                <strong>Demo Mode (Local)</strong><br/>
                <span>{html.escape(reason)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_four_phase_timeline(plan: GoalPlan) -> None:
    """Render a 4-phase visual roadmap from a GoalPlan."""
    phases = list(plan.phases[:4])
    while len(phases) < 4:
        phases.append(f"Phase {len(phases) + 1}: Milestone")

    cols = st.columns(4)
    for idx, phase_label in enumerate(phases):
        matching = [t for t in plan.proposed_tasks if t.phase == phase_label]
        if not matching and idx < len(plan.proposed_tasks):
            # Graceful grouping if Gemini phase strings vary slightly
            matching = [
                t
                for i, t in enumerate(plan.proposed_tasks)
                if min(3, int(i * 4 / max(1, len(plan.proposed_tasks)))) == idx
            ]
        count = len(matching)
        date_span = (
            f"{matching[0].due_date} → {matching[-1].due_date}"
            if count > 1
            else (matching[0].due_date if count == 1 else "Flexible")
        )
        clean_title = html.escape(phase_label.split(":", 1)[-1].strip() if ":" in phase_label else phase_label)
        with cols[idx]:
            st.markdown(
                f"""
                <div class="tp-phase-card">
                    <div>
                        <span class="tp-phase-step">{idx + 1}</span>
                        <span class="tp-phase-name">{clean_title}</span>
                    </div>
                    <div class="tp-phase-meta">
                        {count} task(s) · {html.escape(date_span)}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def build_weekly_productivity_df(
    tasks: list[dict[str, Any]],
    reference_date: date | None = None,
) -> pd.DataFrame:
    """Aggregate SQLite tasks across the current 7-day window (due vs completed)."""
    today = reference_date or date.today()
    # Current Monday-to-Sunday week so the chart always shows a clear 7-day cadence
    monday = today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=i) for i in range(7)]

    rows: list[dict[str, Any]] = []
    for d in days:
        d_iso = d.isoformat()
        day_label = d.strftime("%a %d")
        scheduled_open = sum(
            1 for t in tasks if t.get("due_date") == d_iso and t.get("status") != "completed"
        )
        completed_on_day = sum(
            1
            for t in tasks
            if t.get("status") == "completed"
            and (
                t.get("due_date") == d_iso
                or (t.get("updated_at") or "")[:10] == d_iso
            )
        )
        rows.append({"Day": day_label, "Category": "Completed", "Tasks": completed_on_day})
        rows.append({"Day": day_label, "Category": "Scheduled / Open", "Tasks": scheduled_open})

    return pd.DataFrame(rows)


_EVENT_STYLES: dict[str, dict[str, str]] = {
    "task_created": {
        "label": "Task Created",
        "icon": "plus",
        "bg": "#EEF2FF",
        "color": "#4F46E5",
    },
    "plan_committed": {
        "label": "Plan Committed",
        "icon": "sparkles",
        "bg": "#F3E8FF",
        "color": "#7C3AED",
    },
    "plan_generated": {
        "label": "Plan Generated",
        "icon": "target",
        "bg": "#E0E7FF",
        "color": "#4338CA",
    },
    "task_completed": {
        "label": "Task Completed",
        "icon": "check",
        "bg": "#DCFCE7",
        "color": "#15803D",
    },
    "task_updated": {
        "label": "Task Updated",
        "icon": "edit",
        "bg": "#FEF3C7",
        "color": "#B45309",
    },
    "task_deleted": {
        "label": "Task Deleted",
        "icon": "trash",
        "bg": "#FEE2E2",
        "color": "#B91C1C",
    },
    "goal_created": {
        "label": "Goal Created",
        "icon": "target",
        "bg": "#EEF2FF",
        "color": "#4F46E5",
    },
    "agent_run": {
        "label": "Agent Execution",
        "icon": "activity",
        "bg": "#F1F5F9",
        "color": "#475569",
    },
    "agent_error": {
        "label": "Agent Fallback / Notice",
        "icon": "alert",
        "bg": "#FEF2F2",
        "color": "#B91C1C",
    },
}


def event_visual_style(action: str) -> dict[str, str]:
    """Return icon, label, and color palette for an activity log action."""
    return _EVENT_STYLES.get(
        action,
        {
            "label": action.replace("_", " ").title(),
            "icon": "activity",
            "bg": "#F1F5F9",
            "color": "#475569",
        },
    )


def render_activity_row(entry: dict[str, Any]) -> None:
    """Render a single styled timeline entry for Activity History or Dashboard."""
    style = event_visual_style(entry.get("action", "agent_run"))
    task_ref = f" · Task #{entry['task_id']}" if entry.get("task_id") else ""
    ts = html.escape(str(entry.get("timestamp", "")))
    details = html.escape(str(entry.get("details", "")))
    st.markdown(
        f"""
        <div class="tp-timeline-row">
            <div class="tp-timeline-dot" style="background:{style['bg']};">
                {svg_icon(style['icon'], color=style['color'], size=17)}
            </div>
            <div style="flex:1; min-width:0;">
                <div class="tp-timeline-title">{html.escape(style['label'])}{html.escape(task_ref)}</div>
                <div class="tp-timeline-details">{details}</div>
                <div class="tp-timeline-time">{ts}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
