"""SQLite persistence layer for TaskPilot AI.

Manages Tasks, Goals, and Activity Logs using parameterized SQL queries
and automatic schema initialization.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

VALID_PRIORITIES = ("low", "medium", "high", "critical")
VALID_STATUSES = ("pending", "in_progress", "completed")
VALID_GOAL_STATUSES = ("active", "completed", "archived")


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_iso() -> str:
    """Return today's local date in YYYY-MM-DD format."""
    return date.today().isoformat()


class Database:
    """SQLite database manager for tasks, goals, and activity logs."""

    def __init__(self, db_path: str | Path = "taskpilot.db") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create required tables and indexes if they do not already exist."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS goals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_title TEXT NOT NULL,
                    goal_description TEXT NOT NULL DEFAULT '',
                    target_date TEXT,
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active', 'completed', 'archived')),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'medium'
                        CHECK(priority IN ('low', 'medium', 'high', 'critical')),
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending', 'in_progress', 'completed')),
                    due_date TEXT,
                    goal_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
                CREATE INDEX IF NOT EXISTS idx_tasks_priority ON tasks(priority);
                CREATE INDEX IF NOT EXISTS idx_tasks_due_date ON tasks(due_date);
                CREATE INDEX IF NOT EXISTS idx_activity_timestamp ON activity_logs(timestamp);
                """
            )

    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    # ------------------------------------------------------------------
    # Goals
    # ------------------------------------------------------------------
    def create_goal(
        self,
        goal_title: str,
        goal_description: str = "",
        target_date: str | None = None,
        status: str = "active",
    ) -> dict[str, Any]:
        """Insert a new goal and log the creation."""
        if status not in VALID_GOAL_STATUSES:
            raise ValueError(f"Invalid goal status: {status}")
        now = _utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO goals (goal_title, goal_description, target_date, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (goal_title.strip(), goal_description.strip(), target_date, status, now),
            )
            goal_id = cursor.lastrowid
            conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (None, "goal_created", f"Created goal #{goal_id}: {goal_title.strip()}", now),
            )
            row = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
        return dict(row)

    def list_goals(self, status: str | None = None) -> list[dict[str, Any]]:
        """Return all goals, optionally filtered by status."""
        with self._connect() as conn:
            if status:
                if status not in VALID_GOAL_STATUSES:
                    raise ValueError(f"Invalid goal status: {status}")
                rows = conn.execute(
                    "SELECT * FROM goals WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM goals ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    def create_task(
        self,
        title: str,
        description: str = "",
        priority: str = "medium",
        status: str = "pending",
        due_date: str | None = None,
        goal_id: int | None = None,
    ) -> dict[str, Any]:
        """Insert a new task and write an activity log entry."""
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        if priority not in VALID_PRIORITIES:
            raise ValueError(f"Invalid priority '{priority}'. Must be one of {VALID_PRIORITIES}.")
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Must be one of {VALID_STATUSES}.")

        now = _utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO tasks (title, description, priority, status, due_date, goal_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_title,
                    description.strip(),
                    priority,
                    status,
                    due_date,
                    goal_id,
                    now,
                    now,
                ),
            )
            task_id = cursor.lastrowid
            conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (
                    task_id,
                    "task_created",
                    f"Created task #{task_id}: '{clean_title}' (priority={priority}, due={due_date or 'none'})",
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        """Fetch a single task by ID."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_dict(row)

    def list_tasks(
        self,
        status: str | None = None,
        priority: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return tasks matching optional status, priority, and text search filters."""
        clauses: list[str] = []
        params: list[Any] = []

        if status:
            if status not in VALID_STATUSES:
                raise ValueError(f"Invalid status '{status}'.")
            clauses.append("status = ?")
            params.append(status)

        if priority:
            if priority not in VALID_PRIORITIES:
                raise ValueError(f"Invalid priority '{priority}'.")
            clauses.append("priority = ?")
            params.append(priority)

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append("(title LIKE ? OR description LIKE ?)")
            params.extend([pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT * FROM tasks
            {where_sql}
            ORDER BY
                CASE status WHEN 'completed' THEN 1 ELSE 0 END ASC,
                CASE WHEN due_date IS NULL THEN 1 ELSE 0 END ASC,
                due_date ASC,
                CASE priority
                    WHEN 'critical' THEN 0
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    WHEN 'low' THEN 3
                END ASC,
                id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def find_similar_tasks(self, title: str) -> list[dict[str, Any]]:
        """Retrieve existing tasks with matching or closely overlapping titles."""
        normalized = title.strip().lower()
        if not normalized:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE LOWER(TRIM(title)) = ? OR LOWER(title) LIKE ?",
                (normalized, f"%{normalized}%"),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_task(
        self,
        task_id: int,
        title: str | None = None,
        description: str | None = None,
        priority: str | None = None,
        status: str | None = None,
        due_date: str | None = None,
        clear_due_date: bool = False,
    ) -> dict[str, Any] | None:
        """Update specified fields of an existing task and log changes."""
        existing = self.get_task(task_id)
        if existing is None:
            return None

        updates: list[str] = []
        params: list[Any] = []
        changes: list[str] = []

        if title is not None:
            clean_title = title.strip()
            if not clean_title:
                raise ValueError("Task title cannot be empty.")
            updates.append("title = ?")
            params.append(clean_title)
            changes.append(f"title='{clean_title}'")

        if description is not None:
            updates.append("description = ?")
            params.append(description.strip())
            changes.append("description updated")

        if priority is not None:
            if priority not in VALID_PRIORITIES:
                raise ValueError(f"Invalid priority '{priority}'.")
            updates.append("priority = ?")
            params.append(priority)
            changes.append(f"priority={priority}")

        if status is not None:
            if status not in VALID_STATUSES:
                raise ValueError(f"Invalid status '{status}'.")
            updates.append("status = ?")
            params.append(status)
            changes.append(f"status={status}")

        if clear_due_date:
            updates.append("due_date = NULL")
            changes.append("due_date cleared")
        elif due_date is not None:
            updates.append("due_date = ?")
            params.append(due_date)
            changes.append(f"due_date={due_date}")

        if not updates:
            return existing

        now = _utc_now_iso()
        updates.append("updated_at = ?")
        params.append(now)
        params.append(task_id)

        with self._connect() as conn:
            conn.execute(
                f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, "task_updated", f"Updated task #{task_id}: {', '.join(changes)}", now),
            )
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)

    def complete_task(self, task_id: int) -> dict[str, Any] | None:
        """Mark a task as completed and log the completion."""
        existing = self.get_task(task_id)
        if existing is None:
            return None

        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET status = 'completed', updated_at = ? WHERE id = ?",
                (now, task_id),
            )
            conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, "task_completed", f"Completed task #{task_id}: '{existing['title']}'", now),
            )
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)

    def delete_task(self, task_id: int) -> bool:
        """Delete a task by ID and record the deletion in activity logs."""
        existing = self.get_task(task_id)
        if existing is None:
            return False

        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, "task_deleted", f"Deleted task #{task_id}: '{existing['title']}'", now),
            )
        return True

    def get_overdue_tasks(self, reference_date: str | None = None) -> list[dict[str, Any]]:
        """Return incomplete tasks whose due_date is strictly before reference_date (default: today)."""
        ref = reference_date or _today_iso()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status != 'completed'
                  AND due_date IS NOT NULL
                  AND due_date < ?
                ORDER BY due_date ASC, id ASC
                """,
                (ref,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_progress(self, reference_date: str | None = None) -> dict[str, Any]:
        """Compute aggregate task counts, overdue count, completion percentage, and priority breakdown."""
        ref = reference_date or _today_iso()
        with self._connect() as conn:
            rows = conn.execute("SELECT status, priority, due_date FROM tasks").fetchall()

        total = len(rows)
        completed = sum(1 for r in rows if r["status"] == "completed")
        in_progress = sum(1 for r in rows if r["status"] == "in_progress")
        pending_only = sum(1 for r in rows if r["status"] == "pending")
        pending_total = pending_only + in_progress
        overdue = sum(
            1
            for r in rows
            if r["status"] != "completed" and r["due_date"] is not None and r["due_date"] < ref
        )
        completion_pct = round((completed / total) * 100, 1) if total > 0 else 0.0

        by_priority = {p: 0 for p in VALID_PRIORITIES}
        for r in rows:
            if r["priority"] in by_priority:
                by_priority[r["priority"]] += 1

        return {
            "total_tasks": total,
            "completed_tasks": completed,
            "pending_tasks": pending_total,
            "pending_only": pending_only,
            "in_progress_tasks": in_progress,
            "overdue_tasks": overdue,
            "completion_percentage": completion_pct,
            "by_priority": by_priority,
            "reference_date": ref,
        }

    # ------------------------------------------------------------------
    # Activity Logs
    # ------------------------------------------------------------------
    def log_activity(
        self,
        action: str,
        details: str,
        task_id: int | None = None,
    ) -> dict[str, Any]:
        """Write an arbitrary agent or user action to activity_logs."""
        now = _utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO activity_logs (task_id, action, details, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, action.strip(), details.strip(), now),
            )
            row = conn.execute(
                "SELECT * FROM activity_logs WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return dict(row)

    def get_activity_logs(self, limit: int = 100, action_filter: str | None = None) -> list[dict[str, Any]]:
        """Retrieve recent activity log entries in reverse chronological order."""
        safe_limit = max(1, min(int(limit), 500))
        with self._connect() as conn:
            if action_filter and action_filter != "all":
                rows = conn.execute(
                    "SELECT * FROM activity_logs WHERE action = ? ORDER BY id DESC LIMIT ?",
                    (action_filter, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
        return [dict(r) for r in rows]
