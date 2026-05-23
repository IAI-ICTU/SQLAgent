"""Token-based cost computation for LLM calls.

Centralizes pricing for all chat models the project supports so benchmark
summaries can include $ cost per question and per system. Prices are USD
per 1 MILLION tokens (the unit OpenAI uses on its public pricing page).

Pricing table is best-effort up to early 2026. Rules:

- Look up by exact model id (preferred) or by family prefix.
- Override via env vars ``OPENAI_INPUT_PRICE_PER_1M`` and
  ``OPENAI_OUTPUT_PRICE_PER_1M`` for any model not in the table or for
  custom rates (vd ChatGPT Enterprise discounts).
- Unknown model with no override: returns (0.0, 0.0) and logs a warning
  — cost columns will show $0 instead of crashing the benchmark.

Usage::

    from src.services.pricing import compute_cost_usd, lookup_pricing

    cost = compute_cost_usd(input_tokens=1234, output_tokens=567,
                            model_name="gpt-4o-mini")
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public pricing table (USD per 1,000,000 tokens). Updated 2026-01.
# Sources: https://openai.com/api/pricing/, https://www.anthropic.com/pricing
# ---------------------------------------------------------------------------

# Each entry: model_family_prefix -> (input_per_1m, output_per_1m)
# Lookup tries exact match first, then prefix match (longest wins).
_MODEL_PRICING: dict[str, tuple[float, float]] = {
    # OpenAI — current pricing tier
    "gpt-4o":               (2.50,  10.00),
    "gpt-4o-mini":          (0.15,   0.60),
    "gpt-4o-2024":          (2.50,  10.00),  # date-pinned variants
    "gpt-4o-mini-2024":     (0.15,   0.60),
    "gpt-4-turbo":          (10.00, 30.00),
    "gpt-4":                (30.00, 60.00),
    "gpt-3.5-turbo":        (0.50,   1.50),
    "gpt-4.1":              (2.00,   8.00),
    "gpt-4.1-mini":         (0.40,   1.60),
    "gpt-4.1-nano":         (0.10,   0.40),
    "gpt-5":                (1.25,  10.00),  # placeholder until public
    "gpt-5-mini":           (0.25,   2.00),
    "gpt-5.4":              (1.25,  10.00),  # user's custom-pinned model family
    "gpt-5.4-mini":         (0.25,   2.00),
    "o1":                   (15.00, 60.00),
    "o1-mini":              (3.00,  12.00),
    "o3-mini":              (1.10,   4.40),
    # Anthropic
    "claude-3-5-sonnet":    (3.00,  15.00),
    "claude-3-5-haiku":     (0.80,   4.00),
    "claude-3-opus":        (15.00, 75.00),
    "claude-3-sonnet":      (3.00,  15.00),
    "claude-3-haiku":       (0.25,   1.25),
    "claude-opus-4":        (15.00, 75.00),
    "claude-sonnet-4":      (3.00,  15.00),
    "claude-haiku-4":       (0.80,   4.00),
    # Google
    "gemini-1.5-pro":       (1.25,   5.00),
    "gemini-1.5-flash":     (0.075,  0.30),
    "gemini-2.0-flash":     (0.10,   0.40),
    # Fallback for unknown — used only if env override not set
    "_default":             (0.15,   0.60),  # gpt-4o-mini equivalent
}


def _env_override() -> tuple[float, float] | None:
    """Return ``(input_per_1m, output_per_1m)`` from env vars, or None."""
    in_str = os.environ.get("OPENAI_INPUT_PRICE_PER_1M")
    out_str = os.environ.get("OPENAI_OUTPUT_PRICE_PER_1M")
    if not in_str or not out_str:
        return None
    try:
        return float(in_str), float(out_str)
    except (TypeError, ValueError):
        logger.warning(
            "Invalid OPENAI_INPUT_PRICE_PER_1M / OPENAI_OUTPUT_PRICE_PER_1M; ignoring."
        )
        return None


def lookup_pricing(model_name: str | None) -> tuple[float, float]:
    """Return ``(input_per_1m, output_per_1m)`` for ``model_name``.

    Resolution order:
    1. Env var override (applies to ALL models — use with care).
    2. Exact match in ``_MODEL_PRICING``.
    3. Longest prefix match (so "gpt-4o-mini-2024-07-18" hits "gpt-4o-mini").
    4. Default (gpt-4o-mini equivalent), with a warning on unknown.
    """
    override = _env_override()
    if override is not None:
        return override

    name = (model_name or "").strip().lower()
    if not name:
        return _MODEL_PRICING["_default"]

    if name in _MODEL_PRICING:
        return _MODEL_PRICING[name]

    # Longest prefix match — "gpt-4o-mini" beats "gpt-4o" for "gpt-4o-mini-X"
    candidates = sorted(
        (key for key in _MODEL_PRICING if key != "_default" and name.startswith(key)),
        key=len,
        reverse=True,
    )
    if candidates:
        return _MODEL_PRICING[candidates[0]]

    logger.warning(
        "No pricing entry for model %r — falling back to default (gpt-4o-mini "
        "equivalent). Set OPENAI_INPUT_PRICE_PER_1M and "
        "OPENAI_OUTPUT_PRICE_PER_1M to override.",
        model_name,
    )
    return _MODEL_PRICING["_default"]


def compute_cost_usd(
    *,
    input_tokens: int,
    output_tokens: int,
    model_name: str | None,
) -> float:
    """Compute cost in USD for one LLM call's token usage."""
    in_price, out_price = lookup_pricing(model_name)
    cost = (input_tokens * in_price + output_tokens * out_price) / 1_000_000
    return round(cost, 6)


def format_cost_usd(cost: float, *, decimals: int = 4) -> str:
    """Format cost for display: ``$0.0123`` or ``$0.0001``."""
    return f"${cost:.{decimals}f}"
