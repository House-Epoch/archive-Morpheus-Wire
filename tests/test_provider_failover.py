"""DeepSeek stays first choice; xAI covers the calls it cannot take.

A live trailer lost 8 of its 17 frames to DeepSeek HTTP 503 — "Service is too
busy. We advise users to temporarily switch to alternative LLM API service
providers." The runner ignored that advice, because only billing failures
crossed to xAI. Each failed call became a stub frame with empty cast and a
default camera, and the run still reported `in_scope: True`.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.agents.base import AgentBase, AgentError  # noqa: E402
from storyatom.config import Config  # noqa: E402
from storyatom.llm.xai_client import LlmError, LlmResult  # noqa: E402
from storyatom.sandbox.project import SandboxProject  # noqa: E402


def _config(root: Path) -> Config:
    return Config(
        xai_api_key="xai-key",
        xai_base_url="https://api.x.ai/v1",
        xai_model="grok-4.3",
        xai_service_tier="standard",
        deepseek_api="ds-key",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_model="deepseek-v4-flash",
        host="127.0.0.1",
        port=8787,
        sandbox_root=root,
        creative_freedom="balanced",
        scope="comic",
        max_concurrency=1,
        max_upload_mb=25,
        prompts_dir=ROOT / "agent_prompts",
        workspace_root=ROOT,
    )


def _ok(text: str = '{"ok": true}') -> LlmResult:
    return LlmResult(
        content=text,
        model="grok-4.3",
        finish_reason="stop",
        input_tokens=1,
        output_tokens=1,
        provider="xai",
    )


class FailoverTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.project = SandboxProject.create(root, "failover", scope="comic")
        self.agent = AgentBase(_config(root), self.project)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _wire(self, deepseek_error: LlmError | None):
        """DeepSeek raises (or not); xAI always answers."""
        calls = {"deepseek": 0, "xai": 0}

        async def ds(*a, **k):
            calls["deepseek"] += 1
            if deepseek_error:
                raise deepseek_error
            return _ok()

        async def xai(*a, **k):
            calls["xai"] += 1
            return _ok()

        self.agent.deepseek.chat_json = ds
        self.agent.xai.chat_json = xai
        return calls

    async def _run(self):
        return await self.agent.run_json(
            role="TEST",
            provider="deepseek",
            role_prompt_file="frame_agent.md",
            source_grid="",
            context_block="",
            freedom="balanced",
            scope="comic",
            max_tokens=64,
        )

    async def test_a_busy_deepseek_is_served_by_xai(self):
        calls = self._wire(LlmError("busy", status_code=503, provider="deepseek"))
        await self._run()
        self.assertEqual(calls["deepseek"], 1)
        self.assertEqual(calls["xai"], 1, "the 503 should have crossed to xAI")

    async def test_a_transient_failure_does_not_demote_deepseek(self):
        """The next call must still try DeepSeek first."""
        self._wire(LlmError("busy", status_code=503, provider="deepseek"))
        await self._run()
        self.assertIsNone(
            self.agent._deepseek_disabled_reason,
            "a momentary spike must not move the whole run onto the fallback",
        )
        self.assertEqual(self.agent._transient_failovers, 1)

    async def test_rate_limit_and_5xx_all_cross(self):
        for code in (408, 429, 500, 502, 503):
            with self.subTest(code=code):
                agent = AgentBase(_config(Path(self._tmp.name)), self.project)
                self.agent = agent
                calls = self._wire(LlmError("x", status_code=code, provider="deepseek"))
                await self._run()
                self.assertEqual(calls["xai"], 1)
                self.assertIsNone(agent._deepseek_disabled_reason)

    async def test_billing_failure_still_demotes_deepseek_for_the_whole_job(self):
        self._wire(LlmError("no credit", status_code=402, provider="deepseek"))
        await self._run()
        self.assertIsNotNone(self.agent._deepseek_disabled_reason)
        self.assertIn("insufficient balance", self.agent._deepseek_disabled_reason)

    async def test_a_real_error_is_not_masked_by_the_fallback(self):
        """400/401 are faults in our request; serving them from xAI hides a bug."""
        for code in (400, 401):
            with self.subTest(code=code):
                self.agent = AgentBase(_config(Path(self._tmp.name)), self.project)
                calls = self._wire(LlmError("bad request", status_code=code, provider="deepseek"))
                with self.assertRaises((LlmError, AgentError)):
                    await self._run()
                self.assertEqual(calls["xai"], 0)

    async def test_a_healthy_deepseek_is_never_bypassed(self):
        calls = self._wire(None)
        await self._run()
        self.assertEqual(calls["deepseek"], 1)
        self.assertEqual(calls["xai"], 0)
        self.assertEqual(self.agent._transient_failovers, 0)


if __name__ == "__main__":
    unittest.main()
