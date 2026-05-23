from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

ProviderMode = Literal["direct", "openrouter"]
ProviderName = Literal["openai", "anthropic", "google_genai", "openrouter"]
AgentKey = Literal["orchestrator", "sql", "analysis", "schema", "brainstorm", "planner"]

DIRECT_MODE: ProviderMode = "direct"
OPENROUTER_MODE: ProviderMode = "openrouter"
VALID_PROVIDER_MODES: frozenset[str] = frozenset({DIRECT_MODE, OPENROUTER_MODE})
DIRECT_PROVIDERS: frozenset[str] = frozenset({"openai", "anthropic", "google_genai"})
OPENROUTER_PROVIDERS: frozenset[str] = frozenset({"openrouter"})
AGENT_KEYS: tuple[AgentKey, ...] = ("orchestrator", "sql", "analysis", "schema", "brainstorm", "planner")


class ModelRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class ModelRecord:
    value: str
    label: str
    provider_mode: ProviderMode
    provider: ProviderName
    task_strengths: tuple[str, ...]
    cost_tier: str
    latency_tier: str
    enabled_by_default: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["providerMode"] = data.pop("provider_mode")
        data["taskStrengths"] = list(data.pop("task_strengths"))
        data["costTier"] = data.pop("cost_tier")
        data["latencyTier"] = data.pop("latency_tier")
        data["enabledByDefault"] = data.pop("enabled_by_default")
        return data


@dataclass(frozen=True)
class ResolvedModelRef:
    original: str
    value: str
    provider_mode: ProviderMode
    provider: ProviderName
    provider_model_id: str


MODEL_REGISTRY: tuple[ModelRecord, ...] = (
    # Existing Tweaks OpenAI values. These intentionally remain unprefixed.
    ModelRecord("gpt-5.5", "GPT-5.5", "direct", "openai", ("sql", "schema"), "high", "medium", True),
    ModelRecord("gpt-5.4", "GPT-5.4", "direct", "openai", ("analysis", "planner", "general"), "medium", "medium", True),
    ModelRecord("gpt-5.4-mini", "GPT-5.4 Mini", "direct", "openai", ("orchestrator", "brainstorm"), "low", "fast", True),
    ModelRecord("gpt-5.4-nano", "GPT-5.4 Nano", "direct", "openai", ("orchestrator",), "lowest", "fastest", True),
    ModelRecord("gpt-5.1", "GPT-5.1", "direct", "openai", ("tool-calling", "agentic"), "medium", "medium", True),
    ModelRecord("gpt-5-mini", "GPT-5 Mini", "direct", "openai", ("general", "cost-efficient"), "low", "fast", True),
    ModelRecord("gpt-4.1", "GPT-4.1", "direct", "openai", ("general", "non-reasoning"), "medium", "medium", True),
    ModelRecord("gpt-4o-mini", "GPT-4o Mini", "direct", "openai", ("legacy", "cost-efficient"), "low", "fast", True),
    # Direct provider additions.
    ModelRecord("anthropic:claude-opus-4-7", "Claude Opus 4.7", "direct", "anthropic", ("schema", "deep-reasoning"), "highest", "slow", False),
    ModelRecord("anthropic:claude-sonnet-4-6", "Claude Sonnet 4.6", "direct", "anthropic", ("analysis", "sql", "writing"), "medium", "medium", False),
    ModelRecord("anthropic:claude-haiku-4-5-20251001", "Claude Haiku 4.5", "direct", "anthropic", ("orchestrator", "low-latency"), "low", "fast", False),
    ModelRecord("google_genai:gemini-2.5-pro", "Gemini 2.5 Pro", "direct", "google_genai", ("sql", "analysis", "long-context"), "medium", "medium", False),
    ModelRecord("google_genai:gemini-2.5-flash", "Gemini 2.5 Flash", "direct", "google_genai", ("brainstorm", "general"), "low", "fast", False),
    ModelRecord("google_genai:gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite", "direct", "google_genai", ("orchestrator", "routing"), "lowest", "fastest", False),
    # OpenRouter-only model IDs.
    ModelRecord("openrouter:anthropic/claude-sonnet-4.6", "OpenRouter Claude Sonnet 4.6", "openrouter", "openrouter", ("analysis", "sql"), "medium", "medium", True),
    ModelRecord("openrouter:anthropic/claude-opus-4.7", "OpenRouter Claude Opus 4.7", "openrouter", "openrouter", ("schema", "deep-reasoning"), "highest", "slow", True),
    ModelRecord("openrouter:google/gemini-2.5-pro", "OpenRouter Gemini 2.5 Pro", "openrouter", "openrouter", ("sql", "analysis"), "medium", "medium", True),
    ModelRecord("openrouter:google/gemini-2.5-flash", "OpenRouter Gemini 2.5 Flash", "openrouter", "openrouter", ("brainstorm", "general"), "low", "fast", True),
    ModelRecord("openrouter:openai/gpt-5.5", "OpenRouter GPT-5.5", "openrouter", "openrouter", ("sql",), "high", "medium", True),
    ModelRecord("openrouter:openai/gpt-5.4-mini", "OpenRouter GPT-5.4 Mini", "openrouter", "openrouter", ("orchestrator",), "low", "fast", True),
    ModelRecord("openrouter:deepseek/deepseek-v3.2", "OpenRouter DeepSeek V3.2", "openrouter", "openrouter", ("general", "cost-efficient"), "low", "medium", True),
)

MODEL_REGISTRY_BY_VALUE: dict[str, ModelRecord] = {record.value: record for record in MODEL_REGISTRY}

RECOMMENDATIONS_BY_MODE: dict[ProviderMode, dict[AgentKey, str]] = {
    "direct": {
        "orchestrator": "google_genai:gemini-2.5-flash-lite",
        "sql": "gpt-5.5",
        "analysis": "anthropic:claude-sonnet-4-6",
        "schema": "anthropic:claude-opus-4-7",
        "brainstorm": "google_genai:gemini-2.5-flash",
        "planner": "gpt-5.4",
    },
    "openrouter": {
        "orchestrator": "openrouter:openai/gpt-5.4-mini",
        "sql": "openrouter:openai/gpt-5.5",
        "analysis": "openrouter:anthropic/claude-sonnet-4.6",
        "schema": "openrouter:anthropic/claude-opus-4.7",
        "brainstorm": "openrouter:google/gemini-2.5-flash",
        "planner": "openrouter:anthropic/claude-sonnet-4.6",
    },
}


def normalize_provider_mode(value: str | None) -> ProviderMode:
    mode = (value or DIRECT_MODE).strip().lower()
    if mode not in VALID_PROVIDER_MODES:
        raise ModelRegistryError(f"unknown provider mode: {value}")
    return mode  # type: ignore[return-value]


def providers_for_mode(mode: str | None) -> frozenset[str]:
    normalized = normalize_provider_mode(mode)
    return DIRECT_PROVIDERS if normalized == DIRECT_MODE else OPENROUTER_PROVIDERS


def registry_for_mode(mode: str | None) -> list[ModelRecord]:
    normalized = normalize_provider_mode(mode)
    return [record for record in MODEL_REGISTRY if record.provider_mode == normalized]


def default_enabled_model_values(mode: str | None) -> list[str]:
    return [record.value for record in registry_for_mode(mode) if record.enabled_by_default]


def recommendations_for_mode(mode: str | None) -> dict[AgentKey, str]:
    normalized = normalize_provider_mode(mode)
    return dict(RECOMMENDATIONS_BY_MODE[normalized])


def provider_for_value(model_ref: str) -> ProviderName:
    return resolve_model_ref(model_ref).provider


def resolve_model_ref(model_ref: str, *, provider_mode: str | None = None) -> ResolvedModelRef:
    raw = (model_ref or "").strip()
    if not raw:
        raise ModelRegistryError("model is required")

    record = MODEL_REGISTRY_BY_VALUE.get(raw)
    if record is None and raw.startswith("openai:"):
        alias = raw.split(":", 1)[1].strip()
        record = MODEL_REGISTRY_BY_VALUE.get(alias)
        if record is not None:
            raw = alias
    if record is None:
        # Backward-compatible OpenAI aliases: any unprefixed model string is
        # treated as an OpenAI direct model, but only registry values are allowed
        # for user-facing web requests.
        if ":" not in raw:
            record = ModelRecord(raw, raw, DIRECT_MODE, "openai", ("custom-openai",), "unknown", "unknown", False)
        else:
            raise ModelRegistryError(f"unsupported model: {raw}")

    expected_mode = normalize_provider_mode(provider_mode) if provider_mode is not None else record.provider_mode
    if record.provider_mode != expected_mode:
        if expected_mode == OPENROUTER_MODE:
            raise ModelRegistryError("OpenRouter mode only allows OpenRouter models.")
        raise ModelRegistryError("Direct provider mode does not allow OpenRouter models.")

    provider_model_id = record.value
    if record.provider == "openai" and provider_model_id.startswith("openai:"):
        provider_model_id = provider_model_id.split(":", 1)[1]
    elif record.provider in {"anthropic", "google_genai", "openrouter"}:
        provider_model_id = provider_model_id.split(":", 1)[1]

    return ResolvedModelRef(
        original=model_ref,
        value=record.value,
        provider_mode=record.provider_mode,
        provider=record.provider,
        provider_model_id=provider_model_id,
    )


def validate_enabled_model_values(values: list[str], *, provider_mode: str) -> list[str]:
    normalized_mode = normalize_provider_mode(provider_mode)
    allowed = {record.value for record in registry_for_mode(normalized_mode)}
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        model_value = str(value or "").strip()
        if not model_value:
            continue
        if model_value not in allowed:
            raise ModelRegistryError(f"model is not available in {normalized_mode} mode: {model_value}")
        if model_value not in seen:
            seen.add(model_value)
            cleaned.append(model_value)
    return cleaned


def model_registry_payload(mode: str | None) -> list[dict]:
    return [record.to_dict() for record in registry_for_mode(mode)]
