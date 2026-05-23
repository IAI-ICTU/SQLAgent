import unittest

from src.services.model_registry import (
    ModelRegistryError,
    registry_for_mode,
    recommendations_for_mode,
    resolve_model_ref,
    validate_enabled_model_values,
)


class ModelRegistryTests(unittest.TestCase):
    def test_unprefixed_openai_model_remains_direct_compatible(self) -> None:
        resolved = resolve_model_ref("gpt-5.5", provider_mode="direct")

        self.assertEqual(resolved.provider_mode, "direct")
        self.assertEqual(resolved.provider, "openai")
        self.assertEqual(resolved.provider_model_id, "gpt-5.5")

    def test_openai_prefix_alias_resolves_to_direct_openai(self) -> None:
        resolved = resolve_model_ref("openai:gpt-5.5", provider_mode="direct")

        self.assertEqual(resolved.value, "gpt-5.5")
        self.assertEqual(resolved.provider, "openai")

    def test_openrouter_mode_rejects_direct_models(self) -> None:
        with self.assertRaisesRegex(ModelRegistryError, "OpenRouter mode"):
            resolve_model_ref("gpt-5.5", provider_mode="openrouter")

    def test_direct_mode_rejects_openrouter_models(self) -> None:
        with self.assertRaisesRegex(ModelRegistryError, "Direct provider mode"):
            resolve_model_ref("openrouter:openai/gpt-5.5", provider_mode="direct")

    def test_enabled_preferences_are_mode_scoped(self) -> None:
        values = validate_enabled_model_values(
            ["openrouter:openai/gpt-5.5", "openrouter:openai/gpt-5.5"],
            provider_mode="openrouter",
        )
        self.assertEqual(values, ["openrouter:openai/gpt-5.5"])

        with self.assertRaisesRegex(ModelRegistryError, "not available"):
            validate_enabled_model_values(["gpt-5.5"], provider_mode="openrouter")

    def test_recommendations_differ_by_mode(self) -> None:
        self.assertEqual(recommendations_for_mode("direct")["analysis"], "anthropic:claude-sonnet-4-6")
        self.assertEqual(recommendations_for_mode("openrouter")["analysis"], "openrouter:anthropic/claude-sonnet-4.6")

    def test_existing_tweaks_models_remain_valid_direct_models(self) -> None:
        current_tweaks_values = [
            "gpt-5.5",
            "gpt-5.4",
            "gpt-5.4-mini",
            "gpt-5.4-nano",
            "gpt-5.1",
            "gpt-5-mini",
            "gpt-4.1",
            "gpt-4o-mini",
        ]

        direct_values = {record.value for record in registry_for_mode("direct")}
        for value in current_tweaks_values:
            self.assertIn(value, direct_values)
            self.assertEqual(resolve_model_ref(value, provider_mode="direct").provider, "openai")

    def test_recommendations_exist_in_their_mode_registry(self) -> None:
        for mode in ("direct", "openrouter"):
            mode_values = {record.value for record in registry_for_mode(mode)}
            for value in recommendations_for_mode(mode).values():
                self.assertIn(value, mode_values)


if __name__ == "__main__":
    unittest.main()
