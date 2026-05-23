from __future__ import annotations

from dataclasses import dataclass

from src.pipelines.agents.profiles import DEFAULT_AGENT_NAME, list_sql_agent_profiles


def _comparison_label_for_agent(name: str) -> str:
    labels = {
        "sql_agent_starter": "Agent (Starter)",
        "sql_agent_structured_schema": "Agent (Structured Schema)",
        "sql_agent_benchmark_strict": "Agent (Benchmark Strict)",
        "sql_agent_starter_preinject": "Agent (Starter + preinject schema)",
        "sql_agent_with_retry_preinject": "Agent (Retry + preinject schema)",
    }
    return labels.get(name, name)


# Threshold: when the target DB has at most this many tables, "preinject" agent
# variants receive the full schema markdown alongside the user question so they
# can skip the initial get_schema round-trip — mirroring what baseline_v1 does.
PREINJECT_TABLE_THRESHOLD = 12


@dataclass(frozen=True)
class BenchmarkSystemSpec:
    name: str
    kind: str
    description: str
    comparison_label: str
    agent_name: str | None = None


def _build_registry() -> dict[str, BenchmarkSystemSpec]:
    systems: dict[str, BenchmarkSystemSpec] = {
        "baseline_v1": BenchmarkSystemSpec(
            name="baseline_v1",
            kind="baseline",
            description="Single-LLM baseline with schema markdown pre-injected into the prompt.",
            comparison_label="Baseline",
        ),
    }
    for profile in list_sql_agent_profiles():
        systems[profile.name] = BenchmarkSystemSpec(
            name=profile.name,
            kind="agent",
            description=profile.description,
            comparison_label=_comparison_label_for_agent(profile.name),
            agent_name=profile.name,
        )
    # Preinject variants — same underlying agent profile, but the benchmark
    # harness prepends the full schema markdown to the user question when the
    # target DB has ≤ PREINJECT_TABLE_THRESHOLD tables. Used to isolate how
    # much of the baseline-vs-agent gap comes from the get_schema round-trip.
    systems["sql_agent_starter_preinject"] = BenchmarkSystemSpec(
        name="sql_agent_starter_preinject",
        kind="agent_preinject",
        description=(
            "Starter SQL agent that receives the full schema in the question when "
            f"the DB has ≤{PREINJECT_TABLE_THRESHOLD} tables — mimics baseline schema delivery."
        ),
        comparison_label=_comparison_label_for_agent("sql_agent_starter_preinject"),
        agent_name="sql_agent_starter",
    )
    systems["sql_agent_with_retry_preinject"] = BenchmarkSystemSpec(
        name="sql_agent_with_retry_preinject",
        kind="agent_preinject",
        description=(
            "Retry SQL agent that receives the full schema in the question when "
            f"the DB has ≤{PREINJECT_TABLE_THRESHOLD} tables — mimics baseline schema delivery."
        ),
        comparison_label=_comparison_label_for_agent("sql_agent_with_retry_preinject"),
        agent_name="sql_agent_with_retry",
    )
    return systems


BENCHMARK_SYSTEMS = _build_registry()
DEFAULT_BENCHMARK_SYSTEMS = (DEFAULT_AGENT_NAME, "baseline_v1")


def list_benchmark_systems() -> list[BenchmarkSystemSpec]:
    return list(BENCHMARK_SYSTEMS.values())


def get_benchmark_system(name: str) -> BenchmarkSystemSpec:
    try:
        return BENCHMARK_SYSTEMS[name]
    except KeyError as exc:
        available = ", ".join(BENCHMARK_SYSTEMS)
        raise ValueError(f"Unknown benchmark system '{name}'. Available: {available}") from exc


def resolve_benchmark_systems(value: str | None) -> list[BenchmarkSystemSpec]:
    if value is None or value.strip() == "":
        names = list(DEFAULT_BENCHMARK_SYSTEMS)
    else:
        lowered = value.strip().lower()
        if lowered == "all":
            names = list(BENCHMARK_SYSTEMS)
        else:
            names = [part.strip() for part in value.split(",") if part.strip()]

    ordered_names: list[str] = []
    seen: set[str] = set()
    for name in names:
        if name not in seen:
            ordered_names.append(name)
            seen.add(name)

    return [get_benchmark_system(name) for name in ordered_names]
