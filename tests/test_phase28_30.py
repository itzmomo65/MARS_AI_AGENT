import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mars.notifications import InMemoryNotificationProvider, NotificationManager, NotificationPriority
from mars.scheduler import SQLiteSchedulerStore, SchedulerService, ScheduleStatus
from mars.service import BackgroundService, ServiceState


class Phase28To30Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.scheduler = SchedulerService(SQLiteSchedulerStore(Path(self.temp.name) / "tasks.db"))
        self.provider = InMemoryNotificationProvider()
        self.service = BackgroundService(self.scheduler, NotificationManager(self.provider), poll_interval_seconds=1, sleeper=lambda _: None)

    def tearDown(self): self.temp.cleanup()

    def test_service_runs_due_reminder_and_notifies(self):
        job = self.scheduler.schedule_reminder("Stand up", datetime.now(timezone.utc) - timedelta(seconds=1))
        self.service.start(); jobs = self.service.tick(); self.service.stop()
        self.assertEqual(jobs[0]["job_id"], job["job_id"])
        self.assertEqual(self.scheduler.get(job["job_id"])["status"], ScheduleStatus.COMPLETED.value)
        self.assertEqual(self.provider.notifications[0].title, "MARS reminder")
        self.assertEqual(self.service.state, ServiceState.STOPPED)

    def test_stopped_service_does_not_execute(self):
        job = self.scheduler.schedule_reminder("Later", datetime.now(timezone.utc) - timedelta(seconds=1))
        self.assertEqual(self.service.tick(), [])
        self.assertEqual(self.scheduler.get(job["job_id"])["status"], ScheduleStatus.SCHEDULED.value)

    def test_recovery_marks_claimed_execution_for_review(self):
        job = self.scheduler.schedule_reminder("Review", datetime.now(timezone.utc) - timedelta(seconds=1))
        value = self.scheduler.get(job["job_id"]); value["status"] = ScheduleStatus.RUNNING.value; self.scheduler.store.save(value)
        recovered = self.scheduler.recover()
        self.assertEqual(recovered[0]["status"], ScheduleStatus.RECOVERY_REQUIRED.value)

    def test_health_and_notification_sanitizing_are_bounded(self):
        manager = NotificationManager(self.provider, history_limit=1)
        manager.notify("Status", "api_key=not-a-secret", priority=NotificationPriority.WARNING)
        manager.notify("Second", "okay")
        self.assertEqual(len(manager.list()), 1)
        self.service.start(); health = self.service.health(); self.service.stop()
        self.assertEqual(health.state, ServiceState.RUNNING)

    def test_no_automatic_confirmation_path(self):
        self.assertIsNone(self.service.scheduler.run_due.__defaults__[1])


if __name__ == "__main__": unittest.main()
