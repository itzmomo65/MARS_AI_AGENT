"""Structured task execution state and results."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from mars.planning.models import Plan
from mars.tools.base import ToolResult


class TaskStatus(StrEnum):
    CREATED = "created"
    PLANNING = "planning"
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
    pending_confirmation: dict[str, Any] | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def total_steps(self) -> int:
        return len(self.plan.steps)

    def as_dict(self) -> dict[str, Any]:
        """Safe persistence payload; never includes raw model conversation."""
        return {
            "task_id": self.task_id, "description": self.description,
            "plan": self.plan.as_dict(), "status": self.status.value,
            "current_step": self.current_step, "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "updated_at": self.updated_at.isoformat(), "error": self.error,
            "checkpoints": self.checkpoints, "events": self.events,
            "pending_confirmation": self.pending_confirmation,
            # Tool output can contain file contents or other sensitive data;
            # recovery only needs outcome metadata.
            "step_results": [{
                "step_id": item.step_id, "attempts": item.attempts,
                "success": item.result.success, "status": item.result.status.value,
                "tool_name": item.result.tool_name, "error": item.result.error,
            } for item in self.step_results],
        }


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    status: TaskStatus
    step_results: tuple[TaskStepResult, ...]
    error: str | None = None
