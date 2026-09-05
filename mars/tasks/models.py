"""Structured task execution state and results."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from mars.planning.models import Plan
from mars.tools.base import ToolResult


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_CONFIRMATION = "waiting_for_confirmation"
    PAUSED = "paused"
    FAILED = "failed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class TaskStepResult:
    step_id: str
    result: ToolResult
    attempts: int = 1


@dataclass
class Task:
    description: str
    plan: Plan
    task_id: str = field(default_factory=lambda: str(uuid4()))
    status: TaskStatus = TaskStatus.PENDING
    current_step: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    step_results: list[TaskStepResult] = field(default_factory=list)
    checkpoints: list[int] = field(default_factory=list)
    events: list[str] = field(default_factory=list)

    @property
    def total_steps(self) -> int:
        return len(self.plan.steps)


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    status: TaskStatus
    step_results: tuple[TaskStepResult, ...]
    error: str | None = None
