from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal


MemoryType = Literal["long_term", "episodic", "semantic"]


@dataclass(frozen=True)
class ConversationTurn:
    id: str
    thread_id: str
    user_id: str
    role: str
    agent: str | None
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


@dataclass(frozen=True)
class MemoryItem:
    id: str
    user_id: str
    memory_type: MemoryType
    content: str
    namespace: str = "default"
    thread_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    importance: float = 0.0
    confidence: float = 0.0
    score: float = 0.0


@dataclass(frozen=True)
class MemoryContext:
    thread_id: str
    user_id: str
    short_summary: str | None = None
    recent_turns: list[ConversationTurn] = field(default_factory=list)
    long_term: list[MemoryItem] = field(default_factory=list)
    episodic: list[MemoryItem] = field(default_factory=list)
    semantic: list[MemoryItem] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (
            self.short_summary
            or self.recent_turns
            or self.long_term
            or self.episodic
            or self.semantic
        )
