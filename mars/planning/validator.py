"""Validation for plans before any execution layer can consume them."""

from collections import defaultdict
from typing import Any

from mars.planning.models import Plan
from mars.tools.base import PermissionLevel
from mars.tools.registry import ToolRegistry


class PlanValidationError(ValueError):
    pass


class PlanValidator:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        max_steps: int = 20,
        max_dependency_depth: int = 10,
        max_argument_size: int = 8192,
        max_plan_payload_size: int = 65536,
    ) -> None:
        self.registry = registry
        self.max_steps = max_steps
        self.max_dependency_depth = max_dependency_depth
        self.max_argument_size = max_argument_size
        self.max_plan_payload_size = max_plan_payload_size

    def validate(self, plan: Plan) -> Plan:
        if plan.status != "awaiting_execution":
            raise PlanValidationError("Only awaiting_execution plans can be submitted")
        if not plan.steps or len(plan.steps) > self.max_steps:
            raise PlanValidationError("Plan step count is outside the allowed limit")
        if plan.payload_size() > self.max_plan_payload_size:
            raise PlanValidationError("Plan payload exceeds the allowed limit")
        by_id = {step.step_id: step for step in plan.steps}
        if len(by_id) != len(plan.steps):
            raise PlanValidationError("Plan step IDs must be unique")
        graph: dict[str, tuple[str, ...]] = {}
        for step in plan.steps:
            if not self.registry.has(step.tool_name):
                raise PlanValidationError(f"Unknown tool: {step.tool_name}")
            tool = self.registry.get(step.tool_name)
            try:
                tool.validate_arguments(step.arguments)
            except ValueError as error:
                raise PlanValidationError(f"Invalid arguments for {step.tool_name}: {error}") from None
            if step.permission is not None and step.permission != tool.permission_level:
                raise PlanValidationError(f"Permission mismatch for {step.tool_name}")
            if len(str(step.arguments)) > self.max_argument_size:
                raise PlanValidationError(f"Arguments too large for {step.tool_name}")
            self._validate_paths(tool, step.arguments)
            graph[step.step_id] = step.depends_on
            if any(dependency not in by_id for dependency in step.depends_on):
                raise PlanValidationError(f"Unknown dependency in step {step.step_id}")
            if step.step_id in step.depends_on:
                raise PlanValidationError(f"Step cannot depend on itself: {step.step_id}")
        self._validate_graph(graph)
        return plan

    def _validate_graph(self, graph: dict[str, tuple[str, ...]]) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(step_id: str, depth: int) -> None:
            if depth > self.max_dependency_depth:
                raise PlanValidationError("Plan dependency depth exceeds the allowed limit")
            if step_id in visiting:
                raise PlanValidationError("Plan dependencies contain a cycle")
            if step_id in visited:
                return
            visiting.add(step_id)
            for dependency in graph[step_id]:
                visit(dependency, depth + 1)
            visiting.remove(step_id)
            visited.add(step_id)

        for step_id in graph:
            visit(step_id, 1)

    @staticmethod
    def _validate_paths(tool: object, arguments: dict[str, Any]) -> None:
        service = getattr(tool, "service", None)
        resolver = getattr(service, "resolve_allowed", None)
        if resolver is None:
            return
        for key in ("path", "source", "destination"):
            value = arguments.get(key)
            if isinstance(value, str):
                try:
                    resolver(value)
                except (ValueError, PermissionError) as error:
                    raise PlanValidationError(f"Path rejected for {tool.name}: {error}") from None
