from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


GuardrailAction = Literal["allow", "block", "sanitize", "route_chat"]
GuardrailSeverity = Literal["info", "low", "medium", "high", "critical"]
GuardrailStage = Literal["input", "scope", "routing", "tool_input", "tool_output", "memory", "output"]


@dataclass(frozen=True)
class GuardrailDecision:
    action: GuardrailAction
    stage: GuardrailStage
    reason: str
    severity: GuardrailSeverity = "info"
    sanitized_text: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        return self.action in {"allow", "sanitize", "route_chat"}

    @property
    def blocked(self) -> bool:
        return self.action == "block"

    def to_event(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "stage": self.stage,
            "severity": self.severity,
            "reason": self.reason,
            "metadata": self.metadata,
        }


def allow(stage: GuardrailStage, reason: str = "allowed", **metadata: Any) -> GuardrailDecision:
    return GuardrailDecision(action="allow", stage=stage, reason=reason, metadata=metadata)


def block(
    stage: GuardrailStage,
    reason: str,
    *,
    severity: GuardrailSeverity = "medium",
    **metadata: Any,
) -> GuardrailDecision:
    return GuardrailDecision(
        action="block",
        stage=stage,
        reason=reason,
        severity=severity,
        metadata=metadata,
    )


def refuse(reason: str, *, severity: GuardrailSeverity = "medium", **metadata: Any) -> GuardrailDecision:
    return block("scope", reason, severity=severity, **metadata)


def sanitize(
    stage: GuardrailStage,
    reason: str,
    sanitized_text: str,
    *,
    severity: GuardrailSeverity = "low",
    **metadata: Any,
) -> GuardrailDecision:
    return GuardrailDecision(
        action="sanitize",
        stage=stage,
        reason=reason,
        severity=severity,
        sanitized_text=sanitized_text,
        metadata=metadata,
    )


def route_chat(reason: str, *, confidence: float = 0.9, **metadata: Any) -> GuardrailDecision:
    return GuardrailDecision(
        action="route_chat",
        stage="routing",
        reason=reason,
        severity="low",
        metadata={"confidence": confidence, **metadata},
    )
