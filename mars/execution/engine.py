"""Bounded sequential execution loop for validated model tool calls."""

from collections import Counter
import json
from typing import Any, Callable, TYPE_CHECKING

from mars.models import ChatRequest, ChatResponse, Message, Role, ToolCallRequest
from mars.tools.base import PermissionLevel, ToolResult, ToolStatus
from mars.execution.validator import ToolCallValidationError, ToolCallValidator

if TYPE_CHECKING:
    from mars.core.agent import MARSAgent

ConfirmationHandler = Callable[[ToolCallRequest, dict[str, Any]], bool]


class ToolCallingEngine:
    def __init__(
        self,
        *,
        max_tool_calls: int = 5,
        max_rounds: int = 5,
        max_result_size: int = 16_384,
        max_repeated_calls: int = 2,
    ) -> None:
        self.max_tool_calls = max_tool_calls
        self.max_rounds = max_rounds
        self.max_result_size = max_result_size
        self.max_repeated_calls = max_repeated_calls

    def run(
        self,
        agent: "MARSAgent",
        prompt: str,
        confirmation_handler: ConfirmationHandler | None = None,
    ) -> ChatResponse:
        available_tools = tuple(agent.registry.discover())
        request = agent.conversation.request(prompt, available_tools)
        if agent.context_assembler is not None:
            context_items = agent.context_assembler.assemble(prompt, agent.conversation.messages)
            context_text = agent.context_assembler.as_text(context_items)
            if context_text:
                request = ChatRequest(
                    messages=request.messages,
                    system_prompt=request.system_prompt + "\nRELEVANT PERSISTENT CONTEXT (use only when relevant):\n" + context_text,
                    available_tools=request.available_tools,
                    metadata={"context_items": [item.as_dict() for item in context_items]},
                )
        validator = ToolCallValidator(agent.registry)
        response = agent.provider.generate(request)
        total_calls = 0
        rounds = 0
        repeated: Counter[tuple[str, str]] = Counter()

        while response.tool_calls:
            rounds += 1
            if rounds > self.max_rounds:
                return self._limit_response(agent, "Maximum execution rounds reached")
            agent.conversation.add_response(response.message)
            for call in response.tool_calls:
                total_calls += 1
                if total_calls > self.max_tool_calls:
                    return self._limit_response(agent, "Maximum tool calls reached")
                key = (call.tool_name, json.dumps(call.arguments, sort_keys=True))
                repeated[key] += 1
                if repeated[key] > self.max_repeated_calls:
                    return self._limit_response(agent, "Repeated tool call limit reached")
                result = self._execute_call(agent, validator, call, confirmation_handler)
                feedback = json.dumps(result.as_dict(), default=str)
                if len(feedback) > self.max_result_size:
                    feedback = json.dumps(
                        ToolResult.failure_result(
                            call.tool_name,
                            ToolStatus.FAILURE,
                            "Tool result exceeded the feedback size limit",
                        ).as_dict()
                    )
                agent.conversation.add_response(
                    Message(Role.TOOL, feedback, name=call.tool_name, tool_call_id=call.call_id)
                )
            request = ChatRequest(
                messages=agent.conversation.messages,
                system_prompt=agent.conversation.system_prompt,
                available_tools=available_tools,
            )
            response = agent.provider.generate(request)

        agent.conversation.add_response(response.message)
        return response

    @staticmethod
    def _execute_call(
        agent: "MARSAgent",
        validator: ToolCallValidator,
        call: ToolCallRequest,
        confirmation_handler: ConfirmationHandler | None,
    ) -> ToolResult:
        try:
            validator.validate(call)
        except ToolCallValidationError as error:
            return ToolResult.failure_result(
                call.tool_name,
                ToolStatus.VALIDATION_FAILURE,
                str(error),
            )
        tool = agent.registry.get(call.tool_name)
        if tool.permission_level == PermissionLevel.USER_CONFIRMATION:
            approved = bool(
                confirmation_handler(call, tool.confirmation_metadata(call.arguments))
                if confirmation_handler
                else False
            )
            return agent.execute_tool(call.tool_name, call.arguments, confirmation_approved=approved)
        return agent.execute_tool(call.tool_name, call.arguments)

    @staticmethod
    def _limit_response(agent: "MARSAgent", reason: str) -> ChatResponse:
        message = Message(Role.ASSISTANT, f"MARS stopped tool execution safely: {reason}.")
        agent.conversation.add_response(message)
        return ChatResponse(message, agent.provider.name, agent.provider.model)
