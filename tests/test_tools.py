"""Automated tests for controlled TaskTools and ToolRegistry validation."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from agent.tools import ALLOWED_TOOLS, ToolRegistry
from database.db import Database


def test_registry_contains_all_seven_required_tools(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "tools.db"))
    expected = {
        "create_task",
        "list_tasks",
        "update_task",
        "complete_task",
        "delete_task",
        "get_progress",
        "get_overdue_tasks",
    }
    assert set(registry.list_tool_names()) == expected
    assert ALLOWED_TOOLS == expected


def test_create_list_update_complete_via_registry(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "workflow.db"))

    res_create = registry.execute(
        "create_task",
        {
            "title": "Design cache layer",
            "description": "Compare LRU and LFU eviction.",
            "priority": "high",
            "due_date": "2026-12-20",
        },
    )
    assert res_create["success"] is True
    task_id = res_create["task"]["id"]

    res_list = registry.execute("list_tasks", {"priority": "high"})
    assert res_list["success"] is True
    assert res_list["count"] == 1

    res_update = registry.execute(
        "update_task",
        {"task_id": task_id, "status": "in_progress", "priority": "critical"},
    )
    assert res_update["success"] is True
    assert res_update["task"]["status"] == "in_progress"
    assert res_update["task"]["priority"] == "critical"

    res_complete = registry.execute("complete_task", {"task_id": task_id})
    assert res_complete["success"] is True
    assert res_complete["task"]["status"] == "completed"


def test_duplicate_prevention_in_create_task(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "dup.db"))
    first = registry.execute("create_task", {"title": "Solve 5 DP problems"})
    second = registry.execute("create_task", {"title": "solve 5 dp problems"})

    assert first["success"] is True
    assert second["success"] is False
    assert second["duplicate"] is True


def test_tool_argument_validation_rejects_bad_inputs(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "validate.db"))

    # Empty title
    r1 = registry.execute("create_task", {"title": "   "})
    assert r1["success"] is False

    # Invalid priority
    r2 = registry.execute("create_task", {"title": "Valid", "priority": "urgent"})
    assert r2["success"] is False

    # Invalid date format
    r3 = registry.execute("create_task", {"title": "Valid", "due_date": "12/31/2026"})
    assert r3["success"] is False

    # Non-positive task_id or boolean task_id
    r4 = registry.execute("complete_task", {"task_id": -1})
    assert r4["success"] is False
    r5 = registry.execute("complete_task", {"task_id": True})
    assert r5["success"] is False

    # Unknown argument
    r6 = registry.execute("get_progress", {"extra_arg": 123})
    assert r6["success"] is False

    # Missing required argument
    r7 = registry.execute("update_task", {"title": "Missing ID"})
    assert r7["success"] is False


def test_unregistered_tool_is_blocked(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "allowlist.db"))

    res = registry.execute("run_shell_command", {"cmd": "dir"})
    assert res["success"] is False
    assert "not in the allowed tool registry" in res["error"]


def test_delete_task_requires_explicit_approval(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "approval.db"))
    created = registry.execute("create_task", {"title": "Temporary task"})
    task_id = created["task"]["id"]

    # Without approval
    blocked = registry.execute("delete_task", {"task_id": task_id}, approved=False)
    assert blocked["success"] is False
    assert blocked["requires_approval"] is True
    assert registry.execute("list_tasks")["count"] == 1

    # With explicit approval
    deleted = registry.execute("delete_task", {"task_id": task_id}, approved=True)
    assert deleted["success"] is True
    assert registry.execute("list_tasks")["count"] == 0


def test_invalid_task_id_handling_in_tools(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "missing_id.db"))

    r1 = registry.execute("update_task", {"task_id": 404, "title": "Updated"})
    r2 = registry.execute("complete_task", {"task_id": 404})
    r3 = registry.execute("delete_task", {"task_id": 404}, approved=True)

    assert r1["success"] is False and "not found" in r1["error"]
    assert r2["success"] is False and "not found" in r2["error"]
    assert r3["success"] is False and "not found" in r3["error"]


def test_progress_and_overdue_tools(tmp_path: Path) -> None:
    registry = ToolRegistry(Database(tmp_path / "stats.db"))
    past = (date.today() - timedelta(days=2)).isoformat()

    registry.execute("create_task", {"title": "Late item", "due_date": past})
    overdue_res = registry.execute("get_overdue_tasks")
    progress_res = registry.execute("get_progress")

    assert overdue_res["success"] is True
    assert overdue_res["count"] == 1
    assert progress_res["success"] is True
    assert progress_res["progress"]["overdue_tasks"] == 1
