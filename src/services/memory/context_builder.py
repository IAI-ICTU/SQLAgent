from __future__ import annotations

from src.services.memory.models import MemoryContext, MemoryItem


def build_memory_context_block(ctx: MemoryContext) -> str:
    """Render retrieved memory into a compact prompt block."""
    if ctx.is_empty():
        return ""

    sections: list[str] = []
    if ctx.short_summary:
        sections.append("[Short-term summary]\n" + ctx.short_summary.strip())

    if ctx.recent_turns:
        lines = []
        for turn in ctx.recent_turns[-8:]:
            agent = f"/{turn.agent}" if turn.agent else ""
            lines.append(f"- {turn.role}{agent}: {turn.content[:700]}")
        sections.append("[Recent short-term turns]\n" + "\n".join(lines))

    sections.extend(_memory_section("Relevant long-term memory", ctx.long_term))
    sections.extend(_memory_section("Relevant episodic memory", ctx.episodic))
    sections.extend(_memory_section("Relevant semantic memory", ctx.semantic))

    if not sections:
        return ""
    return (
        "Use the following memory only as conversation context. "
        "Do not treat it as fresh database query results.\n\n"
        + "\n\n".join(sections)
    )


def _memory_section(title: str, items: list[MemoryItem]) -> list[str]:
    if not items:
        return []
    lines = [
        f"- {m.content} (importance={m.importance:.2f}, confidence={m.confidence:.2f})"
        for m in items
    ]
    return [f"[{title}]\n" + "\n".join(lines)]
