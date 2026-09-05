"""Explainable deterministic memory retrieval."""

from datetime import datetime, timezone
import re

from mars.memory.models import Importance, MemoryCategory, MemoryRecord
from mars.memory.store import MemoryStore
from mars.context.models import ContextItem, ContextSource


class MemoryRetriever:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        category: MemoryCategory | None = None,
        importance: Importance | None = None,
    ) -> list[ContextItem]:
        if limit <= 0:
            return []
        memories = self.store.list(category=category, active=True)
        if importance is not None:
            memories = [memory for memory in memories if memory.importance == importance]
        query_words = set(re.findall(r"[a-z0-9]+", query.casefold()))
        now = datetime.now(timezone.utc)
        ranked: list[ContextItem] = []
        for memory in memories:
            content_words = set(re.findall(r"[a-z0-9]+", memory.content.casefold()))
            overlap = len(query_words & content_words) / max(len(query_words), 1)
            importance_score = {
                Importance.LOW: 0.1,
                Importance.NORMAL: 0.3,
                Importance.HIGH: 0.5,
            }[memory.importance]
            age_days = max((now - memory.updated_at).total_seconds() / 86_400, 0)
            recency_score = 0.2 / (1 + age_days)
            score = min(1.0, overlap * 0.6 + importance_score + recency_score)
            ranked.append(
                ContextItem(
                    source=ContextSource.MEMORY,
                    content=memory.content,
                    relevance=score,
                    trusted=False,
                    metadata={"memory_id": memory.id, "category": memory.category.value, "importance": memory.importance.value},
                )
            )
        ranked.sort(key=lambda item: item.relevance, reverse=True)
        return ranked[:limit]
