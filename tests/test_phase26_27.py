"""Deterministic workflow and manual scheduler coverage; no background work."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.planning import Plan, PlanStep, PlanValidator
from mars.scheduler import SQLiteSchedulerStore, SchedulerService
from mars.tasks import SQLiteTaskStore, TaskManager
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.builtin import create_default_registry
from mars.workflows import SQLiteWorkflowStore, WorkflowDefinition, WorkflowExecutor, WorkflowStatus

class ConfirmTool(Tool):
    name="workflow_confirm"; description="confirmed"; permission_level=PermissionLevel.USER_CONFIRMATION
    input_schema={"type":"object","properties":{}}
    def execute(self, arguments, context): return ToolResult.success_result(self.name, "ok")

class Phase26_27Tests(unittest.TestCase):
    def build(self, path):
        registry=create_default_registry(); registry.register(ConfirmTool())
        tasks=TaskManager(MARSAgent(MockLLMProvider(), registry), PlanValidator(registry), store=SQLiteTaskStore(path))
        return WorkflowExecutor(tasks, SQLiteWorkflowStore(path))
    def test_workflow_validation_execution_persistence_and_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            executor=self.build(Path(temp)/"tasks.db")
            definition=WorkflowDefinition("safe", "safe", Plan((PlanStep("one","echo",{"message":"ok"}),)))
            run=executor.start(executor.create(definition).workflow_id)
            self.assertEqual(run.status, WorkflowStatus.COMPLETED); self.assertEqual(run.checkpoints,[1])
            self.assertEqual(self.build(Path(temp)/"tasks.db").get(run.workflow_id).status, WorkflowStatus.COMPLETED)
            waiting=executor.start(executor.create(WorkflowDefinition("confirm","",Plan((PlanStep("one","workflow_confirm",{}),)))).workflow_id)
            self.assertEqual(waiting.status, WorkflowStatus.WAITING_FOR_CONFIRMATION)
            with self.assertRaises(ValueError): executor.create(WorkflowDefinition("bad","",Plan((PlanStep("x","missing",{}),))))
    def test_scheduler_persistence_recurrence_cancel_and_no_confirmation_bypass(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"tasks.db"; executor=self.build(path); scheduler=SchedulerService(SQLiteSchedulerStore(path),executor,max_executions_per_run=1)
            now=datetime.now(timezone.utc); reminder=scheduler.schedule_reminder("break",now)
            self.assertEqual(scheduler.run_due(now)[0]["job_id"],reminder["job_id"])
            recurring=scheduler.schedule_reminder("daily",now,"daily"); scheduler.run_due(now); self.assertEqual(scheduler.get(recurring["job_id"])["status"],"scheduled")
            cancelled=scheduler.schedule_reminder("cancel",now+timedelta(days=1)); self.assertEqual(scheduler.cancel(cancelled["job_id"])["status"],"cancelled")
            missed=scheduler.schedule_reminder("missed",now-timedelta(minutes=1)); self.assertEqual(scheduler.recover(now)[0]["job_id"], missed["job_id"])
            workflow=executor.create(WorkflowDefinition("confirm","",Plan((PlanStep("one","workflow_confirm",{}),))))
            job=scheduler.schedule_workflow(workflow.workflow_id,now); scheduler.run_due(now)
            self.assertEqual(scheduler.get(job["job_id"])["status"],"waiting_for_confirmation")
            self.assertEqual(SchedulerService(SQLiteSchedulerStore(path),executor).get(reminder["job_id"])["status"],"completed")

if __name__ == "__main__": unittest.main()
