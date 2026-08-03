"""Provider keys must be found even when the env var name is cased differently."""

from __future__ import annotations

import importlib
import os
import unittest
from unittest import mock

import storyatom.config as config_module


class EnvLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        importlib.reload(config_module)

    def _clear(self) -> dict[str, str]:
        """Env with every casing of the provider keys removed."""
        return {
            k: v
            for k, v in os.environ.items()
            if k.lower() not in ("deepseek_api", "xai_api_key")
        }

    def test_exact_name_wins(self) -> None:
        env = self._clear()
        env["DEEPSEEK_API"] = "exact"
        env["Deepseek_api"] = "variant"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config_module.load_config().deepseek_api, "exact")

    def test_case_variant_is_found(self) -> None:
        # A key exported as `Deepseek_api` used to read as unset, which silently
        # routed every DeepSeek phase to xAI instead of failing loudly.
        env = self._clear()
        env["Deepseek_api"] = "variant"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config_module.load_config().deepseek_api, "variant")

    def test_missing_key_still_reads_empty(self) -> None:
        with mock.patch.dict(os.environ, self._clear(), clear=True):
            self.assertEqual(config_module.load_config().deepseek_api, "")

    def test_blank_value_does_not_shadow_a_populated_variant(self) -> None:
        env = self._clear()
        env["DEEPSEEK_API"] = "   "
        env["Deepseek_api"] = "variant"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config_module.load_config().deepseek_api, "variant")


if __name__ == "__main__":
    unittest.main()
