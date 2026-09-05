"""Controlled scheduler polling with persisted, inspectable service state."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
import logging
from threading import Event
from time import sleep
from typing import Callable

from mars.notifications import NotificationManager, NotificationPriority
from mars.scheduler import ScheduleStatus, SchedulerService

logger = logging.getLogger(__name__)


class ServiceState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


@dataclass(frozen=True)
class ServiceHealth:
    state: ServiceState
    last_cycle_at: str | None
    last_error: str | None
    pending_confirmations: int
    failed_or_recovery_jobs: int
    scheduler_jobs: int

    def as_dict(self) -> dict[str, object]:
        data = asdict(self); data["state"] = self.state.value; return data


class BackgroundService:
    """Foreground, opt-in loop. ``tick`` makes it deterministic and testable."""
    def __init__(self, scheduler: SchedulerService, notifications: NotificationManager | None = None, *, poll_interval_seconds: float = 30.0,
                 sleeper: Callable[[float], None] = sleep) -> None:
        if not 1 <= poll_interval_seconds <= 3600:
            raise ValueError("Service polling interval must be between 1 and 3600 seconds")
        self.scheduler, self.notifications = scheduler, notifications or NotificationManager()
        self.poll_interval_seconds, self._sleep = poll_interval_seconds, sleeper
        self.state = ServiceState.STOPPED
        self.last_cycle_at: datetime | None = None
        self.last_error: str | None = None
        self._stop = Event()

    def start(self) -> None:
        if self.state == ServiceState.RUNNING:
            return
        # Claimed/in-flight jobs are resolved by the explicit recovery command
        # or construction audit; scheduled jobs remain due work, not a backlog
        # to discard merely because this foreground loop starts a moment later.
        self._stop.clear(); self.state = ServiceState.RUNNING; self.last_error = None
        logger.info("MARS background service started")

    def stop(self) -> None:
        if self.state == ServiceState.STOPPED:
            return
        self.state = ServiceState.STOPPING; self._stop.set(); self.state = ServiceState.STOPPED
        logger.info("MARS background service stopped")

    def tick(self, now: datetime | None = None) -> list[dict]:
        if self.state != ServiceState.RUNNING:
            return []
        try:
            jobs = self.scheduler.run_due(now=now, confirmation=None)
            self.last_cycle_at = now or datetime.now(timezone.utc)
            for job in jobs:
                status = job["status"]
                if job["kind"] == "reminder":
                    self.notifications.notify("MARS reminder", job["payload"]["message"], category="reminder", related_id=job["job_id"])
                elif status == ScheduleStatus.WAITING_FOR_CONFIRMATION.value:
                    self.notifications.notify("MARS confirmation required", "A scheduled workflow is waiting for your approval.", priority=NotificationPriority.WARNING, category="confirmation", related_id=job["job_id"])
                elif status == ScheduleStatus.FAILED.value:
                    self.notifications.notify("MARS workflow failed", "A scheduled workflow failed; review its status.", priority=NotificationPriority.ERROR, category="workflow", related_id=job["job_id"])
                else:
                    self.notifications.notify("MARS workflow complete", "A scheduled workflow completed.", category="workflow", related_id=job["job_id"])
            return jobs
        except Exception as error:  # a scheduler failure must not spin or approve work
            self.last_error = str(error)[:500]; self.state = ServiceState.FAILED
            logger.exception("MARS background service cycle failed")
            self.notifications.notify("MARS service requires attention", "The background service stopped after an error.", priority=NotificationPriority.ERROR, category="service")
            return []

    def run_forever(self) -> None:
        self.start()
        try:
            while not self._stop.is_set() and self.state == ServiceState.RUNNING:
                self.tick(); self._sleep(self.poll_interval_seconds)
        except KeyboardInterrupt:
            logger.info("MARS background service interrupted")
        finally:
            self.stop()

    def health(self) -> ServiceHealth:
        jobs = self.scheduler.list()
        return ServiceHealth(self.state, self.last_cycle_at.isoformat() if self.last_cycle_at else None, self.last_error,
            sum(job["status"] == ScheduleStatus.WAITING_FOR_CONFIRMATION.value for job in jobs),
            sum(job["status"] in {ScheduleStatus.FAILED.value, "recovery_required"} for job in jobs), len(jobs))
