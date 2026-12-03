"""Page renderers for TaskPilot AI's Premium Light SaaS UI."""

from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from agent.agent import MAX_AGENT_ITERATIONS, TaskPilotAgent
from agent.planner import build_progress_adjustments
from agent.tools import ToolRegistry
from database.db import Database, VALID_PRIORITIES, VALID_STATUSES
from ui.components import (
    build_weekly_productivity_df,
    due_pill,
    dynamic_greeting,
    priority_pill,
    render_activity_row,
    render_empty_state,
    render_four_phase_timeline,
    render_kpi_card,
    status_pill,
)

NAV_DASHBOARD = "📊  Dashboard"
NAV_AGENT = "✨  AI Agent"
NAV_TASKS = "✅  My Tasks"
NAV_HISTORY = "🕒  Activity History"
NAV_SETTINGS = "⚙️  Settings"

DOMAIN_OPTIONS: dict[str, str] = {
    "auto": "Auto-detect from goal",
    "interview_prep": "Interview Prep",
    "learning": "Learning & Certifications",
    "software_project": "Software Project / Launch",
    "fitness": "Fitness & Health",
    "general": "General Productivity",
}

SORT_OPTIONS = [
    "Due Date (Soonest)",
    "Due Date (Latest)",
    "Priority (Highest)",
    "Newest Created",
]


def _navigate_to(page_label: str) -> None:
    st.session_state["pending_nav"] = page_label
    st.rerun()


# ------------------------------------------------------------------
# 1. Dashboard Page
# ------------------------------------------------------------------
def render_dashboard(db: Database, agent: TaskPilotAgent) -> None:
    progress = db.get_progress()
    tasks = db.list_tasks()
    overdue_tasks = db.get_overdue_tasks()
    goals = db.list_goals()
    recent_logs = db.get_activity_logs(limit=5)
    greeting = dynamic_greeting()

    # Hero Welcome Header + Quick Action
    h_left, h_right = st.columns([3.6, 1.4])
    with h_left:
        mode_note = (
            f"Live Gemini ({agent.model_name})"
            if agent.is_live_mode
            else "Demo Mode (Local Planner)"
        )
        st.markdown(
            f"""
            <div class="tp-page-header" style="margin-bottom:0;">
                <span class="tp-greeting-pill">{html.escape(greeting)} · {html.escape(date.today().strftime('%A, %b %d'))}</span>
                <h1 class="tp-page-title">Productivity Command Center</h1>
                <p class="tp-page-subtitle">
                    Plan natural-language goals, track execution in SQLite, and stay ahead of deadlines · Active Engine: <strong>{html.escape(mode_note)}</strong>
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h_right:
        st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
        if st.button("✨ Create New AI Plan", type="primary", width="stretch", key="dash_quick_plan"):
            _navigate_to(NAV_AGENT)
        if st.button("➕ Add Quick Task", width="stretch", key="dash_quick_task"):
            _navigate_to(NAV_TASKS)

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # KPI Row (Total, Completed, Pending, Overdue)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Total Tasks",
            progress["total_tasks"],
            f"{len(goals)} tracked goal(s)",
            "layers",
            "#EEF2FF",
            "#4F46E5",
        )
    with k2:
        render_kpi_card(
            "Completed",
            progress["completed_tasks"],
            f"{progress['completion_percentage']}% completion rate",
            "check",
            "#DCFCE7",
            "#15803D",
        )
    with k3:
        render_kpi_card(
            "Pending",
            progress["pending_tasks"],
            f"{progress['in_progress_tasks']} in progress",
            "clock",
            "#FEF3C7",
            "#B45309",
        )
    with k4:
        render_kpi_card(
            "Overdue",
            progress["overdue_tasks"],
            "Needs immediate focus" if progress["overdue_tasks"] > 0 else "All deadlines on track",
            "alert",
            "#FEE2E2" if progress["overdue_tasks"] > 0 else "#F1F5F9",
            "#B91C1C" if progress["overdue_tasks"] > 0 else "#475569",
        )

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # Overall Completion Progress + Insights
    with st.container(border=True):
        p_top1, p_top2 = st.columns([3, 1])
        p_top1.markdown("**Overall Completion Progress**")
        p_top2.markdown(
            f"<div style='text-align:right; font-weight:700; color:#4F46E5;'>"
            f"{progress['completed_tasks']} / {progress['total_tasks']} tasks ({progress['completion_percentage']}%)"
            f"</div>",
            unsafe_allow_html=True,
        )
        st.progress(min(1.0, progress["completion_percentage"] / 100.0))

        pending_list = [t for t in tasks if t["status"] != "completed"]
        notes = build_progress_adjustments(progress, overdue_tasks, pending_list)
        if notes:
            st.caption("Coach Insight: " + notes[0])

    if not tasks:
        render_empty_state(
            "Your workspace is clean and ready",
            "Create an AI-structured goal plan or add your first task to unlock weekly productivity charts and deadline tracking.",
            icon_name="sparkles",
        )
        return

    # Weekly Productivity Chart + Priority Distribution
    c_chart, c_prio = st.columns([1.65, 1])
    with c_chart:
        with st.container(border=True):
            st.markdown('<div class="tp-panel-title">Weekly Productivity</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="tp-panel-sub">Tasks scheduled vs. completed across the current week (from SQLite)</div>',
                unsafe_allow_html=True,
            )
            weekly_df = build_weekly_productivity_df(tasks)
            chart = (
                alt.Chart(weekly_df)
                .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
                .encode(
                    x=alt.X("Day:N", sort=None, axis=alt.Axis(title=None, labelAngle=0)),
                    y=alt.Y("Tasks:Q", axis=alt.Axis(title="Tasks", tickMinStep=1)),
                    xOffset="Category:N",
                    color=alt.Color(
                        "Category:N",
                        scale=alt.Scale(
                            domain=["Completed", "Scheduled / Open"],
                            range=["#4F46E5", "#CBD5E1"],
                        ),
                        legend=alt.Legend(orient="top", title=None),
                    ),
                    tooltip=["Day", "Category", "Tasks"],
                )
                .properties(height=240)
                .configure_view(strokeWidth=0)
                .configure_axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569")
            )
            st.altair_chart(chart, width="stretch")

    with c_prio:
        with st.container(border=True):
            st.markdown('<div class="tp-panel-title">Priority Mix</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="tp-panel-sub">Distribution across all stored tasks</div>',
                unsafe_allow_html=True,
            )
            prio_counts = progress["by_priority"]
            prio_df = pd.DataFrame(
                [
                    {"Priority": "Critical", "Count": prio_counts["critical"]},
                    {"Priority": "High", "Count": prio_counts["high"]},
                    {"Priority": "Medium", "Count": prio_counts["medium"]},
                    {"Priority": "Low", "Count": prio_counts["low"]},
                ]
            )
            prio_chart = (
                alt.Chart(prio_df)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    y=alt.Y("Priority:N", sort=["Critical", "High", "Medium", "Low"], axis=alt.Axis(title=None)),
                    x=alt.X("Count:Q", axis=alt.Axis(title="Tasks", tickMinStep=1)),
                    color=alt.Color(
                        "Priority:N",
                        scale=alt.Scale(
                            domain=["Critical", "High", "Medium", "Low"],
                            range=["#DC2626", "#EA580C", "#4F46E5", "#94A3B8"],
                        ),
                        legend=None,
                    ),
                    tooltip=["Priority", "Count"],
                )
                .properties(height=240)
                .configure_view(strokeWidth=0)
                .configure_axis(gridColor="#F1F5F9", labelColor="#64748B", titleColor="#475569")
            )
            st.altair_chart(prio_chart, width="stretch")

    # Upcoming Deadlines & Recent Activity
    col_up, col_act = st.columns([1.2, 1])
    with col_up:
        with st.container(border=True):
            st.markdown('<div class="tp-panel-title">Upcoming Deadlines</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="tp-panel-sub">Open tasks ordered by earliest due date</div>',
                unsafe_allow_html=True,
            )
            today_iso = date.today().isoformat()
            open_tasks = [t for t in tasks if t["status"] != "completed"]
            if not open_tasks:
                st.success("Every task is completed! Generate a new AI plan to keep momentum going.")
            else:
                for t in open_tasks[:6]:
                    is_od = bool(t["due_date"] and t["due_date"] < today_iso)
                    st.markdown(
                        f"""
                        <div style="display:flex; justify-content:space-between; align-items:center;
                                    padding:0.55rem 0; border-bottom:1px solid #F1F5F9; gap:0.5rem;">
                            <div style="min-width:0;">
                                <div style="font-size:0.88rem; font-weight:600; color:#0F172A;
                                            white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
                                    #{t['id']} {html.escape(t['title'])}
                                </div>
                                <div style="margin-top:0.2rem;">
                                    {status_pill(t['status'])} {priority_pill(t['priority'])}
                                </div>
                            </div>
                            <div style="flex-shrink:0;">{due_pill(t['due_date'], is_od)}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    with col_act:
        with st.container(border=True):
            st.markdown('<div class="tp-panel-title">Recent Activity</div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="tp-panel-sub">Latest actions recorded in SQLite</div>',
                unsafe_allow_html=True,
            )
            if not recent_logs:
                st.caption("No activity recorded yet.")
            else:
                for entry in recent_logs:
                    render_activity_row(entry)


# ------------------------------------------------------------------
# 2. AI Agent Page
# ------------------------------------------------------------------
def render_ai_agent(db: Database, agent: TaskPilotAgent) -> None:
    mode_badge_label = (
        f"Live Gemini Mode · {agent.model_name}"
        if agent.is_live_mode
        else "Demo Mode · Deterministic Planner (No API key required)"
    )
    st.markdown(
        f"""
        <div class="tp-page-header">
            <span class="tp-greeting-pill">{html.escape(mode_badge_label)}</span>
            <h1 class="tp-page-title">AI Goal Planner & Task Assistant</h1>
            <p class="tp-page-subtitle">
                Turn natural-language goals into a 4-phase execution roadmap, review every proposed task, or run bounded tool queries.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_plan, tab_chat = st.tabs(["✨ Goal-to-Plan Studio", "🤖 Bounded Agent Assistant"])

    # --- Tab 1: Goal-to-Plan Studio ---
    with tab_plan:
        with st.container(border=True):
            st.markdown("**Suggested Goal Prompts**")
            ex1, ex2, ex3, ex4 = st.columns(4)
            if ex1.button("Amazon SDE (30d)", width="stretch", key="ex_amazon"):
                st.session_state["goal_input_box"] = "Help me prepare for an Amazon SDE interview in 30 days."
            if ex2.button("Portfolio MVP (14d)", width="stretch", key="ex_port"):
                st.session_state["goal_input_box"] = "Build and launch my developer portfolio website in 14 days."
            if ex3.button("AWS Cert (21d)", width="stretch", key="ex_aws"):
                st.session_state["goal_input_box"] = "Study and pass the AWS Cloud Practitioner exam in 21 days."
            if ex4.button("5K Run Plan (30d)", width="stretch", key="ex_run"):
                st.session_state["goal_input_box"] = "Train consistently to run a 5K race in 30 days."

            goal_text = st.text_area(
                "Describe what you want to achieve",
                key="goal_input_box",
                height=105,
                placeholder="Example: Help me prepare for an Amazon SDE interview in 30 days working 2 hours a day.",
            )

            opt1, opt2, opt3 = st.columns([1.2, 1.2, 1])
            with opt1:
                use_custom_target = st.checkbox("Set explicit target date", value=False, key="use_custom_target")
                target_date_val = st.date_input(
                    "Target completion date",
                    value=date.today() + timedelta(days=30),
                    min_value=date.today() + timedelta(days=1),
                    disabled=not use_custom_target,
                    key="goal_target_date",
                )
            with opt2:
                selected_domain = st.selectbox(
                    "Goal Domain",
                    options=list(DOMAIN_OPTIONS.keys()),
                    format_func=lambda k: DOMAIN_OPTIONS[k],
                    key="goal_domain_select",
                )
            with opt3:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                generate_clicked = st.button("✨ Generate Plan", type="primary", width="stretch", key="btn_generate_plan")

        if generate_clicked:
            if not goal_text.strip():
                st.error("Please enter a goal description before generating a plan.")
            else:
                with st.spinner("Analyzing goal, checking SQLite memory for duplicates, and building 4-phase schedule..."):
                    try:
                        plan = agent.plan_goal(
                            goal_text,
                            allow_fallback=True,
                            target_date=target_date_val if use_custom_target else None,
                            domain=None if selected_domain == "auto" else selected_domain,
                        )
                        st.session_state["current_plan"] = plan
                        st.session_state["plan_commit_result"] = None
                    except Exception as exc:
                        st.error(f"Could not generate plan: {exc}")

        plan = st.session_state.get("current_plan")
        if plan is not None:
            st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)
            # Chat-style prompt + AI response summary
            st.markdown(
                f'<div class="tp-chat-bubble-user"><strong>Your Goal:</strong> {html.escape(plan.analysis.objective)}</div>',
                unsafe_allow_html=True,
            )

            mode_tag = (
                f"Live Gemini ({agent.model_name})"
                if plan.mode == "gemini"
                else ("Demo Mode Fallback" if plan.mode == "demo_fallback" else "Demo Mode (Deterministic)")
            )
            st.markdown(
                f"""
                <div class="tp-chat-bubble-ai">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
                        <strong>TaskPilot AI Plan · {html.escape(plan.analysis.goal_title)}</strong>
                        <span class="tp-pill tp-prio-medium">{html.escape(mode_tag)}</span>
                    </div>
                    <div style="color:#475569; margin-bottom:0.45rem;">{html.escape(plan.summary)}</div>
                    <div style="font-size:0.82rem; color:#64748B;">
                        <strong>Target:</strong> {html.escape(plan.analysis.target_date)} ({plan.analysis.duration_days} days) &nbsp;·&nbsp;
                        <strong>Domain:</strong> {html.escape(plan.analysis.domain.replace('_', ' ').title())} &nbsp;·&nbsp;
                        <strong>Constraints:</strong> {html.escape('; '.join(plan.analysis.constraints))}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if plan.mode == "demo_fallback":
                st.warning("Live Gemini API was unavailable; generated plan via Demo Mode fallback.")

            for note in plan.adjustment_notes:
                st.info(note)

            if plan.skipped_duplicates:
                st.info(
                    "Duplicate protection skipped tasks already in SQLite: "
                    + ", ".join(f"'{t}'" for t in plan.skipped_duplicates)
                )

            st.markdown("#### Four-Phase Execution Timeline")
            render_four_phase_timeline(plan)
            st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

            if not plan.proposed_tasks:
                st.warning("All tasks in this plan already exist in your SQLite workspace.")
            else:
                st.markdown("#### Review & Approve Proposed Tasks")
                selected_indices: list[int] = []
                for idx, task in enumerate(plan.proposed_tasks):
                    with st.container(border=True):
                        c_chk, c_body = st.columns([0.05, 0.95])
                        checked = c_chk.checkbox(
                            "Approve",
                            value=True,
                            key=f"approve_task_{idx}_{task.title[:20]}",
                            label_visibility="collapsed",
                        )
                        if checked:
                            selected_indices.append(idx)
                        with c_body:
                            st.markdown(
                                f"""
                                <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:0.5rem; flex-wrap:wrap;">
                                    <div style="font-weight:600; font-size:0.94rem; color:#0F172A;">
                                        {html.escape(task.title)}
                                    </div>
                                    <div>
                                        {priority_pill(task.priority)}
                                        {due_pill(task.due_date)}
                                    </div>
                                </div>
                                <div style="font-size:0.84rem; color:#475569; margin-top:0.25rem;">
                                    {html.escape(task.description)}
                                </div>
                                <div style="font-size:0.75rem; color:#6366F1; font-weight:600; margin-top:0.3rem;">
                                    {html.escape(task.phase)}
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                act1, act2, _ = st.columns([1.4, 0.9, 2.7])
                if act1.button(
                    f"✅ Approve & Create Selected ({len(selected_indices)})",
                    type="primary",
                    width="stretch",
                    key="btn_approve_create_plan",
                ):
                    if not selected_indices:
                        st.error("Select at least one task to create.")
                    else:
                        with st.spinner("Creating approved tasks in SQLite..."):
                            commit_res = agent.commit_plan(plan, selected_indices=selected_indices)
                            st.session_state["plan_commit_result"] = commit_res
                            st.session_state["current_plan"] = None
                            st.rerun()
                if act2.button("Discard Plan", width="stretch", key="btn_discard_plan"):
                    st.session_state["current_plan"] = None
                    st.rerun()

        commit_res = st.session_state.get("plan_commit_result")
        if commit_res:
            created = commit_res["created_tasks"]
            skipped = commit_res["skipped_duplicates"]
            errors = commit_res["errors"]
            st.success(
                f"Plan Approved & Saved — Goal **#{commit_res['goal']['id']}** created with "
                f"**{len(created)}** task(s) persisted in SQLite."
            )
            if skipped:
                st.info(f"Skipped {len(skipped)} duplicate(s): {', '.join(skipped)}")
            if errors:
                st.error("Errors: " + "; ".join(errors))

    # --- Tab 2: Bounded Tool-Using Agent ---
    with tab_chat:
        with st.container(border=True):
            st.markdown(
                f"**Ask TaskPilot Assistant** · Bounded to max **{MAX_AGENT_ITERATIONS}** tool iterations with allowlist validation & delete approval gating."
            )
            q1, q2, q3 = st.columns(3)
            if q1.button("Summarize progress & adjustments", width="stretch", key="q_prog"):
                st.session_state["agent_query_input"] = "Summarize my progress and suggest adjustments for overdue tasks."
            if q2.button("List high-priority tasks", width="stretch", key="q_high"):
                st.session_state["agent_query_input"] = "List my high priority tasks."
            if q3.button("Check overdue tasks", width="stretch", key="q_od"):
                st.session_state["agent_query_input"] = "Check my overdue tasks."

            prompt_text = st.text_input(
                "Instruction or question",
                key="agent_query_input",
                placeholder="e.g., Summarize my progress, Complete task #1, Reschedule task #2 to 2026-12-20, Delete task #3...",
            )
            run_clicked = st.button("Run Agent", type="primary", key="btn_run_agent")

        if run_clicked:
            if not prompt_text.strip():
                st.error("Please enter an instruction for the agent.")
            else:
                with st.spinner("Running bounded agent loop..."):
                    resp = agent.run(prompt_text)
                    st.session_state["last_agent_prompt"] = prompt_text
                    st.session_state["last_agent_response"] = resp

        last_resp = st.session_state.get("last_agent_response")
        if last_resp is not None:
            if last_resp.warning:
                st.warning(last_resp.warning)
            if last_resp.error:
                st.error(last_resp.error)

            last_prompt = st.session_state.get("last_agent_prompt", "")
            if last_prompt:
                st.markdown(
                    f'<div class="tp-chat-bubble-user">{html.escape(last_prompt)}</div>',
                    unsafe_allow_html=True,
                )

            st.markdown(
                f"""
                <div class="tp-chat-bubble-ai">
                    <div style="font-size:0.78rem; color:#64748B; margin-bottom:0.45rem;">
                        <strong>Engine:</strong> {html.escape(last_resp.mode)} &nbsp;·&nbsp;
                        <strong>Iterations:</strong> {last_resp.iterations_used} / {MAX_AGENT_ITERATIONS} &nbsp;·&nbsp;
                        <strong>Tools Executed:</strong> {len(last_resp.tool_trace)}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(last_resp.reply)

            if last_resp.pending_approvals:
                st.warning("User Approval Required Before Destructive Action")
                for pa in last_resp.pending_approvals:
                    prev = pa.task_preview
                    desc = (
                        f"Task #{prev['id']}: **{prev['title']}** (status: {prev['status']})"
                        if prev
                        else f"Arguments: `{pa.arguments}`"
                    )
                    st.markdown(f"- `{pa.tool_name}` on {desc}")

                ap1, ap2, _ = st.columns([1.2, 1, 2.8])
                if ap1.button("Approve & Execute", type="primary", width="stretch", key="btn_ap_exec"):
                    approved_list = [
                        {"tool_name": pa.tool_name, "arguments": pa.arguments}
                        for pa in last_resp.pending_approvals
                    ]
                    approved_resp = agent.run(last_prompt, approved_actions=approved_list)
                    st.session_state["last_agent_response"] = approved_resp
                    st.rerun()
                if ap2.button("Reject Action", width="stretch", key="btn_ap_reject"):
                    st.session_state["last_agent_response"] = None
                    st.info("Action cancelled. No database records were modified.")

            if last_resp.tool_trace:
                with st.expander("Tool Execution Trace", expanded=False):
                    for step in last_resp.tool_trace:
                        st.markdown(
                            f"**Iteration {step.iteration}** — `{step.tool_name}({step.arguments})`"
                        )
                        st.json(step.result)


# ------------------------------------------------------------------
# 3. My Tasks Page
# ------------------------------------------------------------------
def _sort_tasks(tasks: list[dict[str, Any]], sort_by: str) -> list[dict[str, Any]]:
    prio_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    if sort_by == "Due Date (Soonest)":
        return sorted(
            tasks,
            key=lambda t: (
                t["status"] == "completed",
                t["due_date"] is None,
                t["due_date"] or "9999-12-31",
                prio_rank.get(t["priority"], 9),
                t["id"],
            ),
        )
    if sort_by == "Due Date (Latest)":
        return sorted(
            tasks,
            key=lambda t: (
                t["due_date"] is None,
                t["due_date"] or "0000-00-00",
                t["id"],
            ),
            reverse=True,
        )
    if sort_by == "Priority (Highest)":
        return sorted(
            tasks,
            key=lambda t: (
                t["status"] == "completed",
                prio_rank.get(t["priority"], 9),
                t["due_date"] or "9999-12-31",
                t["id"],
            ),
        )
    return sorted(tasks, key=lambda t: t["id"], reverse=True)


def render_my_tasks(db: Database, registry: ToolRegistry) -> None:
    progress = db.get_progress()

    st.markdown(
        f"""
        <div class="tp-page-header">
            <span class="tp-greeting-pill">{progress['completed_tasks']} of {progress['total_tasks']} tasks completed ({progress['completion_percentage']}%)</span>
            <h1 class="tp-page-title">My Tasks</h1>
            <p class="tp-page-subtitle">
                Search, filter, sort, complete, reopen, edit, or safely delete tasks stored in SQLite.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.progress(min(1.0, progress["completion_percentage"] / 100.0))

    with st.expander("➕ Add a New Task", expanded=False):
        with st.form("add_task_form", clear_on_submit=True):
            new_title = st.text_input("Task Title *", placeholder="e.g., Implement LRU Cache in Python")
            new_desc = st.text_area("Description", placeholder="Concrete steps, links, or acceptance criteria...")
            fc1, fc2, fc3 = st.columns(3)
            new_prio = fc1.selectbox("Priority", list(VALID_PRIORITIES), index=1)
            use_due = fc2.checkbox("Set Due Date", value=True)
            new_due = fc3.date_input("Due Date", value=date.today() + timedelta(days=3))
            if st.form_submit_button("Create Task", type="primary"):
                res = registry.execute(
                    "create_task",
                    {
                        "title": new_title,
                        "description": new_desc,
                        "priority": new_prio,
                        "due_date": new_due.isoformat() if use_due else None,
                    },
                )
                if res.get("success"):
                    st.success(f"Created task #{res['task']['id']}: '{res['task']['title']}'.")
                    st.rerun()
                else:
                    st.error(res.get("error", "Failed to create task."))

    # Filters & Sorting Bar
    default_sort = st.session_state.get("default_task_sort", SORT_OPTIONS[0])
    sort_idx = SORT_OPTIONS.index(default_sort) if default_sort in SORT_OPTIONS else 0

    f1, f2, f3, f4 = st.columns([2.2, 1.1, 1.1, 1.3])
    search_q = f1.text_input("Search", placeholder="Search title or description...")
    status_filter = f2.selectbox("Status", ["all", *VALID_STATUSES], format_func=lambda s: "All Statuses" if s == "all" else s.replace("_", " ").title())
    priority_filter = f3.selectbox("Priority", ["all", *VALID_PRIORITIES], format_func=lambda p: "All Priorities" if p == "all" else p.title())
    sort_by = f4.selectbox("Sort by", SORT_OPTIONS, index=sort_idx)

    list_res = registry.execute(
        "list_tasks",
        {
            "status": None if status_filter == "all" else status_filter,
            "priority": None if priority_filter == "all" else priority_filter,
            "search": search_q or None,
        },
    )
    tasks = _sort_tasks(list_res.get("tasks", []), sort_by)
    today_iso = date.today().isoformat()

    st.caption(f"Showing {len(tasks)} task(s)")
    if not tasks:
        render_empty_state(
            "No tasks match these filters",
            "Try clearing your search filter, or head to AI Agent to generate a goal-based task plan.",
            icon_name="check",
        )
        return

    for task in tasks:
        tid = task["id"]
        is_completed = task["status"] == "completed"
        is_overdue = (
            not is_completed
            and task["due_date"] is not None
            and task["due_date"] < today_iso
        )

        with st.container(border=True):
            left, right = st.columns([3.3, 1.7])
            with left:
                title_style = "text-decoration: line-through; color: #64748B;" if is_completed else "color: #0F172A;"
                st.markdown(
                    f"""
                    <div style="font-size:0.98rem; font-weight:600; {title_style}">
                        #{tid} · {html.escape(task['title'])}
                    </div>
                    <div style="margin:0.35rem 0;">
                        {status_pill(task['status'])}
                        {priority_pill(task['priority'])}
                        {due_pill(task['due_date'], is_overdue)}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if task["description"]:
                    st.caption(task["description"])

            with right:
                b1, b2 = st.columns(2)
                if not is_completed:
                    if b1.button("✓ Complete", key=f"complete_{tid}", type="primary", width="stretch"):
                        res = registry.execute("complete_task", {"task_id": tid})
                        if res.get("success"):
                            st.success(f"Completed task #{tid}.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Error completing task."))
                else:
                    if b1.button("↺ Reopen", key=f"reopen_{tid}", width="stretch"):
                        res = registry.execute("update_task", {"task_id": tid, "status": "pending"})
                        if res.get("success"):
                            st.info(f"Reopened task #{tid}.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Error reopening task."))

                if b2.button("Delete", key=f"del_init_{tid}", width="stretch"):
                    st.session_state[f"confirm_del_{tid}"] = True

                if st.session_state.get(f"confirm_del_{tid}"):
                    st.warning(f"Delete task #{tid} permanently?")
                    dc1, dc2 = st.columns(2)
                    if dc1.button("Confirm", key=f"del_yes_{tid}", type="primary", width="stretch"):
                        res = registry.execute("delete_task", {"task_id": tid}, approved=True)
                        st.session_state.pop(f"confirm_del_{tid}", None)
                        if res.get("success"):
                            st.success(f"Deleted task #{tid}.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Delete failed."))
                    if dc2.button("Cancel", key=f"del_no_{tid}", width="stretch"):
                        st.session_state.pop(f"confirm_del_{tid}", None)
                        st.rerun()

            with st.expander(f"Edit Task #{tid}", expanded=False):
                with st.form(f"edit_form_{tid}"):
                    e_title = st.text_input("Title", value=task["title"], key=f"et_{tid}")
                    e_desc = st.text_area("Description", value=task["description"], key=f"ed_{tid}")
                    ec1, ec2, ec3, ec4 = st.columns(4)
                    e_prio = ec1.selectbox(
                        "Priority",
                        list(VALID_PRIORITIES),
                        index=VALID_PRIORITIES.index(task["priority"]),
                        key=f"ep_{tid}",
                    )
                    e_stat = ec2.selectbox(
                        "Status",
                        list(VALID_STATUSES),
                        index=VALID_STATUSES.index(task["status"]),
                        key=f"es_{tid}",
                    )
                    e_has_due = ec3.checkbox(
                        "Has Due Date", value=task["due_date"] is not None, key=f"ehd_{tid}"
                    )
                    default_due = (
                        date.fromisoformat(task["due_date"]) if task["due_date"] else date.today()
                    )
                    e_due = ec4.date_input("Due Date", value=default_due, key=f"edue_{tid}")

                    if st.form_submit_button("Save Changes"):
                        res = registry.execute(
                            "update_task",
                            {
                                "task_id": tid,
                                "title": e_title,
                                "description": e_desc,
                                "priority": e_prio,
                                "status": e_stat,
                                "due_date": e_due.isoformat() if e_has_due else "",
                            },
                        )
                        if res.get("success"):
                            st.success(f"Updated task #{tid}.")
                            st.rerun()
                        else:
                            st.error(res.get("error", "Update failed."))


# ------------------------------------------------------------------
# 4. Activity History Page
# ------------------------------------------------------------------
def render_activity_history(db: Database) -> None:
    st.markdown(
        """
        <div class="tp-page-header">
            <span class="tp-greeting-pill">SQLite Audit Log</span>
            <h1 class="tp-page-title">Activity History</h1>
            <p class="tp-page-subtitle">
                Chronological timeline of tasks created, plans committed, completions, updates, and AI agent runs.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    all_logs = db.get_activity_logs(limit=250)
    created_cnt = sum(1 for l in all_logs if l["action"] == "task_created")
    committed_cnt = sum(1 for l in all_logs if l["action"] == "plan_committed")
    completed_cnt = sum(1 for l in all_logs if l["action"] == "task_completed")

    s1, s2, s3, s4 = st.columns(4)
    with s1:
        render_kpi_card("Logged Events", len(all_logs), "Recent audit window", "activity", "#F1F5F9", "#475569")
    with s2:
        render_kpi_card("Tasks Created", created_cnt, "task_created events", "plus", "#EEF2FF", "#4F46E5")
    with s3:
        render_kpi_card("Plans Committed", committed_cnt, "plan_committed events", "sparkles", "#F3E8FF", "#7C3AED")
    with s4:
        render_kpi_card("Tasks Completed", completed_cnt, "task_completed events", "check", "#DCFCE7", "#15803D")

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    col_f, col_l = st.columns([2, 1])
    action_types = [
        "all",
        "task_created",
        "plan_committed",
        "task_completed",
        "task_updated",
        "task_deleted",
        "plan_generated",
        "goal_created",
        "agent_run",
        "agent_error",
    ]
    selected_action = col_f.selectbox(
        "Filter by Event Type",
        action_types,
        format_func=lambda a: "All Events" if a == "all" else a.replace("_", " ").title(),
    )
    limit = col_l.slider("Max Timeline Entries", min_value=10, max_value=200, value=50, step=10)

    logs = db.get_activity_logs(limit=limit, action_filter=selected_action)
    if not logs:
        render_empty_state(
            "No activity events yet",
            "Create a task or commit an AI goal plan to populate the activity timeline.",
            icon_name="activity",
        )
        return

    for entry in logs:
        render_activity_row(entry)


# ------------------------------------------------------------------
# 5. Settings Page (Meaningful Workspace & Engine Controls)
# ------------------------------------------------------------------
def render_settings(db: Database, agent: TaskPilotAgent, registry: ToolRegistry) -> None:
    st.markdown(
        """
        <div class="tp-page-header">
            <span class="tp-greeting-pill">Workspace Configuration</span>
            <h1 class="tp-page-title">Settings</h1>
            <p class="tp-page-subtitle">
                Configure AI engine behavior, default task sorting, and inspect SQLite & tool registry health.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown("#### AI Engine & Gemini Status")
            probe = TaskPilotAgent(db=db, force_demo=False)
            if probe.has_api_key:
                st.success("`GEMINI_API_KEY` detected in environment (value hidden for security).")
                override_demo = st.toggle(
                    "Use Demo Mode (Offline Deterministic Planner)",
                    value=st.session_state.get("force_demo", False),
                    key="settings_force_demo",
                )
                if override_demo != st.session_state.get("force_demo", False):
                    st.session_state["force_demo"] = override_demo
                    st.rerun()
            else:
                st.info("No `GEMINI_API_KEY` configured. Running in zero-key **Demo Mode**.")
                st.caption("To enable Live Gemini Mode, copy `.env.example` to `.env`, set `GEMINI_API_KEY`, and restart Streamlit.")

            st.markdown(f"- **Configured Model:** `{probe.model_name}`")
            st.markdown(f"- **Bounded Agent Limit:** `{MAX_AGENT_ITERATIONS}` iterations per request")

    with c2:
        with st.container(border=True):
            st.markdown("#### Task Display Preferences")
            current_sort = st.session_state.get("default_task_sort", SORT_OPTIONS[0])
            chosen_sort = st.selectbox(
                "Default sort order in My Tasks",
                SORT_OPTIONS,
                index=SORT_OPTIONS.index(current_sort) if current_sort in SORT_OPTIONS else 0,
            )
            if chosen_sort != current_sort:
                st.session_state["default_task_sort"] = chosen_sort
                st.success(f"Default sort updated to '{chosen_sort}'.")

            prog = db.get_progress()
            st.markdown("#### Database & Allowlisted Tools")
            st.markdown(f"- **SQLite File:** `{db.db_path}`")
            st.markdown(
                f"- **Stored Records:** `{prog['total_tasks']}` tasks · `{len(db.list_goals())}` goals · `{len(db.get_activity_logs(limit=500))}` activity logs"
            )
            st.markdown(
                "- **Registered Tools:** "
                + ", ".join(f"`{name}`" for name in registry.list_tool_names())
            )
