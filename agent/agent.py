"""TaskPilot AI Agent implementation.

Implements the bounded agent execution loop (max 5 iterations), Google Gemini
function-calling & structured-output integration, SQLite memory retrieval,
approval gating for destructive actions, and deterministic Demo Mode fallback.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from dotenv import load_dotenv

from agent.planner import (
    GoalAnalysis,
    GoalPlan,
    ProposedTask,
    build_progress_adjustments,
    deduplicate_proposed_tasks,
    generate_deterministic_plan,
    interpret_goal_deterministic,
)
from agent.tools import TOOL_SPECS, ToolRegistry
from database.db import Database, VALID_PRIORITIES, VALID_STATUSES

MAX_AGENT_ITERATIONS = 5
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
_PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here", "replace_me", "none"}


@dataclass
class ToolTraceEntry:
    """Record of a single tool invocation inside the agent loop."""

    iteration: int
    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "iteration": self.iteration,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "result": self.result,
        }


@dataclass
class PendingApproval:
    """Represents a consequential or destructive action awaiting user approval."""

    tool_name: str
    arguments: dict[str, Any]
    task_preview: dict[str, Any] | None = None
    reason: str = "User approval is required before performing this action."

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "task_preview": self.task_preview,
            "reason": self.reason,
        }


@dataclass
class AgentResponse:
    """Structured output returned by TaskPilotAgent.run()."""

    reply: str
    mode: str
    iterations_used: int
    hit_iteration_limit: bool = False
    tool_trace: list[ToolTraceEntry] = field(default_factory=list)
    pending_approvals: list[PendingApproval] = field(default_factory=list)
    proposed_plan: GoalPlan | None = None
    error: str | None = None
    warning: str | None = None


def _is_valid_configured_key(raw_key: str | None) -> bool:
    if not raw_key:
        return False
    cleaned = raw_key.strip()
    return cleaned.lower() not in _PLACEHOLDER_KEYS and len(cleaned) >= 10


class TaskPilotAgent:
    """Intelligent personal productivity agent backed by SQLite and Gemini."""

    def __init__(
        self,
        db: Database,
        api_key: str | None = None,
        model_name: str | None = None,
        force_demo: bool = False,
        client: Any | None = None,
    ) -> None:
        load_dotenv(override=False)
        self.db = db
        self.registry = ToolRegistry(db)

        env_key = os.getenv("GEMINI_API_KEY", "").strip()
        env_model = os.getenv("GEMINI_MODEL", "").strip()

        # Read Streamlit Cloud secrets when environment variables are unavailable.
        try:
            import streamlit as st

            if not env_key:
                env_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()

            if not env_model:
                env_model = str(st.secrets.get("GEMINI_MODEL", "")).strip()

        except Exception:
            pass

        chosen_key = api_key.strip() if api_key is not None else env_key
        self._api_key = chosen_key if _is_valid_configured_key(chosen_key) else ""

        self.model_name = (model_name or env_model or DEFAULT_GEMINI_MODEL).strip()
        self.force_demo = force_demo
        self._client = client

    @property
    def has_api_key(self) -> bool:
        """Return whether a non-placeholder API key is configured (without exposing it)."""
        return bool(self._api_key)

    @property
    def is_live_mode(self) -> bool:
        """Return True when Gemini client or API key is active and demo mode is not forced."""
        return (not self.force_demo) and (self._client is not None or self.has_api_key)

    def status_summary(self) -> dict[str, Any]:
        """Return safe runtime configuration status (never includes secrets)."""
        return {
            "mode": "live_gemini" if self.is_live_mode else "demo",
            "model_name": self.model_name if self.is_live_mode else "deterministic-planner",
            "has_api_key": self.has_api_key,
            "force_demo": self.force_demo,
            "max_iterations": MAX_AGENT_ITERATIONS,
            "registered_tools": self.registry.list_tool_names(),
        }

    def _sanitize_error(self, message: str) -> str:
        """Ensure API key material never leaks into logs or UI messages."""
        if self._api_key:
            return message.replace(self._api_key, "[REDACTED]")
        return message

    def _classify_gemini_error(self, exc: Exception) -> str:
        """Convert Gemini SDK / network exceptions into clear, safe user messages."""
        raw = self._sanitize_error(str(exc))
        lower = raw.lower()

        if any(k in lower for k in ("api_key_invalid", "invalid api key", "api key not valid", "401", "403", "permission_denied", "unauthenticated")):
            return "Gemini API authentication failed. Please verify GEMINI_API_KEY in your .env file."
        if any(k in lower for k in ("429", "resource_exhausted", "quota", "rate limit")):
            return "Gemini API rate limit or free-tier quota exceeded. Wait briefly or switch to Demo Mode."
        if any(k in lower for k in ("404", "not_found", "model", "unsupported")):
            return f"Configured Gemini model '{self.model_name}' is unavailable. Check GEMINI_MODEL in .env."
        if any(k in lower for k in ("timeout", "timed out", "connection", "getaddrinfo", "network", "dns", "ssl")):
            return "Network error while contacting Gemini API. Check your internet connection or use Demo Mode."
        return f"Gemini API request failed: {raw}"

    def _get_client(self) -> Any:
        """Return injected or lazily constructed google.genai.Client."""
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        from google import genai

        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _build_memory_context(self) -> str:
        """Load persistent task and progress state from SQLite as agent context."""
        progress = self.db.get_progress()
        overdue = self.db.get_overdue_tasks()
        tasks = self.db.list_tasks()[:40]

        lines = [
            f"Today's date: {date.today().isoformat()}",
            (
                f"Persistent SQLite Progress: {progress['completed_tasks']}/{progress['total_tasks']} completed "
                f"({progress['completion_percentage']}%), {progress['pending_tasks']} pending/in-progress, "
                f"{progress['overdue_tasks']} overdue."
            ),
        ]
        if overdue:
            overdue_str = "; ".join(
                f"#{t['id']} {t['title']} (due {t['due_date']}, {t['priority']})" for t in overdue[:10]
            )
            lines.append(f"Overdue tasks: {overdue_str}")
        if tasks:
            task_str = "; ".join(
                f"#{t['id']} [{t['status']}|{t['priority']}] {t['title']} (due={t['due_date'] or 'none'})"
                for t in tasks
            )
            lines.append(f"Existing tasks in SQLite: {task_str}")
        else:
            lines.append("Existing tasks in SQLite: none.")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Goal Planning & Commit
    # ------------------------------------------------------------------
    def plan_goal(
        self,
        goal_text: str,
        allow_fallback: bool = True,
        target_date: date | str | None = None,
        domain: str | None = None,
    ) -> GoalPlan:
        """Analyze a natural-language goal and propose a structured, non-duplicate task plan."""
        cleaned = " ".join((goal_text or "").strip().split())
        if not cleaned:
            raise ValueError("Please enter a goal before generating a plan.")
        if len(cleaned) > 1000:
            raise ValueError("Goal input is too long (maximum 1000 characters).")

        existing_tasks = self.db.list_tasks()

        if not self.is_live_mode:
            plan = generate_deterministic_plan(
                cleaned,
                existing_tasks=existing_tasks,
                target_date=target_date,
                domain=domain,
            )
            self.db.log_activity(
                "plan_generated",
                f"Generated Demo Mode plan '{plan.analysis.goal_title}' with {len(plan.proposed_tasks)} task(s).",
            )
            return plan

        try:
            plan = self._plan_goal_with_gemini(
                cleaned,
                existing_tasks,
                target_date=target_date,
                domain=domain,
            )
            self.db.log_activity(
                "plan_generated",
                f"Generated Gemini plan ({self.model_name}) '{plan.analysis.goal_title}' with {len(plan.proposed_tasks)} task(s).",
            )
            return plan
        except Exception as exc:
            safe_msg = self._classify_gemini_error(exc)
            self.db.log_activity("agent_error", f"Goal planning fallback triggered: {safe_msg}")
            if not allow_fallback:
                raise RuntimeError(safe_msg) from exc

            fallback_plan = generate_deterministic_plan(
                cleaned,
                existing_tasks=existing_tasks,
                target_date=target_date,
                domain=domain,
            )
            fallback_plan.mode = "demo_fallback"
            fallback_plan.adjustment_notes.insert(
                0, f"Live Gemini unavailable ({safe_msg}) — generated plan using Demo Mode fallback."
            )
            return fallback_plan

    def _plan_goal_with_gemini(
        self,
        goal_text: str,
        existing_tasks: list[dict[str, Any]],
        target_date: date | str | None = None,
        domain: str | None = None,
    ) -> GoalPlan:
        """Use Gemini structured JSON output to interpret a goal and generate realistic tasks."""
        from google.genai import types

        client = self._get_client()
        today = date.today()
        existing_titles = [t["title"] for t in existing_tasks[:50]]
        target_hint = (
            target_date.isoformat() if isinstance(target_date, date) else target_date
        )
        domain_hint = domain if domain and domain not in ("auto", "detect") else None

        prompt = (
            f"Today's date is {today.isoformat()}.\n"
            f"User goal: {goal_text}\n"
            + (f"Preferred target date: {target_hint}\n" if target_hint else "")
            + (f"Preferred domain category: {domain_hint}\n" if domain_hint else "")
            + f"Existing task titles in SQLite (DO NOT duplicate these): {json.dumps(existing_titles)}\n\n"
            "Analyze the goal and create an achievable, 4-phase, realistic task plan.\n"
            "Return ONLY valid JSON matching this exact structure:\n"
            "{\n"
            '  "goal_title": "concise title",\n'
            '  "objective": "clear objective summary",\n'
            '  "duration_days": 30,\n'
            '  "target_date": "YYYY-MM-DD",\n'
            '  "constraints": ["constraint 1"],\n'
            '  "domain": "interview_prep|learning|software_project|fitness|general",\n'
            '  "summary": "short coaching overview",\n'
            '  "phases": ["Phase 1: ...", "Phase 2: ...", "Phase 3: ...", "Phase 4: ..."],\n'
            '  "tasks": [\n'
            "    {\n"
            '      "title": "actionable task title (max 120 chars)",\n'
            '      "description": "concrete steps and acceptance criteria",\n'
            '      "priority": "low|medium|high|critical",\n'
            '      "due_date": "YYYY-MM-DD",\n'
            '      "phase": "Phase 1: ..."\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "Generate between 6 and 10 well-paced tasks organized cleanly across the 4 phases between tomorrow and target_date."
        )

        config = types.GenerateContentConfig(
            system_instruction=(
                "You are TaskPilot AI, a pragmatic personal productivity planner. "
                "Output strictly valid JSON without markdown fences."
            ),
            response_mime_type="application/json",
            temperature=0.3,
        )

        response = client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=config,
        )
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise ValueError("Gemini returned an empty planning response.")

        # Strip optional markdown code fences defensively
        if raw_text.startswith("```"):
            raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE | re.DOTALL).strip()

        payload = json.loads(raw_text)
        fallback_analysis = interpret_goal_deterministic(goal_text, reference_date=today)

        duration_days = payload.get("duration_days", fallback_analysis.duration_days)
        if not isinstance(duration_days, int) or duration_days <= 0:
            duration_days = fallback_analysis.duration_days
        duration_days = min(duration_days, 365)

        raw_target = payload.get("target_date") or (today + timedelta(days=duration_days)).isoformat()
        try:
            date.fromisoformat(str(raw_target))
            target_date = str(raw_target)
        except ValueError:
            target_date = fallback_analysis.target_date

        constraints = payload.get("constraints")
        if not isinstance(constraints, list) or not all(isinstance(c, str) for c in constraints):
            constraints = fallback_analysis.constraints

        analysis = GoalAnalysis(
            goal_title=str(payload.get("goal_title") or fallback_analysis.goal_title)[:120],
            objective=str(payload.get("objective") or goal_text),
            duration_days=duration_days,
            target_date=target_date,
            constraints=constraints or fallback_analysis.constraints,
            domain=str(payload.get("domain") or fallback_analysis.domain),
        )

        raw_tasks = payload.get("tasks") or []
        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise ValueError("Gemini plan did not contain a valid tasks list.")

        proposed: list[ProposedTask] = []
        for idx, item in enumerate(raw_tasks[:15]):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            priority = str(item.get("priority") or "medium").strip().lower()
            if priority not in VALID_PRIORITIES:
                priority = "medium"
            due_str = str(item.get("due_date") or "").strip()
            try:
                date.fromisoformat(due_str)
            except ValueError:
                offset = max(1, round((idx + 1) * duration_days / max(1, len(raw_tasks))))
                due_str = (today + timedelta(days=offset)).isoformat()

            proposed.append(
                ProposedTask(
                    title=title[:200],
                    description=str(item.get("description") or "").strip()[:2000],
                    priority=priority,
                    due_date=due_str,
                    phase=str(item.get("phase") or "Execution").strip()[:100],
                )
            )

        if not proposed:
            raise ValueError("No valid tasks parsed from Gemini response.")

        kept, skipped = deduplicate_proposed_tasks(proposed, existing_tasks)
        phases = payload.get("phases")
        if not isinstance(phases, list) or not phases:
            phases = list(dict.fromkeys(t.phase for t in kept))

        notes: list[str] = []
        if skipped:
            notes.append(f"Skipped {len(skipped)} duplicate task(s) already in SQLite.")

        return GoalPlan(
            analysis=analysis,
            summary=str(payload.get("summary") or f"Generated {len(kept)} tasks targeting {target_date}."),
            phases=[str(p) for p in phases],
            proposed_tasks=kept,
            skipped_duplicates=skipped,
            adjustment_notes=notes,
            mode="gemini",
        )

    def commit_plan(
        self,
        plan: GoalPlan,
        selected_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        """Persist an approved goal plan into SQLite using controlled create_task tools."""
        indices = (
            list(range(len(plan.proposed_tasks)))
            if selected_indices is None
            else [i for i in selected_indices if 0 <= i < len(plan.proposed_tasks)]
        )

        goal = self.db.create_goal(
            goal_title=plan.analysis.goal_title,
            goal_description=plan.analysis.objective,
            target_date=plan.analysis.target_date,
        )

        created_tasks: list[dict[str, Any]] = []
        skipped: list[str] = []
        errors: list[str] = []

        for idx in indices:
            item = plan.proposed_tasks[idx]
            result = self.registry.execute(
                "create_task",
                {
                    "title": item.title,
                    "description": item.description,
                    "priority": item.priority,
                    "due_date": item.due_date,
                    "goal_id": goal["id"],
                },
            )
            if result.get("success"):
                created_tasks.append(result["task"])
            elif result.get("duplicate"):
                skipped.append(item.title)
            else:
                errors.append(result.get("error", f"Failed to create '{item.title}'"))

        self.db.log_activity(
            "plan_committed",
            f"Committed goal #{goal['id']} '{goal['goal_title']}': created {len(created_tasks)} task(s), skipped {len(skipped)}.",
        )
        return {
            "goal": goal,
            "created_tasks": created_tasks,
            "skipped_duplicates": skipped,
            "errors": errors,
        }

    # ------------------------------------------------------------------
    # Bounded Agent Execution Loop (max 5 iterations)
    # ------------------------------------------------------------------
    @staticmethod
    def _is_action_approved(
        tool_name: str,
        arguments: dict[str, Any],
        approved_actions: list[dict[str, Any]] | None,
    ) -> bool:
        if not approved_actions:
            return False
        for item in approved_actions:
            if item.get("tool_name") == tool_name and item.get("arguments") == arguments:
                return True
        return False

    def _build_gemini_tools(self) -> list[Any]:
        """Build google.genai FunctionDeclaration tool definitions from TOOL_SPECS."""
        from google.genai import types

        declarations = [
            types.FunctionDeclaration(
                name=name,
                description=spec["description"],
                parameters_json_schema=spec["parameters"],
            )
            for name, spec in TOOL_SPECS.items()
        ]
        return [types.Tool(function_declarations=declarations)]

    @staticmethod
    def _extract_function_calls(response: Any) -> list[tuple[str, dict[str, Any]]]:
        """Extract (name, args_dict) pairs from a Gemini response object."""
        calls: list[tuple[str, dict[str, Any]]] = []
        direct_calls = getattr(response, "function_calls", None)
        if direct_calls:
            for fc in direct_calls:
                name = getattr(fc, "name", "")
                raw_args = getattr(fc, "args", None) or {}
                args = dict(raw_args) if not isinstance(raw_args, dict) else raw_args
                calls.append((name, args))
            return calls

        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    name = getattr(fc, "name", "")
                    raw_args = getattr(fc, "args", None) or {}
                    args = dict(raw_args) if not isinstance(raw_args, dict) else raw_args
                    calls.append((name, args))
        return calls

    def run(
        self,
        user_input: str,
        approved_actions: list[dict[str, Any]] | None = None,
        max_iterations: int = MAX_AGENT_ITERATIONS,
    ) -> AgentResponse:
        """Run the bounded agent execution loop (User Input -> Analysis -> Tools -> Observation -> Response)."""
        cleaned = " ".join((user_input or "").strip().split())
        if not cleaned:
            return AgentResponse(
                reply="Please provide a goal, question, or task instruction.",
                mode="demo" if not self.is_live_mode else "gemini",
                iterations_used=0,
                error="Empty input.",
            )
        if len(cleaned) > 2000:
            return AgentResponse(
                reply="Input exceeds the 2000-character limit. Please shorten your request.",
                mode="demo" if not self.is_live_mode else "gemini",
                iterations_used=0,
                error="Input too long.",
            )

        bounded_max = max(1, min(int(max_iterations), MAX_AGENT_ITERATIONS))

        if not self.is_live_mode:
            return self._run_demo_loop(
                cleaned, approved_actions=approved_actions, max_iterations=bounded_max
            )

        try:
            return self._run_gemini_loop(
                cleaned, approved_actions=approved_actions, max_iterations=bounded_max
            )
        except Exception as exc:
            safe_msg = self._classify_gemini_error(exc)
            self.db.log_activity("agent_error", f"Agent loop fallback triggered: {safe_msg}")
            demo_resp = self._run_demo_loop(
                cleaned, approved_actions=approved_actions, max_iterations=bounded_max
            )
            demo_resp.mode = "demo_fallback"
            demo_resp.warning = f"Live Gemini unavailable ({safe_msg}). Handled via Demo Mode."
            return demo_resp

    def _run_gemini_loop(
        self,
        user_input: str,
        approved_actions: list[dict[str, Any]] | None,
        max_iterations: int,
    ) -> AgentResponse:
        """Execute Gemini function-calling loop strictly bounded by max_iterations."""
        from google.genai import types

        client = self._get_client()
        tools = self._build_gemini_tools()
        memory_context = self._build_memory_context()

        system_instruction = (
            "You are TaskPilot AI, a reliable personal productivity agent.\n"
            "Rules:\n"
            "1. Only rely on facts returned by your SQLite tools and the database context below.\n"
            "2. Never invent task IDs or claim persistent memory outside the database.\n"
            "3. Never attempt arbitrary code or shell commands; use only the registered task tools.\n"
            "4. When tasks are overdue or incomplete, proactively suggest realistic schedule/priority adjustments.\n"
            "5. If a tool returns requires_approval=True, stop and ask the user for explicit approval.\n\n"
            f"Current SQLite Memory:\n{memory_context}"
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            temperature=0.2,
        )

        contents: list[Any] = [
            types.Content(role="user", parts=[types.Part.from_text(text=user_input)])
        ]

        tool_trace: list[ToolTraceEntry] = []
        pending_approvals: list[PendingApproval] = []
        iterations_used = 0
        hit_limit = False
        final_text = ""

        for iteration in range(1, max_iterations + 1):
            iterations_used = iteration
            response = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )

            function_calls = self._extract_function_calls(response)
            if not function_calls:
                final_text = (getattr(response, "text", None) or "").strip()
                break

            # Record assistant turn in conversation history
            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)

            response_parts: list[Any] = []
            for tool_name, args in function_calls:
                is_approved = self._is_action_approved(tool_name, args, approved_actions)
                result = self.registry.execute(tool_name, args, approved=is_approved)
                tool_trace.append(
                    ToolTraceEntry(
                        iteration=iteration,
                        tool_name=tool_name,
                        arguments=args,
                        result=result,
                    )
                )
                if result.get("requires_approval"):
                    pending_approvals.append(
                        PendingApproval(
                            tool_name=tool_name,
                            arguments=args,
                            task_preview=result.get("task_preview"),
                            reason=result.get("error", "User approval required."),
                        )
                    )
                response_parts.append(
                    types.Part.from_function_response(name=tool_name, response=result)
                )

            if pending_approvals:
                preview_lines = []
                for pa in pending_approvals:
                    t = pa.task_preview
                    label = f"#{t['id']} '{t['title']}'" if t else str(pa.arguments)
                    preview_lines.append(f"- `{pa.tool_name}` on {label}")
                final_text = (
                    "Approval required before proceeding with destructive action(s):\n"
                    + "\n".join(preview_lines)
                    + "\nPlease confirm whether you want me to execute this action."
                )
                break

            contents.append(types.Content(role="user", parts=response_parts))

            if iteration == max_iterations:
                hit_limit = True
                final_text = (
                    f"Reached the maximum tool iteration limit ({max_iterations}). "
                    f"Executed {len(tool_trace)} tool call(s); see tool results for details."
                )

        if not final_text:
            final_text = "Completed request."

        self.db.log_activity(
            "agent_run",
            f"Gemini agent processed request in {iterations_used} iteration(s) with {len(tool_trace)} tool call(s).",
        )
        return AgentResponse(
            reply=final_text,
            mode="gemini",
            iterations_used=iterations_used,
            hit_iteration_limit=hit_limit,
            tool_trace=tool_trace,
            pending_approvals=pending_approvals,
        )

    def _run_demo_loop(
        self,
        user_input: str,
        approved_actions: list[dict[str, Any]] | None,
        max_iterations: int,
    ) -> AgentResponse:
        """Deterministic bounded agent loop for Demo Mode without external API calls."""
        lower = user_input.lower()
        tool_trace: list[ToolTraceEntry] = []
        pending_approvals: list[PendingApproval] = []
        proposed_plan: GoalPlan | None = None
        iterations_used = 0

        def exec_step(iteration: int, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            clean_args = args or {}
            is_approved = self._is_action_approved(tool_name, clean_args, approved_actions)
            res = self.registry.execute(tool_name, clean_args, approved=is_approved)
            tool_trace.append(
                ToolTraceEntry(
                    iteration=iteration,
                    tool_name=tool_name,
                    arguments=clean_args,
                    result=res,
                )
            )
            return res

        # Intent 1: Delete task (approval-gated)
        delete_match = re.search(r"\b(?:delete|remove)\s+(?:task\s*)?#?(\d+)\b", lower)
        if delete_match:
            iterations_used = 1
            task_id = int(delete_match.group(1))
            res = exec_step(1, "delete_task", {"task_id": task_id})
            if res.get("requires_approval"):
                pending_approvals.append(
                    PendingApproval(
                        tool_name="delete_task",
                        arguments={"task_id": task_id},
                        task_preview=res.get("task_preview"),
                        reason=res.get("error", "User approval required before deleting a task."),
                    )
                )
                preview = res.get("task_preview")
                label = f"#{preview['id']} '{preview['title']}'" if preview else f"#{task_id}"
                reply = (
                    f"Confirmation required: deleting task {label} is permanent. "
                    "Approve this action to proceed."
                )
            elif res.get("success"):
                reply = f"Deleted task #{res['deleted_task_id']} ('{res['deleted_title']}')."
            else:
                reply = res.get("error", "Could not delete task.")

        # Intent 2: Complete task
        elif re.search(r"\b(?:complete|finish|done|mark)\b.*#?(\d+)\b", lower):
            iterations_used = 1
            id_match = re.search(r"#?(\d+)\b", lower)
            task_id = int(id_match.group(1))  # type: ignore[union-attr]
            res = exec_step(1, "complete_task", {"task_id": task_id})
            if res.get("success"):
                if max_iterations >= 2:
                    iterations_used = 2
                    prog = exec_step(2, "get_progress")
                    pct = prog.get("progress", {}).get("completion_percentage", 0.0)
                    reply = f"Marked task #{task_id} ('{res['task']['title']}') as completed. Overall progress is now {pct}%."
                else:
                    reply = f"Marked task #{task_id} ('{res['task']['title']}') as completed."
            else:
                reply = res.get("error", "Could not complete task.")

        # Intent 3: Update / reschedule task
        elif re.search(r"\b(?:update|reschedule|move|priority)\b.*#?(\d+)\b", lower):
            iterations_used = 1
            id_match = re.search(r"#?(\d+)\b", lower)
            task_id = int(id_match.group(1))  # type: ignore[union-attr]
            update_args: dict[str, Any] = {"task_id": task_id}

            date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", lower)
            if date_match:
                update_args["due_date"] = date_match.group(1)
            for p in VALID_PRIORITIES:
                if re.search(rf"\b{p}\b", lower):
                    update_args["priority"] = p
                    break
            for s in VALID_STATUSES:
                if s in lower:
                    update_args["status"] = s
                    break

            if len(update_args) == 1:
                reply = (
                    f"To update task #{task_id}, specify a new due date (YYYY-MM-DD), "
                    f"priority ({'/'.join(VALID_PRIORITIES)}), or status ({'/'.join(VALID_STATUSES)})."
                )
            else:
                res = exec_step(1, "update_task", update_args)
                if res.get("success"):
                    t = res["task"]
                    reply = f"Updated task #{t['id']} ('{t['title']}'): status={t['status']}, priority={t['priority']}, due={t['due_date']}."
                else:
                    reply = res.get("error", "Could not update task.")

        # Intent 4: Progress summary / overdue / adjustments
        elif any(k in lower for k in ("progress", "summary", "summarize", "overdue", "adjust", "status", "behind", "how am i doing")):
            iterations_used = 1
            prog_res = exec_step(1, "get_progress")
            overdue_res = {"overdue_tasks": []}
            list_res = {"tasks": []}
            if max_iterations >= 2:
                iterations_used = 2
                overdue_res = exec_step(2, "get_overdue_tasks")
            if max_iterations >= 3:
                iterations_used = 3
                list_res = exec_step(3, "list_tasks")

            prog = prog_res.get("progress", {})
            overdue_tasks = overdue_res.get("overdue_tasks", [])
            pending_tasks = [t for t in list_res.get("tasks", []) if t.get("status") != "completed"]
            suggestions = build_progress_adjustments(prog, overdue_tasks, pending_tasks)

            reply = (
                f"**Progress Summary:** {prog.get('completed_tasks', 0)}/{prog.get('total_tasks', 0)} "
                f"tasks completed ({prog.get('completion_percentage', 0.0)}%), "
                f"{prog.get('pending_tasks', 0)} pending/in-progress, "
                f"{prog.get('overdue_tasks', 0)} overdue.\n\n"
                "**Suggested Adjustments:**\n"
                + "\n".join(f"- {s}" for s in suggestions)
            )

        # Intent 5: List / search tasks
        elif any(k in lower for k in ("list", "show tasks", "my tasks", "what tasks")):
            iterations_used = 1
            list_args: dict[str, Any] = {}
            for p in VALID_PRIORITIES:
                if re.search(rf"\b{p}\b", lower):
                    list_args["priority"] = p
                    break
            for s in VALID_STATUSES:
                if s in lower:
                    list_args["status"] = s
                    break
            res = exec_step(1, "list_tasks", list_args)
            tasks = res.get("tasks", [])
            if not tasks:
                reply = "No matching tasks found in SQLite."
            else:
                lines = [
                    f"- #{t['id']} [{t['status']} | {t['priority']}] {t['title']} (due: {t['due_date'] or 'none'})"
                    for t in tasks[:12]
                ]
                reply = f"Found {len(tasks)} task(s):\n" + "\n".join(lines)

        # Intent 6: Goal planning (inspects SQLite memory first, proposes plan for approval)
        else:
            iterations_used = 1
            list_res = exec_step(1, "list_tasks")
            existing = list_res.get("tasks", [])
            proposed_plan = generate_deterministic_plan(user_input, existing_tasks=existing)
            self.db.log_activity(
                "plan_generated",
                f"Agent proposed Demo Mode plan '{proposed_plan.analysis.goal_title}' ({len(proposed_plan.proposed_tasks)} task(s)).",
            )
            reply = (
                f"Analyzed goal **{proposed_plan.analysis.goal_title}** "
                f"(target: {proposed_plan.analysis.target_date}, {proposed_plan.analysis.duration_days} days).\n\n"
                f"{proposed_plan.summary}\n\n"
                "Review the proposed tasks below and click **Approve & Create Tasks** to store them in SQLite."
            )

        self.db.log_activity(
            "agent_run",
            f"Demo agent processed request in {iterations_used} iteration(s) with {len(tool_trace)} tool call(s).",
        )
        return AgentResponse(
            reply=reply,
            mode="demo",
            iterations_used=iterations_used,
            hit_iteration_limit=False,
            tool_trace=tool_trace,
            pending_approvals=pending_approvals,
            proposed_plan=proposed_plan,
        )
