"""Goal Interpreter and Planning Engine for TaskPilot AI.

Provides structured goal analysis, realistic schedule generation, duplicate
avoidance against existing SQLite tasks, and deterministic fallback planning
for Demo Mode (zero API key required).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from database.db import VALID_PRIORITIES


@dataclass
class GoalAnalysis:
    """Structured interpretation of a user's natural-language goal."""

    goal_title: str
    objective: str
    duration_days: int
    target_date: str
    constraints: list[str] = field(default_factory=list)
    domain: str = "general"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProposedTask:
    """A structured task proposed by the planning engine prior to creation."""

    title: str
    description: str
    priority: str
    due_date: str
    phase: str = "Execution"
    is_duplicate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GoalPlan:
    """Complete structured output from goal analysis + planning."""

    analysis: GoalAnalysis
    summary: str
    phases: list[str]
    proposed_tasks: list[ProposedTask]
    skipped_duplicates: list[str] = field(default_factory=list)
    adjustment_notes: list[str] = field(default_factory=list)
    mode: str = "demo"

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis": self.analysis.to_dict(),
            "summary": self.summary,
            "phases": self.phases,
            "proposed_tasks": [t.to_dict() for t in self.proposed_tasks],
            "skipped_duplicates": self.skipped_duplicates,
            "adjustment_notes": self.adjustment_notes,
            "mode": self.mode,
        }


def extract_duration_days(goal_text: str, default_days: int = 14) -> int:
    """Extract duration in days from natural language (e.g., '30 days', '2 weeks', '1 month')."""
    text = goal_text.lower()

    # Check explicit YYYY-MM-DD target date
    iso_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso_match:
        try:
            target = date.fromisoformat(iso_match.group(1))
            delta = (target - date.today()).days
            return max(1, min(delta, 365))
        except ValueError:
            pass

    day_match = re.search(r"\b(\d+)\s*(?:day|days)\b", text)
    if day_match:
        return max(1, min(int(day_match.group(1)), 365))

    week_match = re.search(r"\b(\d+)\s*(?:week|weeks)\b", text)
    if week_match:
        return max(1, min(int(week_match.group(1)) * 7, 365))

    month_match = re.search(r"\b(\d+)\s*(?:month|months)\b", text)
    if month_match:
        return max(1, min(int(month_match.group(1)) * 30, 365))

    if "weekend" in text:
        return 3
    if "today" in text or "tonight" in text:
        return 1
    if "tomorrow" in text:
        return 2

    return default_days


def extract_constraints(goal_text: str) -> list[str]:
    """Extract schedule, time-budget, and focus constraints from natural language."""
    constraints: list[str] = []
    text = goal_text.lower()

    hours_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:hour|hours|hr|hrs)\s*(?:a|per)?\s*(?:day|daily)?\b", text)
    if hours_match:
        constraints.append(f"Time budget: ~{hours_match.group(1)} hour(s)/day")

    if "weekend" in text:
        constraints.append("Schedule focus: Weekend availability")
    if "evening" in text or "after work" in text:
        constraints.append("Schedule focus: Evenings / after work")
    if "beginner" in text or "scratch" in text:
        constraints.append("Level: Beginner-friendly progression")
    if "senior" in text or "advanced" in text:
        constraints.append("Level: Senior / advanced depth")
    if "remote" in text:
        constraints.append("Context: Remote workflow")

    if not constraints:
        constraints.append("Balanced daily/multi-day milestones with realistic pacing")
    return constraints


def detect_domain(goal_text: str) -> str:
    """Classify the goal into a high-level planning domain."""
    text = goal_text.lower()
    if any(k in text for k in ("interview", "sde", "leetcode", "coding", "amazon", "google", "meta", "faang", "system design")):
        return "interview_prep"
    if any(k in text for k in ("exam", "study", "course", "certification", "aws", "learn", "python", "sql", "math")):
        return "learning"
    if any(k in text for k in ("app", "project", "build", "launch", "website", "startup", "mvp", "deploy", "portfolio")):
        return "software_project"
    if any(k in text for k in ("fitness", "workout", "run", "marathon", "weight", "gym", "health", "diet")):
        return "fitness"
    return "general"


def interpret_goal_deterministic(
    goal_text: str,
    reference_date: date | None = None,
    target_date: date | str | None = None,
    domain: str | None = None,
) -> GoalAnalysis:
    """Deterministically convert a natural-language goal into a structured GoalAnalysis."""
    cleaned = " ".join(goal_text.strip().split())
    if not cleaned:
        raise ValueError("Goal description cannot be empty.")

    today = reference_date or date.today()
    if target_date is not None:
        parsed_target = (
            date.fromisoformat(target_date.strip())
            if isinstance(target_date, str)
            else target_date
        )
        duration_days = max(1, min((parsed_target - today).days, 365))
        resolved_target = parsed_target.isoformat()
    else:
        duration_days = extract_duration_days(cleaned)
        resolved_target = (today + timedelta(days=duration_days)).isoformat()

    constraints = extract_constraints(cleaned)
    resolved_domain = (
        domain.strip().lower()
        if domain and domain.strip().lower() not in ("auto", "detect")
        else detect_domain(cleaned)
    )

    # Generate concise goal title
    title = re.sub(r"^(?:help me|i want to|please|can you|plan to)\s+", "", cleaned, flags=re.IGNORECASE)
    title = title[:1].upper() + title[1:]
    if len(title) > 90:
        title = title[:87].rstrip() + "..."

    return GoalAnalysis(
        goal_title=title,
        objective=cleaned,
        duration_days=duration_days,
        target_date=resolved_target,
        constraints=constraints,
        domain=resolved_domain,
    )


def _scale_day_offset(fraction: float, duration_days: int) -> int:
    """Map a normalized phase position [0..1] onto [1..duration_days]."""
    if duration_days <= 1:
        return 1
    offset = round(1 + fraction * (duration_days - 1))
    return max(1, min(offset, duration_days))


def _normalize_priority(value: str) -> str:
    p = (value or "medium").strip().lower()
    return p if p in VALID_PRIORITIES else "medium"


def deduplicate_proposed_tasks(
    proposed: list[ProposedTask],
    existing_tasks: list[dict[str, Any]],
) -> tuple[list[ProposedTask], list[str]]:
    """Filter out proposed tasks whose titles already exist in SQLite memory."""
    existing_titles = {t["title"].strip().lower() for t in existing_tasks if t.get("title")}
    seen_new: set[str] = set()
    kept: list[ProposedTask] = []
    skipped: list[str] = []

    for task in proposed:
        norm = task.title.strip().lower()
        if norm in existing_titles or norm in seen_new:
            skipped.append(task.title)
            continue
        seen_new.add(norm)
        kept.append(task)

    return kept, skipped


def build_progress_adjustments(
    progress: dict[str, Any],
    overdue_tasks: list[dict[str, Any]],
    pending_tasks: list[dict[str, Any]],
) -> list[str]:
    """Generate actionable adjustment recommendations based on SQLite progress state."""
    notes: list[str] = []
    total = progress.get("total_tasks", 0)
    completed = progress.get("completed_tasks", 0)
    overdue_count = len(overdue_tasks)

    if total == 0:
        notes.append("No tasks stored yet. Create a goal plan to start tracking progress.")
        return notes

    pct = progress.get("completion_percentage", 0.0)
    if overdue_count > 0:
        sample_titles = ", ".join(f"#{t['id']} '{t['title']}'" for t in overdue_tasks[:3])
        notes.append(
            f"{overdue_count} overdue task(s) detected ({sample_titles}). "
            "Recommend rescheduling non-critical overdue items by 2-3 days and tackling the highest-priority item today."
        )

    high_pending = [t for t in pending_tasks if t.get("priority") in ("critical", "high")]
    if len(high_pending) > 4:
        notes.append(
            f"You have {len(high_pending)} high/critical incomplete tasks. "
            "Consider downgrading secondary items to 'medium' priority to keep daily focus realistic."
        )

    if pct >= 80.0 and total > 0:
        notes.append(f"Strong momentum ({pct}% complete, {completed}/{total} tasks done). Focus on finishing remaining items.")
    elif pct < 30.0 and total >= 5:
        notes.append(
            f"Completion rate is {pct}% ({completed}/{total}). "
            "Try breaking large pending tasks into 30-45 minute starter steps."
        )
    elif not notes:
        notes.append(f"On track at {pct}% completion ({completed}/{total} tasks completed).")

    return notes


def generate_deterministic_plan(
    goal_text: str,
    existing_tasks: list[dict[str, Any]] | None = None,
    reference_date: date | None = None,
    target_date: date | str | None = None,
    domain: str | None = None,
) -> GoalPlan:
    """Create a realistic, domain-tailored 4-phase plan without calling external APIs (Demo Mode)."""
    today = reference_date or date.today()
    analysis = interpret_goal_deterministic(
        goal_text,
        reference_date=today,
        target_date=target_date,
        domain=domain,
    )
    existing = existing_tasks or []

    text_lower = goal_text.lower()
    is_amazon = "amazon" in text_lower

    if analysis.domain == "interview_prep":
        company_label = "Amazon " if is_amazon else ""
        phases = [
            "Phase 1: Foundations & Core Data Structures",
            "Phase 2: Algorithms & Problem Solving",
            "Phase 3: System Design & Behavioral (STAR)",
            "Phase 4: Timed Mock Interviews & Final Polish",
        ]
        templates = [
            (
                f"Audit {company_label}SDE syllabus & set study schedule",
                "Review target role expectations, weak topic areas, and allocate daily practice blocks.",
                "high",
                0.0,
                phases[0],
            ),
            (
                "Master arrays, hash maps, two-pointers & sliding window",
                "Solve 10-12 curated medium problems and document recurring patterns.",
                "high",
                0.14,
                phases[0],
            ),
            (
                "Practice trees, graphs, BFS/DFS & recursion patterns",
                "Implement traversals, shortest path, and topological sort from scratch; solve 10 problems.",
                "critical",
                0.28,
                phases[1],
            ),
            (
                "Solve dynamic programming, heaps & backtracking problems",
                "Focus on memoization vs tabulation and top-K heap patterns (8-10 problems).",
                "high",
                0.45,
                phases[1],
            ),
            (
                "Study scalable system design fundamentals",
                "Review load balancing, caching, sharding, queues, and practice 2 end-to-end designs.",
                "high",
                0.60,
                phases[2],
            ),
            (
                f"Draft 8 {company_label}Leadership Principles STAR stories".strip(),
                "Prepare structured Situation-Task-Action-Result stories covering ownership, bias for action, and dive deep.",
                "critical" if is_amazon else "high",
                0.72,
                phases[2],
            ),
            (
                "Complete 2 timed 45-minute coding & behavioral mock interviews",
                "Simulate real interview conditions with verbal explanation and complexity analysis.",
                "critical",
                0.86,
                phases[3],
            ),
            (
                "Final review of mistakes, complexity cheat sheet & rest plan",
                "Re-solve previously missed problems and review STAR story bullet points.",
                "medium",
                1.0,
                phases[3],
            ),
        ]
    elif analysis.domain == "learning":
        phases = [
            "Phase 1: Scope & Core Concepts",
            "Phase 2: Guided Practice",
            "Phase 3: Applied Mini-Project & Testing",
            "Phase 4: Review & Mastery Check",
        ]
        templates = [
            (
                f"Define curriculum & gather resources for: {analysis.goal_title[:45]}",
                "Select one primary reference, syllabus, or practice platform to avoid resource sprawl.",
                "high",
                0.0,
                phases[0],
            ),
            (
                "Study core fundamentals and summarize key concepts",
                "Take concise active-recall notes on foundational definitions and mental models.",
                "high",
                0.22,
                phases[0],
            ),
            (
                "Complete hands-on exercises on core topics",
                "Practice problems without looking at solutions first; log common errors.",
                "critical",
                0.45,
                phases[1],
            ),
            (
                "Build a small applied project or complete timed practice test",
                "Test understanding under realistic constraints and identify knowledge gaps.",
                "high",
                0.72,
                phases[2],
            ),
            (
                "Review weak areas and finalize summary cheat sheet",
                "Revisit missed questions and verify readiness against goal objectives.",
                "medium",
                1.0,
                phases[3],
            ),
        ]
    elif analysis.domain == "software_project":
        phases = [
            "Phase 1: Requirements & Architecture",
            "Phase 2: Core Implementation",
            "Phase 3: Testing & UX Polish",
            "Phase 4: Documentation & Launch",
        ]
        templates = [
            (
                f"Write MVP spec & architecture for: {analysis.goal_title[:45]}",
                "Define core user stories, data schema, and non-goals so scope stays realistic.",
                "critical",
                0.0,
                phases[0],
            ),
            (
                "Implement data layer and core business logic",
                "Build the foundational backend/storage layer with clean interfaces.",
                "high",
                0.25,
                phases[1],
            ),
            (
                "Build primary user workflow and UI components",
                "Connect end-to-end user actions with clear feedback and error handling.",
                "high",
                0.55,
                phases[1],
            ),
            (
                "Write automated tests and fix edge-case bugs",
                "Verify happy paths, invalid input handling, and persistence.",
                "critical",
                0.80,
                phases[2],
            ),
            (
                "Finalize README, setup guide, and release checklist",
                "Document installation, environment variables, and verify clean launch.",
                "medium",
                1.0,
                phases[3],
            ),
        ]
    elif analysis.domain == "fitness":
        phases = [
            "Phase 1: Baseline & Routine Setup",
            "Phase 2: Foundation Conditioning",
            "Phase 3: Progressive Overload & Endurance",
            "Phase 4: Peak Checkpoint & Recovery",
        ]
        templates = [
            (
                "Establish baseline metrics and weekly schedule",
                "Record starting measurements and block consistent workout/recovery slots.",
                "high",
                0.0,
                phases[0],
            ),
            (
                "Complete foundational form & mobility sessions",
                "Focus on proper form, hydration, and sustainable intensity.",
                "high",
                0.28,
                phases[1],
            ),
            (
                "Increase progressive overload / endurance milestone",
                "Track session outputs and adjust nutrition/sleep targets.",
                "critical",
                0.65,
                phases[2],
            ),
            (
                "Run progress checkpoint & calibrate next cycle",
                "Compare current performance against baseline and adjust target pace.",
                "medium",
                1.0,
                phases[3],
            ),
        ]
    else:
        phases = [
            "Phase 1: Clarify & Scope",
            "Phase 2: Foundation & Setup",
            "Phase 3: Deep Execution",
            "Phase 4: Review & Completion",
        ]
        templates = [
            (
                f"Define success criteria for: {analysis.goal_title[:50]}",
                "Clarify concrete deliverables, constraints, and key milestones.",
                "high",
                0.0,
                phases[0],
            ),
            (
                "Complete foundational preparation & setup",
                "Gather required tools, references, and dependencies before execution.",
                "medium",
                0.26,
                phases[1],
            ),
            (
                "Execute primary milestone #1",
                "Focus on the highest-leverage deliverable first.",
                "critical",
                0.52,
                phases[2],
            ),
            (
                "Execute primary milestone #2 and verify quality",
                "Complete remaining core work and check against success criteria.",
                "high",
                0.78,
                phases[2],
            ),
            (
                "Conduct final review and wrap up loose ends",
                "Confirm all deliverables are complete and document lessons learned.",
                "medium",
                1.0,
                phases[3],
            ),
        ]

    raw_tasks: list[ProposedTask] = []
    for title, desc, priority, frac, phase in templates:
        offset = _scale_day_offset(frac, analysis.duration_days)
        due = (today + timedelta(days=offset)).isoformat()
        raw_tasks.append(
            ProposedTask(
                title=title,
                description=desc,
                priority=_normalize_priority(priority),
                due_date=due,
                phase=phase,
            )
        )

    kept_tasks, skipped = deduplicate_proposed_tasks(raw_tasks, existing)

    adjustment_notes: list[str] = []
    if skipped:
        adjustment_notes.append(
            f"Skipped {len(skipped)} duplicate task(s) already present in your database."
        )
    if len(existing) > 0:
        active_existing = sum(1 for t in existing if t.get("status") != "completed")
        if active_existing >= 8:
            adjustment_notes.append(
                f"Memory check: You already have {active_existing} active task(s) in SQLite. "
                "Consider completing or reprioritizing older items alongside this new plan."
            )

    summary = (
        f"Generated a {analysis.duration_days}-day structured plan ({len(kept_tasks)} actionable tasks "
        f"across {len(phases)} phases, target date {analysis.target_date}) using Demo Mode deterministic planning."
    )

    return GoalPlan(
        analysis=analysis,
        summary=summary,
        phases=phases,
        proposed_tasks=kept_tasks,
        skipped_duplicates=skipped,
        adjustment_notes=adjustment_notes,
        mode="demo",
    )
