"""Tests for token-based cost computation.

Covers:
- Exact model lookup (gpt-4o-mini, gpt-4o, claude-*).
- Prefix lookup with longest-match (gpt-4o-mini-2024-07-18 → gpt-4o-mini).
- Env override (OPENAI_INPUT_PRICE_PER_1M, OPENAI_OUTPUT_PRICE_PER_1M).
- Unknown model falls back to default.
- Cost arithmetic.
- Format helper.
"""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from src.services.pricing import (
    _MODEL_PRICING,
    compute_cost_usd,
    format_cost_usd,
    lookup_pricing,
)


class LookupPricingTests(unittest.TestCase):
    def setUp(self) -> None:
        # Make sure no stray env override leaks between tests.
        self._cleanup_env()

    def tearDown(self) -> None:
        self._cleanup_env()

    @staticmethod
    def _cleanup_env() -> None:
        for key in ("OPENAI_INPUT_PRICE_PER_1M", "OPENAI_OUTPUT_PRICE_PER_1M"):
            os.environ.pop(key, None)

    def test_exact_known_model(self) -> None:
        in_p, out_p = lookup_pricing("gpt-4o-mini")
        self.assertEqual((in_p, out_p), (0.15, 0.60))

    def test_anthropic_known_model(self) -> None:
        in_p, out_p = lookup_pricing("claude-3-5-sonnet")
        self.assertEqual((in_p, out_p), (3.00, 15.00))

    def test_prefix_match_longest_wins(self) -> None:
        # "gpt-4o-mini-2024-07-18" should match "gpt-4o-mini" prefix
        # (NOT "gpt-4o" which is shorter).
        in_p, out_p = lookup_pricing("gpt-4o-mini-2024-07-18")
        self.assertEqual((in_p, out_p), _MODEL_PRICING["gpt-4o-mini"])

    def test_user_custom_pinned_model(self) -> None:
        # gpt-5.4-mini-2026-03-17 is the user's actual env model.
        in_p, out_p = lookup_pricing("gpt-5.4-mini-2026-03-17")
        self.assertEqual((in_p, out_p), _MODEL_PRICING["gpt-5.4-mini"])

    def test_case_insensitive(self) -> None:
        in_p, out_p = lookup_pricing("GPT-4O-MINI")
        self.assertEqual((in_p, out_p), (0.15, 0.60))

    def test_unknown_model_falls_back_to_default(self) -> None:
        in_p, out_p = lookup_pricing("totally-unknown-model-xyz")
        self.assertEqual((in_p, out_p), _MODEL_PRICING["_default"])

    def test_none_model_returns_default(self) -> None:
        self.assertEqual(lookup_pricing(None), _MODEL_PRICING["_default"])

    def test_empty_model_returns_default(self) -> None:
        self.assertEqual(lookup_pricing(""), _MODEL_PRICING["_default"])

    def test_env_override_takes_precedence(self) -> None:
        with patch.dict(
            os.environ,
            {"OPENAI_INPUT_PRICE_PER_1M": "5.00", "OPENAI_OUTPUT_PRICE_PER_1M": "20.00"},
        ):
            # Even for known model, env override wins.
            self.assertEqual(lookup_pricing("gpt-4o-mini"), (5.00, 20.00))
            # And for unknown model.
            self.assertEqual(lookup_pricing("unknown-x"), (5.00, 20.00))

    def test_env_override_invalid_value_ignored(self) -> None:
        with patch.dict(
            os.environ,
            {"OPENAI_INPUT_PRICE_PER_1M": "not-a-number", "OPENAI_OUTPUT_PRICE_PER_1M": "20.00"},
        ):
            # Falls back to table.
            self.assertEqual(lookup_pricing("gpt-4o-mini"), (0.15, 0.60))

    def test_env_override_partial_ignored(self) -> None:
        # Only setting one of the two should NOT enable override.
        with patch.dict(os.environ, {"OPENAI_INPUT_PRICE_PER_1M": "5.00"}):
            self.assertEqual(lookup_pricing("gpt-4o-mini"), (0.15, 0.60))


class ComputeCostTests(unittest.TestCase):
    def test_basic_arithmetic(self) -> None:
        # gpt-4o-mini: $0.15/1M input, $0.60/1M output
        # 1,000,000 input tokens = $0.15, 1,000,000 output tokens = $0.60
        cost = compute_cost_usd(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model_name="gpt-4o-mini",
        )
        self.assertEqual(cost, 0.15 + 0.60)

    def test_typical_query(self) -> None:
        # ~3000 input + ~100 output for a typical agent ReAct turn
        cost = compute_cost_usd(
            input_tokens=3000,
            output_tokens=100,
            model_name="gpt-4o-mini",
        )
        # 3000 * 0.15 / 1M + 100 * 0.60 / 1M = 0.00045 + 0.00006 = 0.00051
        self.assertAlmostEqual(cost, 0.00051, places=5)

    def test_zero_tokens(self) -> None:
        self.assertEqual(
            compute_cost_usd(input_tokens=0, output_tokens=0, model_name="gpt-4o"),
            0.0,
        )

    def test_unknown_model_uses_default(self) -> None:
        # Should not crash; uses _default pricing
        cost = compute_cost_usd(
            input_tokens=10000,
            output_tokens=500,
            model_name="bogus-model-xyz",
        )
        # Default is gpt-4o-mini: 10000*0.15/1M + 500*0.60/1M = 0.0015 + 0.0003
        self.assertAlmostEqual(cost, 0.0018, places=5)


class FormatCostTests(unittest.TestCase):
    def test_default_decimals(self) -> None:
        self.assertEqual(format_cost_usd(0.0123456), "$0.0123")

    def test_custom_decimals(self) -> None:
        self.assertEqual(format_cost_usd(0.0123456, decimals=2), "$0.01")

    def test_zero(self) -> None:
        self.assertEqual(format_cost_usd(0.0), "$0.0000")

    def test_large_value(self) -> None:
        self.assertEqual(format_cost_usd(123.456), "$123.4560")


if __name__ == "__main__":
    unittest.main()
