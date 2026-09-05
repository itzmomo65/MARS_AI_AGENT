"""Explicit, bounded execution of validated plans through MARSAgent."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from mars.core.agent import MARSAgent
from mars.planning.models import Plan
from mars.planning.validator import PlanValidator
from mars.tasks.models import Task, TaskResult, TaskStatus, TaskStepResult
from mars.tools.base import PermissionLevel, ToolStatus


ConfirmationHandler = Callable[[str, dict[str, Any]], bool]


@dataclass(frozen=True)
class TaskLimits:
    max_steps: int = 20
    max_tool_calls: int = 30
    max_retries: int = 2
    max_confirmations: int = 5
    max_output_size: int = 16_384


class TaskManager:
    def __init__(self, agent: MARSAgent, validator: PlanValidator, limits: TaskLimits | None = None) -> None:
        self.agent = agent
        self.validator = validator
        self.limits = limits or TaskLimits()
        self.tasks: dict[str, Task] = {}

    def create(self, description: str, plan: Plan) -> Task:
        self.validator.validate(plan)
        if len(plan.steps) > self.limits.max_steps:
            raise ValueError("Task exceeds maximum step limit")
        task = Task(description, plan)
        task.events.append("TASK_CREATED")
        self.tasks[task.task_id] = task
        return task

    def start(self, task_id: str, confirmation: ConfirmationHandler | None = None) -> TaskResult:
        task = self._get(task_id)
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            return self._result(task)
        task.status = TaskStatus.RUNNING
        task.started_at = task.started_at or datetime.now(timezone.utc)
        task.events.append("TASK_STARTED")
        return self._run(task, confirmation)

    def resume(self, task_id: str, confirmation: ConfirmationHandler | None = None) -> TaskResult:
        task = self._get(task_id)
        if task.status != TaskStatus.WAITING_FOR_CONFIRMATION:
            raise ValueError("Only confirmation-waiting tasks can resume")
        return self.start(task_id, confirmation)

    def pause(self, task_id: str) -> TaskResult:
        task = self._get(task_id)
        if task.status == TaskStatus.RUNNING:
            task.status = TaskStatus.PAUSED
            task.events.append("TASK_PAUSED")
        return self._result(task)

    def cancel(self, task_id: str) -> TaskResult:
        task = self._get(task_id)
        task.status = TaskStatus.CANCELLED
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("TASK_CANCELLED")
        return self._result(task)

    def _run(self, task: Task, confirmation: ConfirmationHandler | None) -> TaskResult:
        calls = 0
        confirmations = 0
        while task.current_step < task.total_steps:
            if task.status != TaskStatus.RUNNING:
                return self._result(task)
            step = task.plan.steps[task.current_step]
            task.events.append("STEP_STARTED")
            tool = self.agent.registry.get(step.tool_name)
            approved = False
            if tool.permission_level == PermissionLevel.USER_CONFIRMATION:
                confirmations += 1
                if confirmations > self.limits.max_confirmations or confirmation is None:
                    task.status = TaskStatus.WAITING_FOR_CONFIRMATION
                    task.events.append("CONFIRMATION_REQUIRED")
                    return self._result(task)
                approved = confirmation(step.tool_name, tool.confirmation_metadata(step.arguments))
                if not approved:
                    task.status = TaskStatus.PAUSED
                    task.events.append("TASK_PAUSED")
                    return self._result(task)
            attempts = 0
            while True:
                attempts += 1
                calls += 1
                if calls > self.limits.max_tool_calls:
                    return self._fail(task, "Task tool-call limit reached")
                result = self.agent.execute_tool(step.tool_name, step.arguments, confirmation_approved=approved)
                task.step_results.append(TaskStepResult(step.step_id, result, attempts))
                task.events.append("TOOL_COMPLETED")
                if result.success:
                    task.current_step += 1
                    task.checkpoints.append(task.current_step)
                    break
                if attempts > self.limits.max_retries or result.status in {ToolStatus.CONFIRMATION_REQUIRED, ToolStatus.PERMISSION_DENIED}:
                    return self._fail(task, result.error or "Task step failed")
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("TASK_COMPLETED")
        return self._result(task)

    def _fail(self, task: Task, error: str) -> TaskResult:
        task.status = TaskStatus.FAILED
        task.error = error
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("STEP_FAILED")
        return self._result(task)

    def _result(self, task: Task) -> TaskResult:
        return TaskResult(task.task_id, task.status, tuple(task.step_results), task.error)

    def _get(self, task_id: str) -> Task:
        try:
            return self.tasks[task_id]
        except KeyError:
            raise KeyError(f"Unknown task: {task_id}") from None
