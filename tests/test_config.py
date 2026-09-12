"""Config resolves the things a v1.5 run needs before it can start.

The wave spec names a model *tier*; config is the only place that knows which
concrete model and which provider key serve it. If that resolution is wrong the
run still starts, so it is worth pinning.
"""

from __future__ import annotations

import dataclasses
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.config import (  # noqa: E402
    DEFAULT_GATE_WAVES,
    GATE_WORTHY_WAVES,
    MODEL_TIERS,
    Config,
    load_config,
)


def make_config(**overrides: object) -> Config:
    """A Config built from literals — no env, no .env, no machine dependence."""
    base = Config(
        xai_api_key="xai-key",
        xai_base_url="https://api.x.ai/v1",
        xai_model="grok-4.3",
        xai_service_tier="standard",
        deepseek_api="ds-key",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        host="127.0.0.1",
        port=8787,
        sandbox_root=Path("/sandboxes"),
        creative_freedom="balanced",
        scope="full-feature",
        max_concurrency=4,
        max_upload_mb=25,
        prompts_dir=ROOT / "agent_prompts",
        workspace_root=ROOT,
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


class ModelMapTests(unittest.TestCase):
    def test_map_resolves_all_tiers(self) -> None:
        cfg = make_config()
        self.assertEqual(
            cfg.model_map,
            {
                "grok-4.3": "grok-4.3",
                "grok-4.6": "grok-4.6",
                "deepseek-v4": "deepseek-v4-flash",
                "openai-sol": "gpt-5.6-sol",
                "openai-astra": "gpt-6-astra",
            },
        )
        self.assertEqual(set(cfg.model_map), set(MODEL_TIERS))

    def test_tier_is_not_the_model_id(self) -> None:
        # The whole reason for the indirection: swapping the model behind a tier
        # is an env var, not an edit to every AgentSpec that names the tier.
        cfg = make_config(xai_model="grok-4.4-preview", deepseek_model="deepseek-v4.1")
        self.assertEqual(cfg.model_for("grok-4.3"), "grok-4.4-preview")
        self.assertEqual(cfg.model_for("deepseek-v4"), "deepseek-v4.1")

    def test_provider_settings_carry_the_env_var_name(self) -> None:
        cfg = make_config()
        xai = cfg.provider_settings("grok-4.3")
        self.assertEqual(xai.provider, "xai")
        self.assertEqual(xai.api_key_env, "XAI_API_KEY")
        self.assertEqual(xai.api_key, "xai-key")
        self.assertEqual(xai.base_url, "https://api.x.ai/v1")

        ds = cfg.provider_settings("deepseek-v4")
        self.assertEqual(ds.provider, "deepseek")
        self.assertEqual(ds.api_key_env, "DEEPSEEK_API")
        self.assertEqual(ds.api_key, "ds-key")

    def test_unknown_tier_raises_and_names_the_tiers(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            make_config().provider_settings("gpt-9")
        message = str(ctx.exception)
        self.assertIn("gpt-9", message)
        for tier in MODEL_TIERS:
            self.assertIn(tier, message)

    def test_odd_service_tier_falls_back_to_standard(self) -> None:
        # Preserves the v1 guard: xAI accepts standard | priority and nothing else.
        self.assertEqual(
            make_config(xai_service_tier="turbo").provider_settings("grok-4.3").service_tier,
            "standard",
        )
        self.assertEqual(
            make_config(xai_service_tier="priority").provider_settings("grok-4.3").service_tier,
            "priority",
        )


class PathTests(unittest.TestCase):
    def test_prompt_dirs_hang_off_prompts_dir(self) -> None:
        cfg = make_config()
        self.assertEqual(cfg.agents_dir, cfg.prompts_dir / "agents")
        self.assertEqual(cfg.shared_context_dir, cfg.prompts_dir / "shared_context")
        self.assertEqual(cfg.design_dir, cfg.prompts_dir / "design")

    def test_prompt_dirs_exist_in_the_repo(self) -> None:
        cfg = make_config()
        for path in (cfg.agents_dir, cfg.shared_context_dir, cfg.design_dir):
            self.assertTrue(path.is_dir(), f"missing prompt directory: {path}")
        self.assertTrue((cfg.agents_dir / "cast_agent" / "1_role.md").is_file())
        self.assertTrue((cfg.shared_context_dir / "scope" / "feature_length.md").is_file())

    def test_store_path_is_per_project(self) -> None:
        cfg = make_config(sandbox_root=Path("/tmp/sandboxes"))
        self.assertEqual(cfg.store_path("alpha"), Path("/tmp/sandboxes/alpha/store.db"))
        self.assertNotEqual(cfg.store_path("alpha"), cfg.store_path("beta"))

    def test_store_path_sits_under_its_sandbox(self) -> None:
        cfg = make_config()
        self.assertEqual(cfg.store_path("alpha").parent, cfg.sandbox_for("alpha"))


class GateWaveTests(unittest.TestCase):
    def test_default_is_the_one_that_pays_for_itself(self) -> None:
        self.assertEqual(make_config().gate_waves, ("3.5",))
        self.assertEqual(DEFAULT_GATE_WAVES, ("3.5",))

    def test_defaults_are_all_gate_worthy(self) -> None:
        for wave in DEFAULT_GATE_WAVES:
            self.assertIn(wave, GATE_WORTHY_WAVES)

    def _env_without_gates(self) -> dict[str, str]:
        return {
            k: v
            for k, v in os.environ.items()
            if k.lower() != "storyatom_gate_waves"
        }

    def test_env_supplies_a_list(self) -> None:
        env = self._env_without_gates()
        env["STORYATOM_GATE_WAVES"] = "1, 2 ,3.5"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(load_config().gate_waves, ("1", "2", "3.5"))

    def test_none_means_no_gates(self) -> None:
        env = self._env_without_gates()
        env["STORYATOM_GATE_WAVES"] = "none"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(load_config().gate_waves, ())

    def test_unset_falls_back_to_the_default(self) -> None:
        with mock.patch.dict(os.environ, self._env_without_gates(), clear=True):
            self.assertEqual(load_config().gate_waves, DEFAULT_GATE_WAVES)

    def test_an_unknown_wave_is_recorded_not_corrected(self) -> None:
        # Constraint 1: config records what it was told. A typo gates nothing and
        # the runner is what reports it; nothing here rewrites "3,5" into "3.5".
        env = self._env_without_gates()
        env["STORYATOM_GATE_WAVES"] = "3,5"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(load_config().gate_waves, ("3", "5"))


class OpenAIConfigTests(unittest.TestCase):
    def test_openai_is_optional_and_reads_either_name(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API": "sk-named"}, clear=True):
            cfg = load_config()
            self.assertEqual(cfg.openai_api, "sk-named")
            self.assertEqual(cfg.openai_model, "gpt-5.6-sol")
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-alias"}, clear=True):
            self.assertEqual(load_config().openai_api, "sk-alias")
        with mock.patch.dict(
            os.environ,
            {"OPENAI_API": "sk-named", "OPENAI_API_KEY": "sk-alias"},
            clear=True,
        ):
            self.assertEqual(load_config().openai_api, "sk-named")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(load_config().openai_api, "")

    def test_openai_sol_tier_uses_the_openai_settings(self) -> None:
        cfg = make_config(openai_api="sk-sol", openai_model="gpt-5.6-sol")
        settings = cfg.provider_settings("openai-sol")
        self.assertEqual(settings.provider, "openai")
        self.assertEqual(settings.model, "gpt-5.6-sol")
        self.assertEqual(settings.api_key, "sk-sol")
        self.assertEqual(settings.api_key_env, "OPENAI_API")


if __name__ == "__main__":
    unittest.main()
