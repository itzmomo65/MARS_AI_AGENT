import json
from pathlib import Path
import tempfile
import unittest
from typing import Any

from mars.core.agent import MARSAgent
from mars.filesystem import FilesystemService
from mars.llm.provider import LLMProvider
from mars.models import ChatRequest, ChatResponse, Message, Role, ToolCallRequest
from mars.tools.base import ToolStatus
from mars.tools.builtin import create_default_registry


class SequenceProvider(LLMProvider):
    name = "sequence"
    model = "sequence-v1"

    def __init__(self, responses: list[ChatResponse]) -> None:
        self.responses = responses
        self.requests: list[ChatRequest] = []

    def generate(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        if not self.responses:
            return ChatResponse(Message(Role.ASSISTANT, "done"), self.name, self.model)
        return self.responses.pop(0)


def tool_response(*calls: ToolCallRequest) -> ChatResponse:
    return ChatResponse(
        Message(Role.ASSISTANT, "", tool_calls=tuple(calls)),
        "sequence",
        "sequence-v1",
        tool_calls=tuple(calls),
    )


class ExecutionStageTests(unittest.TestCase):
    def test_safe_tool_call_and_result_feedback(self) -> None:
        provider = SequenceProvider([
            tool_response(ToolCallRequest("call-1", "echo", {"message": "hello"})),
            ChatResponse(Message(Role.ASSISTANT, "completed"), "sequence", "sequence-v1"),
        ])
        agent = MARSAgent(provider, create_default_registry())
        response = agent.chat_with_tools("say hello")
        self.assertEqual(response.message.content, "completed")
        self.assertEqual(len(provider.requests), 2)
        self.assertIn('"status": "success"', provider.requests[1].messages[-1].content)

    def test_multiple_sequential_calls(self) -> None:
        provider = SequenceProvider([
            tool_response(
                ToolCallRequest("one", "echo", {"message": "one"}),
                ToolCallRequest("two", "calculator", {"expression": "2 + 2"}),
            ),
            ChatResponse(Message(Role.ASSISTANT, "finished"), "sequence", "sequence-v1"),
        ])
        agent = MARSAgent(provider, create_default_registry())
        self.assertEqual(agent.chat_with_tools("do two things").message.content, "finished")
        self.assertEqual(len(provider.requests), 2)
        self.assertEqual(provider.requests[1].messages[-2].role, Role.TOOL)

    def test_unknown_and_invalid_calls_never_execute(self) -> None:
        provider = SequenceProvider([
            tool_response(
                ToolCallRequest("unknown", "missing", {}),
                ToolCallRequest("invalid", "echo", {"wrong": "value"}),
            ),
            ChatResponse(Message(Role.ASSISTANT, "rejected"), "sequence", "sequence-v1"),
        ])
        agent = MARSAgent(provider, create_default_registry())
        agent.chat_with_tools("bad calls")
        feedback = " ".join(message.content for message in provider.requests[1].messages[-2:])
        self.assertIn(ToolStatus.VALIDATION_FAILURE.value, feedback)
        self.assertNotIn("wrong", feedback.split("status")[0])

    def test_confirmation_is_external_and_model_cannot_fabricate_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            service = FilesystemService((Path(directory),))
            call = ToolCallRequest("write", "create_file", {"path": "note.txt", "content": "x"})
            provider = SequenceProvider([
                tool_response(call),
                ChatResponse(Message(Role.ASSISTANT, "not approved"), "sequence", "sequence-v1"),
            ])
            agent = MARSAgent(provider, create_default_registry(service))
            agent.chat_with_tools("create a file")
            self.assertFalse((Path(directory) / "note.txt").exists())
            self.assertIn(ToolStatus.CONFIRMATION_REQUIRED.value, provider.requests[1].messages[-1].content)

            approved_provider = SequenceProvider([
                tool_response(call),
                ChatResponse(Message(Role.ASSISTANT, "approved"), "sequence", "sequence-v1"),
            ])
            approved_agent = MARSAgent(approved_provider, create_default_registry(service))
            approved_agent.chat_with_tools("create a file", confirmation_handler=lambda _call, _details: True)
            self.assertTrue((Path(directory) / "note.txt").exists())

    def test_limits_stop_repeated_calls_and_bound_result_feedback(self) -> None:
        call = ToolCallRequest("repeat", "echo", {"message": "x"})
        provider = SequenceProvider([tool_response(call), tool_response(call)])
        agent = MARSAgent(provider, create_default_registry())
        from mars.execution.engine import ToolCallingEngine

        bounded = ToolCallingEngine(max_tool_calls=1, max_rounds=1, max_result_size=20, max_repeated_calls=1)
        limited = bounded.run(agent, "repeat")
        self.assertIn("stopped tool execution safely", limited.message.content)

    def test_malformed_call_id_and_argument_limits(self) -> None:
        provider = SequenceProvider([
            tool_response(ToolCallRequest("", "echo", {"message": "x"})),
            ChatResponse(Message(Role.ASSISTANT, "done"), "sequence", "sequence-v1"),
        ])
        agent = MARSAgent(provider, create_default_registry())
        agent.chat_with_tools("invalid")
        self.assertIn(ToolStatus.VALIDATION_FAILURE.value, provider.requests[1].messages[-1].content)


if __name__ == "__main__":
    unittest.main()
