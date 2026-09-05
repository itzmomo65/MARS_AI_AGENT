"""Bounded context assembly without automatic long-term persistence."""

from dataclasses import dataclass
from typing import Iterable

from mars.context.models import ContextItem, ContextSource
from mars.context.retriever import MemoryRetriever
from mars.models import Message


@dataclass(frozen=True)
class ContextPolicy:
    max_memories: int = 5
    max_context_characters: int = 8_000
    max_conversation_messages: int = 10
    max_memory_characters: int = 2_000


class ContextAssembler:
    def __init__(self, retriever: MemoryRetriever | None = None, policy: ContextPolicy | None = None) -> None:
        self.retriever = retriever
        self.policy = policy or ContextPolicy()

    def assemble(self, query: str, conversation: Iterable[Message] = ()) -> tuple[ContextItem, ...]:
        items: list[ContextItem] = []
        messages = list(conversation)[-self.policy.max_conversation_messages :]
        for message in messages:
            items.append(
                ContextItem(
                    source=ContextSource.CONVERSATION,
                    content=message.content[: self.policy.max_memory_characters],
                    relevance=1.0,
                    trusted=True,
                    metadata={"role": message.role.value},
                )
            )
        if self.retriever is not None:
            items.extend(self.retriever.retrieve(query, limit=self.policy.max_memories))
        return self._limit(items)

    def as_text(self, items: Iterable[ContextItem]) -> str:
        lines = [
            f"[{item.source.value}; trusted={item.trusted}] {item.content}"
            for item in items
        ]
        return "\n".join(lines)[: self.policy.max_context_characters]

    def _limit(self, items: list[ContextItem]) -> tuple[ContextItem, ...]:
        result: list[ContextItem] = []
        total = 0
        for item in items:
            content = item.content[: self.policy.max_memory_characters]
            if total + len(content) > self.policy.max_context_characters:
                break
            result.append(
                ContextItem(item.source, content, item.relevance, item.trusted, item.metadata)
            )
            total += len(content)
        return tuple(result)
