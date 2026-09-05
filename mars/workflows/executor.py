from dataclasses import dataclass
from datetime import datetime, timezone

from mars.tasks import TaskManager, TaskStatus
from mars.workflows.models import WorkflowDefinition, WorkflowRun, WorkflowStatus
from mars.workflows.store import SQLiteWorkflowStore


@dataclass(frozen=True)
class WorkflowLimits:
    max_steps: int = 20


class WorkflowExecutor:
    """Workflow facade: task execution and confirmations remain authoritative."""
    def __init__(self, tasks: TaskManager, store: SQLiteWorkflowStore, limits: WorkflowLimits | None = None) -> None:
        self.tasks, self.store, self.limits = tasks, store, limits or WorkflowLimits()

    def create(self, definition: WorkflowDefinition) -> WorkflowRun:
        if len(definition.plan.steps) > self.limits.max_steps: raise ValueError("Workflow exceeds maximum step limit")
        self.tasks.validator.validate(definition.plan)
        run = WorkflowRun(definition); run.events.append("WORKFLOW_CREATED"); self._save(run); return run

    def start(self, workflow_id: str, confirmation=None) -> WorkflowRun:
        run = self.get(workflow_id)
        if run.status in {WorkflowStatus.COMPLETED, WorkflowStatus.CANCELLED}: return run
        task = self.tasks.get(run.task_id) if run.task_id else self.tasks.create(run.definition.description, run.definition.plan)
        run.task_id = task.task_id; result = self.tasks.start(task.task_id, confirmation)
        run.current_step, run.checkpoints = task.current_step, list(task.checkpoints)
        run.status = WorkflowStatus(result.status.value); run.error = result.error; run.events.append("WORKFLOW_EXECUTED"); self._save(run); return run

    def cancel(self, workflow_id: str) -> WorkflowRun:
        run = self.get(workflow_id)
        if run.task_id: self.tasks.cancel(run.task_id)
        run.status = WorkflowStatus.CANCELLED; run.events.append("WORKFLOW_CANCELLED"); self._save(run); return run

    def get(self, workflow_id: str) -> WorkflowRun:
        run = self.store.get(workflow_id)
        if run is None: raise KeyError(f"Unknown workflow: {workflow_id}")
        return run
    def list(self) -> list[WorkflowRun]: return self.store.list()
    def _save(self, run: WorkflowRun) -> None:
        run.updated_at = datetime.now(timezone.utc); self.store.save(run)
