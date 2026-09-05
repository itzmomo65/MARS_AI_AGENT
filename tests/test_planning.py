import json
from pathlib import Path
import tempfile
import unittest

from mars.filesystem import FilesystemService
from mars.llm.provider import LLMMalformedResponseError, LLMProvider
from mars.models import ChatRequest, ChatResponse, Message, Role
from mars.planning import LLMPlanner, Plan, PlanStep, PlanValidationError, PlanValidator
from mars.planning.preview import preview_plan
from mars.tools.base import Tool, ToolContext, ToolResult
from mars.tools.builtin import create_default_registry
from mars.tools.registry import ToolRegistry


class CountingTool(Tool):
    name = "count"
    description = "Count calls without side effects."
    input_schema = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}
    calls = 0

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        self.calls += 1
        return ToolResult.success_result(self.name, arguments["value"])


class StaticPlanProvider(LLMProvider):
    name = "static"
    model = "static-v1"

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    def generate(self, request: ChatRequest) -> ChatResponse:
        self.calls += 1
        return ChatResponse(Message(Role.ASSISTANT, self.content), self.name, self.model)


class PlanningStageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = create_default_registry()
        self.validator = PlanValidator(self.registry, max_steps=3, max_dependency_depth=3)

    def test_valid_plan_and_preview(self) -> None:
        plan = Plan(
            purpose="safe calculation",
            steps=(
                PlanStep("one", "calculator", {"expression": "2 + 2"}, reason="calculate"),
            ),
        )
        self.assertEqual(self.validator.validate(plan), plan)
        self.assertIn("calculator", preview_plan(plan))
        self.assertEqual(plan.status, "awaiting_execution")

    def test_unknown_tool_invalid_arguments_and_permission_mismatch(self) -> None:
        with self.assertRaises(PlanValidationError):
            self.validator.validate(Plan((PlanStep("one", "missing", {}),)))
        with self.assertRaises(PlanValidationError):
            self.validator.validate(Plan((PlanStep("one", "calculator", {"expression": 2}),)))
        with self.assertRaises(PlanValidationError):
            self.validator.validate(
                Plan((PlanStep("one", "calculator", {"expression": "2"}, permission="user_confirmation"),))
            )

    def test_dependency_validation_and_cycles(self) -> None:
        valid = Plan(
            steps=(
                PlanStep("one", "calculator", {"expression": "2"}),
                PlanStep("two", "time", {}, depends_on=("one",)),
            )
        )
        self.validator.validate(valid)
        circular = Plan(
            steps=(
                PlanStep("one", "calculator", {"expression": "2"}, depends_on=("two",)),
                PlanStep("two", "time", {}, depends_on=("one",)),
            )
        )
        with self.assertRaises(PlanValidationError):
            self.validator.validate(circular)
        missing = Plan(steps=(PlanStep("one", "time", {}, depends_on=("missing",)),))
        with self.assertRaises(PlanValidationError):
            self.validator.validate(missing)

    def test_plan_limits_and_malformed_step(self) -> None:
        oversized = Plan(
            steps=tuple(PlanStep(str(index), "time", {}) for index in range(4))
        )
        with self.assertRaises(PlanValidationError):
            self.validator.validate(oversized)
        with self.assertRaises(ValueError):
            Plan.from_dict({"steps": [{"step_id": "bad id", "tool_name": "time"}]})

    def test_filesystem_path_is_validated_without_execution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            service = FilesystemService((Path(directory),))
            registry = create_default_registry(service)
            validator = PlanValidator(registry)
            valid = Plan((PlanStep("one", "read_file", {"path": "inside.txt"}),))
            validator.validate(valid)
            invalid = Plan((PlanStep("one", "read_file", {"path": "../outside.txt"}),))
            with self.assertRaises(PlanValidationError):
                validator.validate(invalid)

    def test_llm_planner_structured_output_and_no_execution(self) -> None:
        provider = StaticPlanProvider(
            json.dumps({
                "purpose": "calculate",
                "steps": [{
                    "step_id": "one",
                    "tool_name": "calculator",
                    "arguments": {"expression": "2 + 2"},
                    "reason": "calculate",
                    "depends_on": [],
                }],
            })
        )
        planner = LLMPlanner(provider, self.registry)
        plan = planner.plan("Calculate two plus two")
        self.assertEqual(plan.steps[0].tool_name, "calculator")
        self.assertEqual(provider.calls, 1)

        malformed = LLMPlanner(StaticPlanProvider("not json"), self.registry)
        with self.assertRaises(LLMMalformedResponseError):
            malformed.plan("invalid")

    def test_planner_never_executes_registered_tools(self) -> None:
        registry = ToolRegistry()
        counting = CountingTool()
        registry.register(counting)
        provider = StaticPlanProvider(
            json.dumps({
                "steps": [{
                    "step_id": "one",
                    "tool_name": "count",
                    "arguments": {"value": "ok"},
                }],
            })
        )
        plan = LLMPlanner(provider, registry).plan("count")
        self.assertEqual(plan.steps[0].tool_name, "count")
        self.assertEqual(counting.calls, 0)


if __name__ == "__main__":
    unittest.main()
