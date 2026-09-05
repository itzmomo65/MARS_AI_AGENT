"""LLM-backed structured planner that never executes tools."""

import json

from mars.llm.provider import LLMProvider, LLMMalformedResponseError
from mars.models import ChatRequest, Message, Role
from mars.planning.models import Plan
from mars.planning.validator import PlanValidator
from mars.tools.registry import ToolRegistry


class LLMPlanner:
    def __init__(self, provider: LLMProvider, registry: ToolRegistry, validator: PlanValidator | None = None) -> None:
        self.provider = provider
        self.registry = registry
        self.validator = validator or PlanValidator(registry)

    def plan(self, request: str) -> Plan:
        if not request.strip():
            raise ValueError("Planning request cannot be empty")
        prompt = (
            "Return only JSON with purpose and steps. Each step must contain step_id, "
            "tool_name, arguments, reason, depends_on, expected_result, and permission. "
            "Create a plan only; do not execute tools. Request: " + request
        )
        response = self.provider.generate(
            ChatRequest(
                messages=(Message(Role.USER, prompt),),
                system_prompt="You are a planning component. Output validated JSON plans only.",
                available_tools=tuple(self.registry.discover()),
            )
        )
        try:
            raw = response.message.content.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            plan = Plan.from_dict(json.loads(raw))
        except (json.JSONDecodeError, IndexError, TypeError, ValueError) as error:
            raise LLMMalformedResponseError("Planner response was not a valid structured plan") from error
        return self.validator.validate(plan)
