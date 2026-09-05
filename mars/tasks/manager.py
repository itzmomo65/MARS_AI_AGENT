"""Explicit, bounded execution of validated plans through MARSAgent."""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from time import sleep
from typing import Any, Callable

from mars.core.agent import MARSAgent
from mars.planning.models import Plan
from mars.planning.validator import PlanValidator
from mars.tasks.models import Task, TaskResult, TaskStatus, TaskStepResult
from mars.tasks.store import SQLiteTaskStore
from mars.tools.base import PermissionLevel, ToolStatus
from mars.reliability import RetryPolicy, classify_failure


ConfirmationHandler = Callable[[str, dict[str, Any]], bool]


@dataclass(frozen=True)
class TaskLimits:
    max_steps: int = 20
    max_tool_calls: int = 30
    max_retries: int = 2
    max_confirmations: int = 5
    max_output_size: int = 16_384
    max_execution_seconds: float = 300.0
    retry_backoff_seconds: float = 0.25


class TaskManager:
    def __init__(self, agent: MARSAgent, validator: PlanValidator, limits: TaskLimits | None = None, store: SQLiteTaskStore | None = None) -> None:
        self.agent = agent
        self.validator = validator
        self.limits = limits or TaskLimits()
        self.tasks: dict[str, Task] = {}
        self.store = store
        if (self.limits.max_steps <= 0 or self.limits.max_tool_calls <= 0
                or self.limits.max_retries < 0 or self.limits.max_confirmations < 0
                or self.limits.max_output_size <= 0 or self.limits.max_execution_seconds <= 0 or self.limits.retry_backoff_seconds < 0):
            raise ValueError("Task limits must be positive (retries and confirmations may be zero)")
        # A process cannot safely continue a previously in-flight tool call.
        # Preserve its checkpoint and make an explicit, attended resume possible.
        self.recover_interrupted()

    def create(self, description: str, plan: Plan) -> Task:
        self.validator.validate(plan)
        if len(plan.steps) > self.limits.max_steps:
            raise ValueError("Task exceeds maximum step limit")
        task = Task(description, plan, status=TaskStatus.CREATED)
        task.events.append("TASK_CREATED")
        self.tasks[task.task_id] = task
        self._save(task)
        return task

    def start(self, task_id: str, confirmation: ConfirmationHandler | None = None) -> TaskResult:
        task = self._get(task_id)
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            return self._result(task)
        task.status = TaskStatus.RUNNING
        task.started_at = task.started_at or datetime.now(timezone.utc)
        task.events.append("TASK_STARTED")
        self._save(task)
        return self._run(task, confirmation)

    def recover_interrupted(self) -> int:
        """Mark persisted in-flight tasks paused; never replay an unknown tool call."""
        if self.store is None:
            return 0
        recovered = 0
        for task in self.store.list():
            if task.status == TaskStatus.RUNNING:
                task.status = TaskStatus.PAUSED
                task.events.append("TASK_RECOVERY_PAUSED")
                self._save(task)
                recovered += 1
        return recovered

    def resume(self, task_id: str, confirmation: ConfirmationHandler | None = None) -> TaskResult:
        task = self._get(task_id)
        if task.status not in {TaskStatus.WAITING_FOR_CONFIRMATION, TaskStatus.PAUSED, TaskStatus.PENDING, TaskStatus.CREATED}:
            raise ValueError("Only paused, pending, or confirmation-waiting tasks can resume")
        return self.start(task_id, confirmation)

    def pause(self, task_id: str) -> TaskResult:
        task = self._get(task_id)
        if task.status == TaskStatus.RUNNING:
            task.status = TaskStatus.PAUSED
            task.events.append("TASK_PAUSED")
            self._save(task)
        return self._result(task)

    def cancel(self, task_id: str) -> TaskResult:
        task = self._get(task_id)
        task.status = TaskStatus.CANCELLED
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("TASK_CANCELLED")
        self._save(task)
        return self._result(task)

    def _run(self, task: Task, confirmation: ConfirmationHandler | None) -> TaskResult:
        calls = 0
        confirmations = 0
        deadline = task.started_at + timedelta(seconds=self.limits.max_execution_seconds)
        while task.current_step < task.total_steps:
            if task.status != TaskStatus.RUNNING:
                return self._result(task)
            if datetime.now(timezone.utc) > deadline:
                return self._fail(task, "Task execution time limit reached")
            step = self._next_step(task)
            if step is None:
                return self._fail(task, "Task dependencies could not be satisfied")
            task.events.append("STEP_STARTED")
            tool = self.agent.registry.get(step.tool_name)
            approved = False
            if tool.permission_level == PermissionLevel.USER_CONFIRMATION:
                confirmations += 1
                if confirmations > self.limits.max_confirmations or confirmation is None:
                    task.status = TaskStatus.WAITING_FOR_CONFIRMATION
                    task.pending_confirmation = {"step_id": step.step_id, "tool_name": step.tool_name, "details": tool.confirmation_metadata(step.arguments)}
                    task.events.append("CONFIRMATION_REQUIRED")
                    self._save(task)
                    return self._result(task)
                approved = confirmation(step.tool_name, tool.confirmation_metadata(step.arguments))
                if not approved:
                    task.status = TaskStatus.PAUSED
                    task.events.append("TASK_PAUSED")
                    self._save(task)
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
                    task.pending_confirmation = None
                    self._save(task)
                    break
                retryable = tool.permission_level == PermissionLevel.SAFE and result.status == ToolStatus.FAILURE
                if attempts > self.limits.max_retries or not retryable:
                    return self._fail(task, result.error or "Task step failed")
                delay = RetryPolicy(self.limits.max_retries, self.limits.retry_backoff_seconds).delay_for(attempts)
                task.events.append(f"RETRY_SCHEDULED:{classify_failure(result.error).value}")
                self._save(task)
                if delay:
                    sleep(delay)
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("TASK_COMPLETED")
        self._save(task)
        return self._result(task)

    def _fail(self, task: Task, error: str) -> TaskResult:
        task.status = TaskStatus.FAILED
        task.error = error
        task.completed_at = datetime.now(timezone.utc)
        task.events.append("STEP_FAILED")
        task.events.append(f"FAILURE_CLASSIFIED:{classify_failure(error).value}")
        self._save(task)
        return self._result(task)

    def _result(self, task: Task) -> TaskResult:
        return TaskResult(task.task_id, task.status, tuple(task.step_results), task.error)

    def _get(self, task_id: str) -> Task:
        try:
            return self.tasks[task_id]
        except KeyError:
            if self.store is not None:
                task = self.store.get(task_id)
                if task is not None:
                    self.tasks[task_id] = task
                    return task
            raise KeyError(f"Unknown task: {task_id}") from None

    def list(self) -> list[Task]:
        return self.store.list() if self.store is not None else list(self.tasks.values())

    def get(self, task_id: str) -> Task:
        return self._get(task_id)

    def _next_step(self, task: Task):
        completed = {item.step_id for item in task.step_results if item.result.success}
        for step in task.plan.steps:
            if step.step_id not in completed and set(step.depends_on).issubset(completed):
                return step
        return None

    def _save(self, task: Task) -> None:
        task.updated_at = datetime.now(timezone.utc)
        if self.store is not None:
            self.store.save(task)
