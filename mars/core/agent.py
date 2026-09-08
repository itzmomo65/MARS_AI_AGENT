"""Minimal MARS orchestration layer for Foundation."""

import logging
from uuid import uuid4

from mars.core.conversation import ConversationContext
from mars.context.assembler import ContextAssembler
from mars.llm.provider import LLMProvider
from mars.memory.models import Importance, MemoryCategory, MemoryRecord
from mars.memory.store import MemoryStore
from mars.models import ChatRequest, ChatResponse, Message, Role
from mars.tools.base import PermissionLevel, ToolContext, ToolResult, ToolStatus
from mars.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class MARSAgent:
    def __init__(
        self,
        provider: LLMProvider,
        registry: ToolRegistry | None = None,
        allowed_permissions: frozenset[PermissionLevel] | None = None,
        allow_privileged: bool = False,
        memory_store: MemoryStore | None = None,
        conversation: ConversationContext | None = None,
        context_assembler: ContextAssembler | None = None,
    ) -> None:
        self.provider = provider
        self.registry = registry or ToolRegistry()
        self.allowed_permissions = (
            frozenset({PermissionLevel.SAFE})
            if allowed_permissions is None
            else allowed_permissions
        )
        self.allow_privileged = allow_privileged
        self.memory_store = memory_store
        self.conversation = conversation or ConversationContext()
        self.context_assembler = context_assembler

    def chat(self, prompt: str, *, include_tools: bool = True) -> ChatResponse:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        logger.info("Processing chat request")
        request = self.conversation.request(prompt, available_tools=tuple(self.registry.discover()) if include_tools else ())
        if self.context_assembler is not None:
            context_items = self.context_assembler.assemble(prompt, self.conversation.messages)
            context_text = self.context_assembler.as_text(context_items)
            request = ChatRequest(
                messages=request.messages,
                system_prompt=(request.system_prompt + "\nRELEVANT PERSISTENT CONTEXT (use only when relevant):\n" + context_text) if context_text else request.system_prompt,
                available_tools=request.available_tools,
                metadata={"context_items": [item.as_dict() for item in context_items]},
            )
        response = self.provider.generate(request)
        self.conversation.add_response(response.message)
        return response


    def chat_with_tools(
        self,
        prompt: str,
        *,
        confirmation_handler: object | None = None,
        max_tool_calls: int = 5,
        max_rounds: int = 5,
        max_result_size: int = 16_384,
    ) -> ChatResponse:
        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")
        from mars.execution.engine import ToolCallingEngine

        return ToolCallingEngine(
            max_tool_calls=max_tool_calls,
            max_rounds=max_rounds,
            max_result_size=max_result_size,
        ).run(self, prompt, confirmation_handler)

    def execute_tool(
        self,
        name: str,
        arguments: dict[str, object],
        confirmation_approved: bool = False,
    ) -> ToolResult:
        logger.info("Tool requested: %s", name)
        if not self.registry.has(name):
            return ToolResult.failure_result(
                name,
                ToolStatus.UNKNOWN_TOOL,
                f"Unknown tool: {name}",
            )
        tool = self.registry.get(name)
        if tool.permission_level == PermissionLevel.PRIVILEGED and not self.allow_privileged:
            return ToolResult.failure_result(
                name,
                ToolStatus.PERMISSION_DENIED,
                f"Permission denied for privileged tool: {name}",
            )
        if tool.permission_level == PermissionLevel.USER_CONFIRMATION:
            if not confirmation_approved:
                return ToolResult.failure_result(
                    name,
                    ToolStatus.CONFIRMATION_REQUIRED,
                    f"User confirmation required for tool: {name}",
                    metadata=tool.confirmation_metadata(arguments),
                )
        elif tool.permission_level not in self.allowed_permissions:
            return ToolResult.failure_result(
                name,
                ToolStatus.PERMISSION_DENIED,
                f"Permission denied for tool: {name}",
            )
        try:
            logger.info("Tool execution started: %s", name)
            tool.validate_arguments(arguments)
            context = ToolContext(request_id=str(uuid4()))
            result = tool.execute(arguments, context).with_tool_name(name)
            logger.info("Tool execution completed: %s", name)
            return result
        except ValueError as error:
            logger.warning("Tool validation failed: %s", name)
            return ToolResult.failure_result(
                name,
                ToolStatus.VALIDATION_FAILURE,
                str(error),
            )
        except Exception as error:
            logger.exception("Tool execution failed: %s", name)
            return ToolResult.failure_result(name, ToolStatus.FAILURE, str(error))

    def remember(
        self,
        content: str,
        category: MemoryCategory,
        *,
        source: str = "user",
        importance: Importance = Importance.NORMAL,
        tags: tuple[str, ...] = (),
        metadata: dict[str, object] | None = None,
        project_id: str | None = None,
    ) -> MemoryRecord:
        store = self._require_memory_store()
        memory = MemoryRecord.create(
            content,
            category,
            source=source,
            importance=importance,
            tags=tags,
            metadata=metadata,
            project_id=project_id,
        )
        logger.info("Memory created: %s (%s)", memory.id, memory.category.value)
        return store.save(memory)

    def recall(self, text: str | None = None, **filters: object) -> list[MemoryRecord]:
        store = self._require_memory_store()
        logger.info("Memory search requested")
        return store.search(text, **filters)

    def get_memory(self, memory_id: str) -> MemoryRecord | None:
        return self._require_memory_store().get(memory_id)

    def update_memory(self, memory: MemoryRecord) -> MemoryRecord:
        logger.info("Memory updated: %s", memory.id)
        return self._require_memory_store().update(memory)

    def archive_memory(self, memory_id: str) -> MemoryRecord:
        logger.info("Memory archived: %s", memory_id)
        return self._require_memory_store().archive(memory_id)

    def delete_memory(self, memory_id: str) -> bool:
        logger.info("Memory deleted: %s", memory_id)
        return self._require_memory_store().delete(memory_id)

    def _require_memory_store(self) -> MemoryStore:
        if self.memory_store is None:
            raise RuntimeError("MARSAgent has no memory store configured")
        return self.memory_store
