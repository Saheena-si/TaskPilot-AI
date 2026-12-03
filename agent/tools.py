"""Controlled Tool Registry and task management tools for TaskPilot AI.

Only explicitly registered tools in the allowlist may be executed by the agent.
All inputs are validated before touching the SQLite database, and destructive
operations require explicit user approval.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from database.db import Database, VALID_PRIORITIES, VALID_STATUSES

MAX_TITLE_LEN = 200
MAX_DESCRIPTION_LEN = 2000
MAX_SEARCH_LEN = 120


class ToolValidationError(ValueError):
    """Raised when tool arguments fail schema or constraint validation."""


def _validate_iso_date(value: Any, field_name: str = "due_date") -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ToolValidationError(f"'{field_name}' must be an ISO date string (YYYY-MM-DD).")
    cleaned = value.strip()
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ToolValidationError(
            f"'{field_name}' must be a valid YYYY-MM-DD date (got '{cleaned}')."
        ) from exc
    return cleaned


def _validate_positive_int(value: Any, field_name: str = "task_id") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ToolValidationError(f"'{field_name}' must be a positive integer.")
    return value


def _validate_nonempty_str(value: Any, field_name: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise ToolValidationError(f"'{field_name}' must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ToolValidationError(f"'{field_name}' cannot be empty.")
    if len(cleaned) > max_len:
        raise ToolValidationError(f"'{field_name}' exceeds maximum length of {max_len} characters.")
    return cleaned


def _validate_optional_str(value: Any, field_name: str, max_len: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ToolValidationError(f"'{field_name}' must be a string.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ToolValidationError(f"'{field_name}' exceeds maximum length of {max_len} characters.")
    return cleaned


def _validate_priority(value: Any) -> str:
    if not isinstance(value, str):
        raise ToolValidationError("'priority' must be a string.")
    normalized = value.strip().lower()
    if normalized not in VALID_PRIORITIES:
        raise ToolValidationError(
            f"'priority' must be one of {', '.join(VALID_PRIORITIES)} (got '{value}')."
        )
    return normalized


def _validate_status(value: Any) -> str:
    if not isinstance(value, str):
        raise ToolValidationError("'status' must be a string.")
    normalized = value.strip().lower()
    if normalized not in VALID_STATUSES:
        raise ToolValidationError(
            f"'status' must be one of {', '.join(VALID_STATUSES)} (got '{value}')."
        )
    return normalized


class TaskTools:
    """Controlled set of task management tools bound to a Database instance."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_task(
        self,
        title: str,
        description: str = "",
        priority: str = "medium",
        due_date: str | None = None,
        status: str = "pending",
        goal_id: int | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        """Create a new task after validating arguments and checking duplicates."""
        clean_title = _validate_nonempty_str(title, "title", MAX_TITLE_LEN)
        clean_desc = _validate_optional_str(description, "description", MAX_DESCRIPTION_LEN)
        clean_priority = _validate_priority(priority)
        clean_status = _validate_status(status)
        clean_due = _validate_iso_date(due_date, "due_date")

        if goal_id is not None:
            _validate_positive_int(goal_id, "goal_id")

        if not isinstance(allow_duplicate, bool):
            raise ToolValidationError("'allow_duplicate' must be a boolean.")

        if not allow_duplicate:
            existing = self.db.find_similar_tasks(clean_title)
            exact_matches = [
                t for t in existing if t["title"].strip().lower() == clean_title.lower()
            ]
            if exact_matches:
                return {
                    "success": False,
                    "duplicate": True,
                    "error": f"A task titled '{clean_title}' already exists (ID #{exact_matches[0]['id']}).",
                    "existing_task": exact_matches[0],
                }

        task = self.db.create_task(
            title=clean_title,
            description=clean_desc,
            priority=clean_priority,
            status=clean_status,
            due_date=clean_due,
            goal_id=goal_id,
        )
        return {"success": True, "task": task}

    def list_tasks(
        self,
        status: str | None = None,
        priority: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        """List tasks filtered by optional status, priority, or search text."""
        clean_status = _validate_status(status) if status is not None and status != "" else None
        clean_priority = (
            _validate_priority(priority) if priority is not None and priority != "" else None
        )
        clean_search = (
            _validate_optional_str(search, "search", MAX_SEARCH_LEN)
            if search is not None
            else None
        )
        tasks = self.db.list_tasks(
            status=clean_status,
            priority=clean_priority,
            search=clean_search or None,
        )
        return {"success": True, "count": len(tasks), "tasks": tasks}

    def update_task(
        self,
        task_id: int,
        title: str | None = None,
        description: str | None = None,
        priority: str | None = None,
        status: str | None = None,
        due_date: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing task's fields after validating task ID and arguments."""
        valid_id = _validate_positive_int(task_id, "task_id")

        clean_title = (
            _validate_nonempty_str(title, "title", MAX_TITLE_LEN) if title is not None else None
        )
        clean_desc = (
            _validate_optional_str(description, "description", MAX_DESCRIPTION_LEN)
            if description is not None
            else None
        )
        clean_priority = _validate_priority(priority) if priority is not None else None
        clean_status = _validate_status(status) if status is not None else None

        clear_due = False
        clean_due: str | None = None
        if due_date is not None:
            if due_date == "":
                clear_due = True
            else:
                clean_due = _validate_iso_date(due_date, "due_date")

        updated = self.db.update_task(
            task_id=valid_id,
            title=clean_title,
            description=clean_desc,
            priority=clean_priority,
            status=clean_status,
            due_date=clean_due,
            clear_due_date=clear_due,
        )
        if updated is None:
            return {"success": False, "error": f"Task #{valid_id} not found."}
        return {"success": True, "task": updated}

    def complete_task(self, task_id: int) -> dict[str, Any]:
        """Mark a task as completed."""
        valid_id = _validate_positive_int(task_id, "task_id")
        completed = self.db.complete_task(valid_id)
        if completed is None:
            return {"success": False, "error": f"Task #{valid_id} not found."}
        return {"success": True, "task": completed}

    def delete_task(self, task_id: int) -> dict[str, Any]:
        """Delete a task by ID (requires explicit user approval in ToolRegistry)."""
        valid_id = _validate_positive_int(task_id, "task_id")
        existing = self.db.get_task(valid_id)
        if existing is None:
            return {"success": False, "error": f"Task #{valid_id} not found."}
        deleted = self.db.delete_task(valid_id)
        if not deleted:
            return {"success": False, "error": f"Task #{valid_id} could not be deleted."}
        return {"success": True, "deleted_task_id": valid_id, "deleted_title": existing["title"]}

    def get_progress(self) -> dict[str, Any]:
        """Retrieve overall task completion metrics and priority breakdown."""
        progress = self.db.get_progress()
        return {"success": True, "progress": progress}

    def get_overdue_tasks(self) -> dict[str, Any]:
        """Retrieve all incomplete tasks whose due date has passed."""
        overdue = self.db.get_overdue_tasks()
        return {"success": True, "count": len(overdue), "overdue_tasks": overdue}


# Tool JSON-schema specifications for validation & LLM function calling
TOOL_SPECS: dict[str, dict[str, Any]] = {
    "create_task": {
        "description": "Create a new task in persistent SQLite storage. Checks for duplicates.",
        "requires_approval": False,
        "required_args": ["title"],
        "allowed_args": {"title", "description", "priority", "due_date", "status", "goal_id", "allow_duplicate"},
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short, actionable task title."},
                "description": {"type": "string", "description": "Detailed task instructions or notes."},
                "priority": {
                    "type": "string",
                    "enum": list(VALID_PRIORITIES),
                    "description": "Task priority level.",
                },
                "due_date": {
                    "type": "string",
                    "description": "Due date in YYYY-MM-DD format.",
                },
                "status": {
                    "type": "string",
                    "enum": list(VALID_STATUSES),
                    "description": "Initial status (default: pending).",
                },
            },
            "required": ["title"],
        },
    },
    "list_tasks": {
        "description": "List existing tasks with optional status, priority, or text search filters.",
        "requires_approval": False,
        "required_args": [],
        "allowed_args": {"status", "priority", "search"},
        "parameters": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "search": {"type": "string", "description": "Substring to match in title or description."},
            },
            "required": [],
        },
    },
    "update_task": {
        "description": "Update an existing task's title, description, priority, status, or due date.",
        "requires_approval": False,
        "required_args": ["task_id"],
        "allowed_args": {"task_id", "title", "description", "priority", "status", "due_date"},
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "ID of the task to update."},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "due_date": {"type": "string", "description": "YYYY-MM-DD or empty string to clear."},
            },
            "required": ["task_id"],
        },
    },
    "complete_task": {
        "description": "Mark an existing task as completed.",
        "requires_approval": False,
        "required_args": ["task_id"],
        "allowed_args": {"task_id"},
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "ID of the task to complete."},
            },
            "required": ["task_id"],
        },
    },
    "delete_task": {
        "description": "Permanently delete a task by ID. Requires explicit user approval.",
        "requires_approval": True,
        "required_args": ["task_id"],
        "allowed_args": {"task_id"},
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "ID of the task to delete."},
            },
            "required": ["task_id"],
        },
    },
    "get_progress": {
        "description": "Get current task completion statistics, counts, and percentage.",
        "requires_approval": False,
        "required_args": [],
        "allowed_args": set(),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    "get_overdue_tasks": {
        "description": "Retrieve incomplete tasks whose due date is before today.",
        "requires_approval": False,
        "required_args": [],
        "allowed_args": set(),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}

ALLOWED_TOOLS: frozenset[str] = frozenset(TOOL_SPECS.keys())


class ToolRegistry:
    """Allowlist-enforced dispatcher for TaskTools with validation and approval gating."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.tools = TaskTools(db)
        self._handlers: dict[str, Callable[..., dict[str, Any]]] = {
            "create_task": self.tools.create_task,
            "list_tasks": self.tools.list_tasks,
            "update_task": self.tools.update_task,
            "complete_task": self.tools.complete_task,
            "delete_task": self.tools.delete_task,
            "get_progress": self.tools.get_progress,
            "get_overdue_tasks": self.tools.get_overdue_tasks,
        }

    def list_tool_names(self) -> list[str]:
        """Return sorted list of registered tool names."""
        return sorted(self._handlers.keys())

    def get_tool_specs(self) -> dict[str, dict[str, Any]]:
        """Return tool specification dictionary."""
        return TOOL_SPECS

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        approved: bool = False,
    ) -> dict[str, Any]:
        """Validate and execute a registered tool safely.

        Never raises unhandled validation or execution errors to callers; returns
        structured error dictionaries instead.
        """
        if not isinstance(tool_name, str) or tool_name not in ALLOWED_TOOLS:
            return {
                "success": False,
                "error": f"Tool '{tool_name}' is not in the allowed tool registry.",
            }

        args = {} if arguments is None else arguments
        if not isinstance(args, dict):
            return {
                "success": False,
                "error": "Tool arguments must be provided as a dictionary.",
            }

        spec = TOOL_SPECS[tool_name]
        unknown_keys = set(args.keys()) - spec["allowed_args"]
        if unknown_keys:
            return {
                "success": False,
                "error": f"Unexpected argument(s) for '{tool_name}': {', '.join(sorted(unknown_keys))}.",
            }

        missing_keys = [k for k in spec["required_args"] if k not in args or args[k] is None]
        if missing_keys:
            return {
                "success": False,
                "error": f"Missing required argument(s) for '{tool_name}': {', '.join(missing_keys)}.",
            }

        if spec["requires_approval"] and not approved:
            task_preview = None
            if "task_id" in args and isinstance(args["task_id"], int) and args["task_id"] > 0:
                task_preview = self.db.get_task(args["task_id"])
            return {
                "success": False,
                "requires_approval": True,
                "pending_tool": tool_name,
                "pending_args": dict(args),
                "task_preview": task_preview,
                "error": f"User approval is required before executing '{tool_name}'.",
            }

        try:
            result = self._handlers[tool_name](**args)
            return result
        except ToolValidationError as exc:
            return {"success": False, "error": str(exc)}
        except TypeError as exc:
            return {"success": False, "error": f"Invalid arguments for '{tool_name}': {exc}"}
        except Exception as exc:  # pragma: no cover - defensive guard
            return {"success": False, "error": f"Tool execution failed: {exc}"}
