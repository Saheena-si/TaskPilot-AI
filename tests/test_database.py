"""Automated tests for SQLite persistence and Database operations."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from database.db import Database


def test_database_auto_initializes_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "init_test.db"
    db = Database(db_file)

    assert db_file.exists()
    assert db.list_tasks() == []
    assert db.list_goals() == []
    assert db.get_activity_logs() == []


def test_task_creation_and_retrieval(tmp_path: Path) -> None:
    db = Database(tmp_path / "tasks.db")
    created = db.create_task(
        title="Practice graph BFS and DFS",
        description="Solve 5 medium graph problems.",
        priority="high",
        due_date="2026-12-10",
    )

    assert created["id"] == 1
    assert created["title"] == "Practice graph BFS and DFS"
    assert created["priority"] == "high"
    assert created["status"] == "pending"

    fetched = db.get_task(1)
    assert fetched is not None
    assert fetched["title"] == "Practice graph BFS and DFS"

    all_tasks = db.list_tasks()
    assert len(all_tasks) == 1


def test_task_persistence_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "persist.db"
    db1 = Database(db_file)
    db1.create_goal("Prepare for SDE interview", "30-day plan", "2027-01-01")
    task = db1.create_task("Write STAR stories", priority="critical", due_date="2026-12-15")

    # Simulate application restart with a fresh Database instance
    db2 = Database(db_file)
    persisted_task = db2.get_task(task["id"])
    persisted_goals = db2.list_goals()
    logs = db2.get_activity_logs()

    assert persisted_task is not None
    assert persisted_task["title"] == "Write STAR stories"
    assert persisted_task["priority"] == "critical"
    assert len(persisted_goals) == 1
    assert persisted_goals[0]["goal_title"] == "Prepare for SDE interview"
    assert len(logs) >= 2


def test_task_update_and_completion(tmp_path: Path) -> None:
    db = Database(tmp_path / "update.db")
    task = db.create_task("Initial title", priority="low")

    updated = db.update_task(
        task["id"],
        title="Updated title",
        priority="high",
        status="in_progress",
        due_date="2026-12-20",
    )
    assert updated is not None
    assert updated["title"] == "Updated title"
    assert updated["priority"] == "high"
    assert updated["status"] == "in_progress"
    assert updated["due_date"] == "2026-12-20"

    completed = db.complete_task(task["id"])
    assert completed is not None
    assert completed["status"] == "completed"


def test_invalid_task_id_returns_none_or_false(tmp_path: Path) -> None:
    db = Database(tmp_path / "invalid.db")

    assert db.get_task(999) is None
    assert db.update_task(999, title="Nope") is None
    assert db.complete_task(999) is None
    assert db.delete_task(999) is False


def test_overdue_tasks_and_progress_calculation(tmp_path: Path) -> None:
    db = Database(tmp_path / "progress.db")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    t1 = db.create_task("Overdue task", priority="high", due_date=yesterday)
    t2 = db.create_task("Upcoming task", priority="medium", due_date=tomorrow)
    t3 = db.create_task("Completed overdue", priority="low", due_date=yesterday)
    db.complete_task(t3["id"])

    overdue = db.get_overdue_tasks()
    assert len(overdue) == 1
    assert overdue[0]["id"] == t1["id"]

    progress = db.get_progress()
    assert progress["total_tasks"] == 3
    assert progress["completed_tasks"] == 1
    assert progress["pending_tasks"] == 2
    assert progress["overdue_tasks"] == 1
    assert progress["completion_percentage"] == pytest.approx(33.3, abs=0.1)


def test_parameterized_search_handles_sql_injection_safely(tmp_path: Path) -> None:
    db = Database(tmp_path / "security.db")
    db.create_task("Legitimate task", description="Safe description")

    malicious = "'; DROP TABLE tasks; --"
    results = db.list_tasks(search=malicious)
    assert results == []
    assert len(db.list_tasks()) == 1
