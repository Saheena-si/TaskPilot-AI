"""Automated tests for TaskPilotAgent, bounded loop, Demo Mode, and mocked Gemini responses."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from agent.agent import MAX_AGENT_ITERATIONS, TaskPilotAgent
from database.db import Database


class _FakeModels:
    """Mock replacement for client.models supporting scripted sequential responses."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._responses:
            raise RuntimeError("No more scripted fake responses.")
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


class _FakeClient:
    def __init__(self, responses: list[Any]) -> None:
        self.models = _FakeModels(responses)


def _fc_response(name: str, args: dict[str, Any]) -> Any:
    fc = SimpleNamespace(name=name, args=args)
    part = SimpleNamespace(function_call=fc)
    content = SimpleNamespace(role="model", parts=[part])
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(function_calls=[fc], candidates=[candidate], text="")


def _text_response(text: str) -> Any:
    part = SimpleNamespace(function_call=None, text=text)
    content = SimpleNamespace(role="model", parts=[part])
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(function_calls=[], candidates=[candidate], text=text)


def test_demo_mode_without_api_key_plans_and_commits_tasks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db = Database(tmp_path / "demo.db")
    agent = TaskPilotAgent(db=db, api_key="")

    assert agent.is_live_mode is False
    assert agent.has_api_key is False

    plan = agent.plan_goal("Help me prepare for an Amazon SDE interview in 30 days.")
    assert plan.mode == "demo"
    assert plan.analysis.duration_days == 30
    assert len(plan.proposed_tasks) >= 5

    committed = agent.commit_plan(plan)
    assert len(committed["created_tasks"]) == len(plan.proposed_tasks)
    assert len(db.list_tasks()) == len(plan.proposed_tasks)

    # Re-planning the same goal avoids duplicating already-stored tasks
    plan_again = agent.plan_goal("Help me prepare for an Amazon SDE interview in 30 days.")
    assert len(plan_again.proposed_tasks) == 0
    assert len(plan_again.skipped_duplicates) == len(plan.proposed_tasks)


def test_demo_mode_progress_and_overdue_adjustments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db = Database(tmp_path / "demo_prog.db")
    past = (date.today() - timedelta(days=3)).isoformat()
    db.create_task("Overdue system design drill", priority="high", due_date=past)
    t2 = db.create_task("Finished task", priority="medium")
    db.complete_task(t2["id"])

    agent = TaskPilotAgent(db=db, api_key="")
    resp = agent.run("Summarize my progress and suggest adjustments for overdue tasks")

    assert resp.mode == "demo"
    assert resp.iterations_used <= MAX_AGENT_ITERATIONS
    assert any(t.tool_name == "get_progress" for t in resp.tool_trace)
    assert any(t.tool_name == "get_overdue_tasks" for t in resp.tool_trace)
    assert "overdue" in resp.reply.lower()


def test_agent_enforces_max_five_iterations_on_infinite_tool_loop(tmp_path: Path) -> None:
    db = Database(tmp_path / "loop_limit.db")
    # Script 8 consecutive tool calls — agent must stop strictly at 5
    infinite_calls = [_fc_response("get_progress", {}) for _ in range(8)]
    fake_client = _FakeClient(infinite_calls)
    agent = TaskPilotAgent(db=db, client=fake_client)

    resp = agent.run("Check progress repeatedly", max_iterations=99)

    assert resp.iterations_used == MAX_AGENT_ITERATIONS
    assert resp.hit_iteration_limit is True
    assert len(resp.tool_trace) == MAX_AGENT_ITERATIONS
    assert len(fake_client.models.calls) == MAX_AGENT_ITERATIONS


def test_mocked_gemini_function_calling_executes_tools_and_responds(tmp_path: Path) -> None:
    db = Database(tmp_path / "mock_fc.db")
    fake_client = _FakeClient(
        [
            _fc_response(
                "create_task",
                {
                    "title": "Practice two-pointer problems",
                    "description": "Solve 6 medium LeetCode problems",
                    "priority": "high",
                    "due_date": "2026-12-20",
                },
            ),
            _fc_response("get_progress", {}),
            _text_response("Created task #1 ('Practice two-pointer problems'). You now have 1 task tracked."),
        ]
    )
    agent = TaskPilotAgent(db=db, client=fake_client)

    resp = agent.run("Add a high priority task to practice two-pointer problems by 2026-12-20")

    assert resp.mode == "gemini"
    assert resp.hit_iteration_limit is False
    assert resp.iterations_used == 3
    assert [t.tool_name for t in resp.tool_trace] == ["create_task", "get_progress"]
    assert len(db.list_tasks()) == 1
    assert "Practice two-pointer problems" in resp.reply


def test_mocked_gemini_structured_plan_goal(tmp_path: Path) -> None:
    db = Database(tmp_path / "mock_plan.db")
    payload = {
        "goal_title": "Launch Portfolio Website",
        "objective": "Design, build, and deploy portfolio in 14 days",
        "duration_days": 14,
        "target_date": (date.today() + timedelta(days=14)).isoformat(),
        "constraints": ["2 hours/day"],
        "domain": "software_project",
        "summary": "A focused 14-day shipping roadmap.",
        "phases": ["Phase 1: Design", "Phase 2: Build"],
        "tasks": [
            {
                "title": "Create wireframe and content outline",
                "description": "Sketch hero, projects, and contact sections.",
                "priority": "high",
                "due_date": (date.today() + timedelta(days=3)).isoformat(),
                "phase": "Phase 1: Design",
            },
            {
                "title": "Implement responsive site and deploy",
                "description": "Build pages and verify mobile layout.",
                "priority": "critical",
                "due_date": (date.today() + timedelta(days=12)).isoformat(),
                "phase": "Phase 2: Build",
            },
        ],
    }
    fake_client = _FakeClient([_text_response(json.dumps(payload))])
    agent = TaskPilotAgent(db=db, client=fake_client)

    plan = agent.plan_goal("Build and launch my portfolio website in 14 days")
    assert plan.mode == "gemini"
    assert plan.analysis.goal_title == "Launch Portfolio Website"
    assert len(plan.proposed_tasks) == 2


def test_mocked_gemini_unregistered_tool_is_blocked_safely(tmp_path: Path) -> None:
    db = Database(tmp_path / "blocked_tool.db")
    fake_client = _FakeClient(
        [
            _fc_response("execute_python", {"code": "import os; os.system('whoami')"}),
            _text_response("That tool is not permitted; I can only use registered task tools."),
        ]
    )
    agent = TaskPilotAgent(db=db, client=fake_client)

    resp = agent.run("Run a shell command")
    assert resp.tool_trace[0].result["success"] is False
    assert "not in the allowed tool registry" in resp.tool_trace[0].result["error"]


def test_delete_task_requires_user_approval_in_agent_loop(tmp_path: Path) -> None:
    db = Database(tmp_path / "delete_gate.db")
    task = db.create_task("Obsolete task")

    fake_client = _FakeClient([_fc_response("delete_task", {"task_id": task["id"]})])
    agent = TaskPilotAgent(db=db, client=fake_client)

    # First run without approval -> pauses and asks for confirmation
    resp_pending = agent.run(f"Delete task #{task['id']}")
    assert len(resp_pending.pending_approvals) == 1
    assert db.get_task(task["id"]) is not None

    # Second run with explicit user approval -> executes deletion
    fake_client_approved = _FakeClient(
        [
            _fc_response("delete_task", {"task_id": task["id"]}),
            _text_response(f"Deleted task #{task['id']} as approved."),
        ]
    )
    agent_approved = TaskPilotAgent(db=db, client=fake_client_approved)
    resp_done = agent_approved.run(
        f"Delete task #{task['id']}",
        approved_actions=[{"tool_name": "delete_task", "arguments": {"task_id": task["id"]}}],
    )
    assert resp_done.pending_approvals == []
    assert db.get_task(task["id"]) is None


def test_gemini_error_handling_never_leaks_api_key(tmp_path: Path) -> None:
    db = Database(tmp_path / "secret_safe.db")
    secret_key = "AIzaFakeSecretKey1234567890"
    fake_client = _FakeClient(
        [RuntimeError(f"401 API_KEY_INVALID for key {secret_key}")]
    )
    agent = TaskPilotAgent(db=db, api_key=secret_key, client=fake_client)

    plan = agent.plan_goal("Learn SQL in 7 days", allow_fallback=True)
    assert plan.mode == "demo_fallback"
    assert secret_key not in " ".join(plan.adjustment_notes)

    logs = db.get_activity_logs()
    assert all(secret_key not in entry["details"] for entry in logs)


def test_plan_goal_supports_target_date_and_domain_override_with_four_phases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db = Database(tmp_path / "override.db")
    agent = TaskPilotAgent(db=db, api_key="")

    custom_target = (date.today() + timedelta(days=20)).isoformat()
    plan = agent.plan_goal(
        "Build consistency and stamina",
        target_date=custom_target,
        domain="fitness",
    )
    assert plan.analysis.target_date == custom_target
    assert plan.analysis.duration_days == 20
    assert plan.analysis.domain == "fitness"
    assert len(plan.phases) == 4

