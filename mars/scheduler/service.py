from datetime import datetime, timedelta, timezone
from enum import StrEnum
from uuid import uuid4

from mars.workflows import WorkflowExecutor
from mars.scheduler.store import SQLiteSchedulerStore

class ScheduleKind(StrEnum): REMINDER="reminder"; WORKFLOW="workflow"
class ScheduleStatus(StrEnum): SCHEDULED="scheduled"; RUNNING="running"; DISABLED="disabled"; WAITING_FOR_CONFIRMATION="waiting_for_confirmation"; COMPLETED="completed"; CANCELLED="cancelled"; MISSED="missed"; FAILED="failed"; RECOVERY_REQUIRED="recovery_required"

class SchedulerService:
    """Manual, bounded due-job runner. It never starts a background thread."""
    def __init__(self, store: SQLiteSchedulerStore, workflows: WorkflowExecutor | None = None, *, max_jobs: int = 100, max_executions_per_run: int = 10) -> None:
        self.store, self.workflows, self.max_jobs, self.max_executions_per_run = store, workflows, max_jobs, max_executions_per_run
    def schedule_reminder(self, message: str, due_at: datetime, recurrence: str = "once") -> dict:
        if not message.strip() or len(message) > 2000: raise ValueError("Reminder message is invalid")
        return self._create(ScheduleKind.REMINDER, due_at, recurrence, {"message": message})
    def schedule_workflow(self, workflow_id: str, due_at: datetime, recurrence: str = "once") -> dict:
        if self.workflows is None: raise RuntimeError("Workflow execution is unavailable")
        self.workflows.get(workflow_id); return self._create(ScheduleKind.WORKFLOW, due_at, recurrence, {"workflow_id": workflow_id})
    def _create(self, kind: ScheduleKind, due_at: datetime, recurrence: str, payload: dict) -> dict:
        if len(self.store.list()) >= self.max_jobs: raise ValueError("Scheduled job limit reached")
        if due_at.tzinfo is None: raise ValueError("Schedule timestamp must be timezone-aware")
        if recurrence not in {"once", "daily", "weekly", "weekdays", "interval"}: raise ValueError("Unsupported recurrence")
        job={"job_id":str(uuid4()),"kind":kind.value,"due_at":due_at.astimezone(timezone.utc).isoformat(),"recurrence":recurrence,"payload":payload,"status":ScheduleStatus.SCHEDULED.value,"history":[]}; self.store.save(job); return job
    def list(self) -> list[dict]: return self.store.list()
    def get(self, job_id: str) -> dict:
        job=self.store.get(job_id)
        if job is None: raise KeyError(f"Unknown scheduled job: {job_id}")
        return job
    def cancel(self, job_id: str) -> dict: return self._set_status(job_id, ScheduleStatus.CANCELLED)
    def set_enabled(self, job_id: str, enabled: bool) -> dict: return self._set_status(job_id, ScheduleStatus.SCHEDULED if enabled else ScheduleStatus.DISABLED)
    def reschedule(self, job_id: str, due_at: datetime) -> dict:
        if due_at.tzinfo is None: raise ValueError("Schedule timestamp must be timezone-aware")
        job=self.get(job_id); job["due_at"]=due_at.astimezone(timezone.utc).isoformat(); job["status"]=ScheduleStatus.SCHEDULED.value; self.store.save(job); return job
    def _set_status(self, job_id: str, status: ScheduleStatus) -> dict:
        job=self.get(job_id); job["status"]=status.value; self.store.save(job); return job
    def run_due(self, now: datetime | None = None, confirmation=None) -> list[dict]:
        now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc); completed=[]
        for job in self.list():
            if len(completed)>=self.max_executions_per_run: break
            if job["status"] != ScheduleStatus.SCHEDULED.value or datetime.fromisoformat(job["due_at"]) > now: continue
            # Claim before executing. A restart never turns this unknown
            # in-flight operation back into an automatically runnable job.
            job["status"] = ScheduleStatus.RUNNING.value
            job["execution_id"] = str(uuid4())
            job["history"].append({"at": now.isoformat(), "event": "EXECUTION_CLAIMED", "execution_id": job["execution_id"]})
            self.store.save(job)
            self._run(job, now, confirmation); completed.append(job)
        return completed
    def recover(self, now: datetime | None = None) -> list[dict]:
        """Mark overdue one-time jobs missed; never replay an unattended backlog."""
        now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc); recovered=[]
        for job in self.list():
            if job["status"] == ScheduleStatus.RUNNING.value:
                job["status"] = ScheduleStatus.RECOVERY_REQUIRED.value
                job["history"].append({"at":now.isoformat(),"event":"RUNNING_ON_RECOVERY_REVIEW_REQUIRED"}); self.store.save(job); recovered.append(job)
                continue
            if job["status"] == ScheduleStatus.SCHEDULED.value and job["recurrence"] == "once" and datetime.fromisoformat(job["due_at"]) < now:
                job["status"] = ScheduleStatus.MISSED.value; job["history"].append({"at":now.isoformat(),"event":"MISSED_ON_RECOVERY"}); self.store.save(job); recovered.append(job)
        return recovered
    def _run(self, job: dict, now: datetime, confirmation) -> None:
        if job["kind"] == ScheduleKind.REMINDER.value: job["history"].append({"at":now.isoformat(),"event":"REMINDER_DUE"}); self._finish(job, now); return
        try:
            run=self.workflows.start(job["payload"]["workflow_id"], confirmation)  # type: ignore[union-attr]
            job["history"].append({"at":now.isoformat(),"event":run.status.value,"workflow_id":run.workflow_id})
            job["status"] = ScheduleStatus.WAITING_FOR_CONFIRMATION.value if run.status.value=="waiting_for_confirmation" else (ScheduleStatus.FAILED.value if run.status.value=="failed" else ScheduleStatus.COMPLETED.value)
            if job["status"] == ScheduleStatus.COMPLETED.value: self._finish(job, now)
            else: self.store.save(job)
        except Exception as error:
            job["status"] = ScheduleStatus.FAILED.value; job["history"].append({"at": now.isoformat(), "event": "SCHEDULER_EXECUTION_FAILED", "error": str(error)[:500]}); self.store.save(job)
    def _finish(self, job: dict, now: datetime) -> None:
        recurrence=job["recurrence"]
        if recurrence == "once": job["status"] = ScheduleStatus.COMPLETED.value
        else:
            due=datetime.fromisoformat(job["due_at"]); delta=timedelta(days=7 if recurrence=="weekly" else 1)
            if recurrence=="weekdays":
                delta=timedelta(days=1)
                while (due+delta).weekday() >= 5: delta += timedelta(days=1)
            job["due_at"]=(due+delta).isoformat(); job["status"]=ScheduleStatus.SCHEDULED.value
        self.store.save(job)
