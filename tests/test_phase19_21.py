"""Offline coverage for persistent memory, task recovery, and desktop boundary."""

from pathlib import Path
import tempfile
import unittest

from mars.config import Settings
from mars.core.agent import MARSAgent
from mars.desktop.application import MarsApplication, create_application
from mars.desktop.server import serve
from mars.llm.manager import ProviderManager
from mars.llm.mock import MockLLMProvider
from mars.memory import Importance, MemoryCategory, MemoryRecord, SQLiteMemoryStore
from mars.planning import Plan, PlanStep, PlanValidator
from mars.tasks import SQLiteTaskStore, TaskManager, TaskStatus
from mars.tasks.manager import TaskLimits
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.builtin import create_default_registry


class RecordingTool(Tool):
    name = "record_step"
    description = "Record a safe task step."
    permission_level = PermissionLevel.SAFE
    input_schema = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}

    def __init__(self, events: list[str]) -> None:
        self.events = events

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        self.events.append(str(arguments["value"]))
        return ToolResult.success_result(self.name, arguments["value"])


class ConfirmTool(Tool):
    name = "confirm_step"
    description = "An attended task step."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {}, "required": []}

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, "approved")


class Phase19Tests(unittest.TestCase):
    def test_project_lifecycle_access_count_and_deterministic_ranking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteMemoryStore(Path(directory) / "memory.db")
            low = store.save(MemoryRecord.create("MARS notes", MemoryCategory.PROJECT, importance=Importance.LOW, project_id="mars"))
            high = store.save(MemoryRecord.create("MARS architecture", MemoryCategory.PROJECT, importance=Importance.HIGH, project_id="mars"))
            other = store.save(MemoryRecord.create("Other project", MemoryCategory.PROJECT, project_id="other"))
            found = store.search("MARS", project_id="mars")
            self.assertEqual([item.id for item in found], [high.id, low.id])
            self.assertIsNotNone(store.get(high.id).last_accessed_at)
            self.assertEqual(store.count(), 3)
            archived = store.archive(high.id)
            self.assertFalse(archived.active)
            self.assertEqual(store.count(active=False), 1)
            self.assertTrue(store.restore(high.id).active)
            self.assertTrue(store.delete(other.id))


class Phase20Tests(unittest.TestCase):
    def make_manager(self, database: Path | None = None):
        events: list[str] = []
        registry = create_default_registry()
        registry.register(RecordingTool(events)); registry.register(ConfirmTool())
        store = SQLiteTaskStore(database) if database else None
        return TaskManager(MARSAgent(MockLLMProvider(), registry), PlanValidator(registry), TaskLimits(max_retries=1), store), events

    def test_dependency_order_and_persisted_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.db"
            manager, events = self.make_manager(path)
            task = manager.create("ordered", Plan((
                PlanStep("second", "record_step", {"value": "second"}, depends_on=("first",)),
                PlanStep("first", "record_step", {"value": "first"}),
            )))
            self.assertEqual(manager.start(task.task_id).status, TaskStatus.COMPLETED)
            self.assertEqual(events, ["first", "second"])
            recovered, _ = self.make_manager(path)
            self.assertEqual(recovered.get(task.task_id).status, TaskStatus.COMPLETED)
            self.assertEqual(recovered.list()[0].task_id, task.task_id)

    def test_confirmation_persists_and_requires_external_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.db"
            manager, _ = self.make_manager(path)
            task = manager.create("confirm", Plan((PlanStep("one", "confirm_step", {}),)))
            self.assertEqual(manager.start(task.task_id).status, TaskStatus.WAITING_FOR_CONFIRMATION)
            recovered, _ = self.make_manager(path)
            self.assertEqual(recovered.get(task.task_id).status, TaskStatus.WAITING_FOR_CONFIRMATION)
            self.assertEqual(recovered.resume(task.task_id, lambda _name, _details: True).status, TaskStatus.COMPLETED)

    def test_timeout_is_bounded(self) -> None:
        manager, _ = self.make_manager()
        manager.limits = TaskLimits(max_execution_seconds=-1)
        task = manager.create("timeout", Plan((PlanStep("one", "record_step", {"value": "x"}),)))
        self.assertEqual(manager.start(task.task_id).status, TaskStatus.FAILED)

    def test_interrupted_task_is_paused_without_replaying_a_tool(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.db"
            manager, _ = self.make_manager(path)
            task = manager.create("recover", Plan((PlanStep("one", "record_step", {"value": "x"}),)))
            task.status = TaskStatus.RUNNING
            manager._save(task)
            recovered, events = self.make_manager(path)
            restored = recovered.get(task.task_id)
            self.assertEqual(restored.status, TaskStatus.PAUSED)
            self.assertIn("TASK_RECOVERY_PAUSED", restored.events)
            self.assertEqual(events, [])


class Phase21Tests(unittest.TestCase):
    def test_application_status_is_local_safe_and_server_refuses_public_bind(self) -> None:
        registry = create_default_registry()
        agent = MARSAgent(MockLLMProvider(), registry)
        manager = TaskManager(agent, PlanValidator(registry))
        providers = ProviderManager(Settings(local_model="local"), local_factory=lambda _settings: MockLLMProvider())
        application = MarsApplication(Settings(local_model="local"), agent, providers, manager)
        status = application.status()
        self.assertEqual(status["llm"]["active_provider"], "LOCAL")
        self.assertNotIn("key", str(status).lower())
        with self.assertRaises(ValueError):
            serve(application, host="0.0.0.0", port=0)

    def test_desktop_capability_context_does_not_describe_enabled_voice_as_text_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(data_dir=Path(directory), allowed_roots=(Path(directory),), local_model="qwen3.5:9b", voice_enabled=True, hands_free_enabled=True)
            application = create_application(settings)
            prompt = application.agent.conversation.system_prompt
            self.assertIn("local text-to-speech is available", prompt)
            self.assertIn("Do not describe MARS as text-only", prompt)


if __name__ == "__main__":
    unittest.main()
