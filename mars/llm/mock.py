"""Deterministic provider for local development and tests."""

from mars.llm.provider import LLMProvider
from mars.models import ChatRequest, ChatResponse, Message, Role, ToolCallRequest


class MockLLMProvider(LLMProvider):
    name = "mock"
    model = "mock-v1"

    def __init__(self, tool_calls: tuple[ToolCallRequest, ...] = ()) -> None:
        self.tool_calls = tool_calls
        self._tool_calls_returned = False

    def generate(self, request: ChatRequest) -> ChatResponse:
        if not request.messages:
            raise ValueError("At least one message is required")
        prompt = next(
            (message.content for message in reversed(request.messages) if message.role == Role.USER),
            request.messages[-1].content,
        )
        if self.tool_calls and not self._tool_calls_returned:
            self._tool_calls_returned = True
            return ChatResponse(
                message=Message(Role.ASSISTANT, "", tool_calls=self.tool_calls),
                provider=self.name,
                model=self.model,
                tool_calls=self.tool_calls,
            )
        return ChatResponse(
            message=Message(Role.ASSISTANT, f"Mock response: {prompt}"),
            provider=self.name,
            model=self.model,
        )
