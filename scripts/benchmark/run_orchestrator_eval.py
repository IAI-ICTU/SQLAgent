"""Evaluate the Orchestrator's `classify_intent` against a labeled question set.

Outputs accuracy, per-intent breakdown, confusion matrix, and a list of
misclassified items for error analysis. No LLM cost when rule-based matches
fire (the orchestrator only invokes the LLM fallback when no keyword matches).

Usage::

    uv run python -m scripts.benchmark.run_orchestrator_eval --out reports/benchmark_v1/orchestrator_routing.md
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

from scripts.benchmark.orchestrator_questions import ORCHESTRATOR_QUESTIONS
from src.services.orchestrator import classify_intent

load_dotenv(override=True)

# Planner cues should route to `chat` per orchestrator design (Plan mode is
# user-enabled, not auto-routed). We track this separately because routing to
# chat IS the correct behavior — but we also report cue detection rate.
PLANNER_CUE_EXPECTED_ROUTE = "chat"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--no-llm-fallback",
        action="store_true",
        help="Disable LLM fallback — measure pure rule-based routing only.",
    )
    args = parser.parse_args()

    results = []
    method_counter: Counter = Counter()
    intent_correct: dict[str, int] = defaultdict(int)
    intent_total: dict[str, int] = defaultdict(int)
    confusion: dict[tuple[str, str], int] = defaultdict(int)
    mistakes: list[dict] = []

    for q in ORCHESTRATOR_QUESTIONS:
        decision = classify_intent(
            q.question, allow_llm_fallback=not args.no_llm_fallback
        )
        method_counter[decision.method] += 1

        expected = (
            PLANNER_CUE_EXPECTED_ROUTE
            if q.expected_intent == "planner_cue"
            else q.expected_intent
        )
        ok = decision.intent == expected
        intent_total[q.expected_intent] += 1
        if ok:
            intent_correct[q.expected_intent] += 1
        else:
            mistakes.append(
                {
                    "question": q.question,
                    "expected": expected,
                    "got": decision.intent,
                    "reason": decision.reason,
                    "confidence": decision.confidence,
                    "method": decision.method,
                }
            )
        confusion[(q.expected_intent, decision.intent)] += 1
        results.append(
            {
                "question": q.question,
                "expected": expected,
                "got": decision.intent,
                "match": ok,
                "method": decision.method,
                "confidence": decision.confidence,
            }
        )

    total = len(results)
    correct = sum(1 for r in results if r["match"])
    accuracy = 100.0 * correct / total if total else 0.0

    lines = [
        f"# Orchestrator routing — {total} questions",
        "",
        f"- **Overall accuracy: {accuracy:.1f}% ({correct}/{total})**",
        f"- LLM fallback enabled: `{not args.no_llm_fallback}`",
        f"- Methods used: {dict(method_counter)}",
        "",
        "## Per-intent accuracy",
        "",
        "| Expected intent | N | Correct | Accuracy |",
        "|---|---:|---:|---:|",
    ]
    for intent in sorted(intent_total):
        n = intent_total[intent]
        c = intent_correct[intent]
        pct = 100.0 * c / n if n else 0.0
        note = ""
        if intent == "planner_cue":
            note = " *(should route to `chat` per design)*"
        lines.append(f"| `{intent}`{note} | {n} | {c} | {pct:.1f}% |")

    # Confusion matrix
    intents_seen = sorted(
        {expected for expected, _ in confusion} | {got for _, got in confusion}
    )
    lines.extend([
        "",
        "## Confusion matrix (rows = expected, cols = predicted)",
        "",
        "| | " + " | ".join(f"`{i}`" for i in intents_seen) + " |",
        "|---" + ("|---:" * len(intents_seen)) + "|",
    ])
    for expected in sorted(intent_total):
        # planner_cue expected route = chat
        display_expected = expected
        row_cells = []
        for got in intents_seen:
            row_cells.append(str(confusion.get((expected, got), 0)))
        lines.append(f"| `{display_expected}` | " + " | ".join(row_cells) + " |")

    # Mistakes
    if mistakes:
        lines.extend(["", f"## Misclassifications ({len(mistakes)})", ""])
        lines.append("| # | Question | Expected | Got | Method | Conf | Reason |")
        lines.append("|---|---|---|---|---|---:|---|")
        for i, m in enumerate(mistakes, start=1):
            q = m["question"]
            if len(q) > 80:
                q = q[:77] + "..."
            lines.append(
                f"| {i} | {q} | `{m['expected']}` | `{m['got']}` | "
                f"{m['method']} | {m['confidence']:.2f} | {m['reason']} |"
            )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    print(f"Accuracy: {accuracy:.1f}% ({correct}/{total})")
    print(f"Methods: {dict(method_counter)}")


if __name__ == "__main__":
    main()
