import unittest

from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.planning import Plan, PlanStep, PlanValidator
from mars.tasks import TaskManager, TaskStatus
from mars.tasks.manager import TaskLimits
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.builtin import create_default_registry


class ConfirmationTool(Tool):
    name = "confirmed_action"
    description = "A test action requiring external confirmation."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, arguments["value"])


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.registry = create_default_registry()
        self.registry.register(ConfirmationTool())
        self.agent = MARSAgent(MockLLMProvider(), self.registry)
        self.manager = TaskManager(self.agent, PlanValidator(self.registry), TaskLimits(max_retries=1))

    def test_create_complete_multistep_task_and_checkpoints(self):
        task = self.manager.create("safe workflow", Plan((
            PlanStep("one", "echo", {"message": "one"}),
            PlanStep("two", "calculator", {"expression": "2 + 2"}, depends_on=("one",)),
        )))
        result = self.manager.start(task.task_id)
        self.assertEqual(result.status, TaskStatus.COMPLETED)
        self.assertEqual(task.checkpoints, [1, 2])
        self.assertIn("TASK_COMPLETED", task.events)

    def test_confirmation_wait_and_resume(self):
        task = self.manager.create("confirmed workflow", Plan((PlanStep("one", "confirmed_action", {"value": "x"}),)))
        waiting = self.manager.start(task.task_id)
        self.assertEqual(waiting.status, TaskStatus.WAITING_FOR_CONFIRMATION)
        resumed = self.manager.resume(task.task_id, lambda _name, _details: False)
        self.assertEqual(resumed.status, TaskStatus.PAUSED)

    def test_cancel_and_invalid_plan_boundary(self):
        task = self.manager.create("cancel", Plan((PlanStep("one", "echo", {"message": "x"}),)))
        cancelled = self.manager.cancel(task.task_id)
        self.assertEqual(cancelled.status, TaskStatus.CANCELLED)
        with self.assertRaises(ValueError):
            self.manager.create("invalid", Plan((PlanStep("one", "missing", {}),)))

    def test_no_long_term_memory_side_effect(self):
        task = self.manager.create("no memory", Plan((PlanStep("one", "echo", {"message": "x"}),)))
        self.manager.start(task.task_id)
        self.assertIsNone(self.agent.memory_store)


if __name__ == "__main__": unittest.main()
