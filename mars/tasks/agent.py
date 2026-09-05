"""Bounded request-to-plan-to-task application service.

This is deliberately thin: the planner returns data only, the validator checks
it, and TaskManager is the sole path to ToolRegistry execution.
"""

from typing import Any, Callable

from mars.planning.llm_planner import LLMPlanner
from mars.tasks.manager import ConfirmationHandler, TaskManager
from mars.tasks.models import Task, TaskResult, TaskStatus


class TaskAgent:
    def __init__(self, planner: LLMPlanner, manager: TaskManager) -> None:
        self.planner = planner
        self.manager = manager

    def create_from_request(self, request: str) -> Task:
        if not request.strip():
            raise ValueError("Task request cannot be empty")
        plan = self.planner.plan(request)
        task = self.manager.create(request, plan)
        task.status = TaskStatus.PENDING
        task.events.append("TASK_PLANNED")
        self.manager._save(task)
        return task

    def run_request(self, request: str, confirmation: ConfirmationHandler | None = None) -> TaskResult:
        task = self.create_from_request(request)
        return self.manager.start(task.task_id, confirmation)
