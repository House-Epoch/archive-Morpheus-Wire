"""The `openai-sol` tier is one continuous Sol attempt, then a recorded Grok call.

Live 2026-09-04: expand_prompt_agent (the only openai-sol agent) went through
the default 3 x 180 s transport tree against Sol at effort high, discarded
three legitimate in-flight answers, and the whole outline job died as a bare
``TimeoutError`` with no second provider asked. These tests pin the shape that
retires that: one bounded window for Sol, the wave spec's effort preserved on
both lanes, and the fallback recorded in usage exactly like Chrono's.

No network: `httpx.AsyncClient` is replaced by a scripted stand-in.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.agents import runner as runner_module  # noqa: E402
from storyatom.config import load_config  # noqa: E402
from storyatom.context.assembly import Payload  # noqa: E402
from storyatom.llm import client as client_module  # noqa: E402
from storyatom.llm.client import (  # noqa: E402
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    SOL_FALLBACK_MODEL,
    SOL_REQUEST_TIMEOUT_SECONDS,
    ClientPool,
    LlmError,
    LlmResult,
    RetryPolicy,
    chat_json_sol_tier,
    sol_request_timeout_seconds,
)
from storyatom.waves.spec import AGENTS  # noqa: E402
from tests.test_llm_client import (  # noqa: E402
    _ok_payload,
    _Response,
    _ScriptedTransport,
    make_config,
)


def _answer(provider: str, model: str) -> LlmResult:
    return LlmResult(
        content='{"nodes": []}',
        model=model,
        finish_reason="stop",
        input_tokens=1,
        output_tokens=1,
        provider=provider,
        usage_raw={},
    )


class SolTierLaneTests(unittest.IsolatedAsyncioTestCase):
    _retry = RetryPolicy(attempts=2, base_delay=0.0, max_delay=0.0)

    def _pool(self, **overrides: Any) -> ClientPool:
        return ClientPool(
            make_config(**overrides), retry=self._retry, conv_id="sol-test"
        )

    async def _sol(self, script: list[Any], **overrides: Any):
        transport = _ScriptedTransport(script)
        pool = self._pool(**overrides)
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            result = await chat_json_sol_tier(
                pool,
                "system",
                "user",
                reasoning_effort="high",
                retry=self._retry,
                lane="expand_prompt_agent",
            )
        return result, transport

    async def test_sol_success_keeps_the_spec_effort_and_never_calls_grok(self) -> None:
        result, transport = await self._sol(
            [_Response(200, _ok_payload('{"nodes": []}'))], openai_api="sk-test"
        )
        self.assertEqual(result.provider, "openai")
        self.assertEqual(len(transport.requests), 1)
        request = transport.requests[0]
        self.assertIn("api.openai.com", request["url"])
        self.assertEqual(request["body"]["reasoning_effort"], "high")
        self.assertNotIn("fallback_from", result.usage_raw or {})

    async def test_sol_gets_one_continuous_window_then_grok_at_the_same_effort(self) -> None:
        pool = self._pool(openai_api="sk-test")
        with mock.patch.object(
            client_module,
            "chat_json_with_retry",
            new=mock.AsyncMock(
                side_effect=[TimeoutError(), _answer("xai", SOL_FALLBACK_MODEL)]
            ),
        ) as call:
            result = await chat_json_sol_tier(
                pool, "system", "user", reasoning_effort="high", retry=self._retry
            )

        self.assertEqual(call.await_count, 2)
        primary, fallback = call.await_args_list
        self.assertEqual(primary.args[0].provider, "openai")
        self.assertEqual(primary.args[0].timeout, SOL_REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(primary.kwargs["retry"].attempts, 1)
        self.assertEqual(primary.kwargs["reasoning_effort"], "high")
        self.assertEqual(fallback.args[0].provider, "xai")
        self.assertEqual(fallback.args[0].model, SOL_FALLBACK_MODEL)
        self.assertEqual(fallback.args[0].timeout, DEFAULT_REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(fallback.kwargs["retry"].attempts, self._retry.attempts)
        self.assertEqual(fallback.kwargs["reasoning_effort"], "high")
        self.assertEqual(result.provider, "xai")
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertEqual(raw["fallback_model"], SOL_FALLBACK_MODEL)
        self.assertEqual(raw["fallback_effort"], "high")
        # A bare TimeoutError has no message; the recorded reason still names it.
        self.assertEqual(raw["fallback_reason"], "TimeoutError")

    async def test_openai_http_error_falls_back_to_grok(self) -> None:
        result, transport = await self._sol(
            [
                _Response(503, text="sol unavailable"),
                _Response(503, text="sol unavailable"),
                _Response(200, _ok_payload('{"nodes": []}')),
            ],
            openai_api="sk-test",
        )
        # One Sol attempt (5xx is retryable, but the Sol lane is one window),
        # then the xAI lane under the ordinary retry policy.
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 3)
        self.assertIn("api.openai.com", transport.requests[0]["url"])
        self.assertIn("api.x.ai", transport.requests[1]["url"])
        self.assertEqual(transport.requests[1]["body"]["model"], SOL_FALLBACK_MODEL)
        self.assertEqual(transport.requests[1]["body"]["reasoning_effort"], "high")
        self.assertIn("HTTP 503", (result.usage_raw or {})["fallback_reason"])

    async def test_missing_openai_key_uses_grok_directly(self) -> None:
        result, transport = await self._sol(
            [_Response(200, _ok_payload('{"nodes": []}'))]
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 1)
        self.assertIn("OPENAI_API is not set", (result.usage_raw or {})["fallback_reason"])

    async def test_missing_both_keys_names_the_lane_and_the_gap(self) -> None:
        pool = self._pool(openai_api="", xai_api_key="")
        with self.assertRaises(LlmError) as ctx:
            await chat_json_sol_tier(
                pool,
                "system",
                "user",
                reasoning_effort="high",
                retry=self._retry,
                lane="expand_prompt_agent",
            )
        message = str(ctx.exception)
        self.assertIn("expand_prompt_agent", message)
        self.assertIn("XAI_API_KEY", message)
        self.assertIn(SOL_FALLBACK_MODEL, message)

    def test_tier_client_carries_the_configured_sol_window(self) -> None:
        pool = self._pool(openai_api="sk-test", openai_request_timeout=321.0)
        self.assertEqual(pool.for_model("openai-sol").timeout, 321.0)
        self.assertEqual(pool.for_model("grok-4.3").timeout, DEFAULT_REQUEST_TIMEOUT_SECONDS)

    def test_sol_window_falls_back_to_the_default_for_stale_configs(self) -> None:
        self.assertEqual(sol_request_timeout_seconds(object()), SOL_REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(
            sol_request_timeout_seconds(make_config(openai_request_timeout=0.0)),
            SOL_REQUEST_TIMEOUT_SECONDS,
        )
        self.assertEqual(
            sol_request_timeout_seconds(make_config(openai_request_timeout=900.0)),
            900.0,
        )

    def test_env_sets_the_sol_window_and_refuses_non_positive_values(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_REQUEST_TIMEOUT_SECONDS": "720"}, clear=True):
            self.assertEqual(load_config().openai_request_timeout, 720.0)
        with mock.patch.dict(os.environ, {"OPENAI_REQUEST_TIMEOUT_SECONDS": "0"}, clear=True):
            self.assertEqual(load_config().openai_request_timeout, 540.0)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(load_config().openai_request_timeout, 540.0)

    def test_the_whole_tree_fits_the_embedding_subprocess_lease(self) -> None:
        # Morpheus Wire runs Story Atom under a 1,206 s subprocess watchdog.
        # Sol window + the xAI lane's full default retry tree must end first.
        xai_tree = client_module.transport_tree_budget_seconds(
            timeout=DEFAULT_REQUEST_TIMEOUT_SECONDS, retry=RetryPolicy()
        )
        self.assertLess(SOL_REQUEST_TIMEOUT_SECONDS + xai_tree, 1_206.0)


class ChronoFallbackEffortTests(unittest.TestCase):
    def test_chrono_fallback_runs_at_xai_production_default(self) -> None:
        # Live 2026-09-04: grok-4.6 at effort low answered a feature-length
        # chrono with five events and has_more=true, and the outline shipped
        # as a five-moment film. xhigh cannot finish inside the window; high
        # is xAI's documented production default and reads the whole source.
        self.assertEqual(client_module.CHRONO_FALLBACK_EFFORT, "high")


class RunnerDispatchTests(unittest.IsolatedAsyncioTestCase):
    """`call_agent` routes the openai-sol tier through the Sol lane."""

    def _payload(self) -> Payload:
        return Payload(system="sys", user="usr", segments=[], prefix_hash="p", images=[])

    async def _dispatch(self, spec, pool: Any) -> tuple[mock.AsyncMock, mock.AsyncMock]:
        from storyatom.store.db import Store
        store = Store(Path(":memory:"), "fixture")
        self.addCleanup(store.close)
        sol = mock.AsyncMock(return_value=_answer("openai", "gpt-5.6-sol"))
        plain = mock.AsyncMock(return_value=_answer("xai", "grok-4.3"))
        with mock.patch.object(runner_module, "chat_json_sol_tier", new=sol), mock.patch.object(
            runner_module, "chat_json_with_retry", new=plain
        ):
            await runner_module.call_agent(
                spec=spec,
                payload=self._payload(),
                client=object(),
                store=store,
                run="run1",
                client_pool=pool,
            )
        return sol, plain

    async def test_expand_prompt_uses_one_tier_submission_with_its_effort(self) -> None:
        spec = AGENTS["expand_prompt_agent"]
        self.assertEqual(spec.model, "openai-sol")
        pool = mock.Mock(spec=["explicit_client", "config"])
        sol, plain = await self._dispatch(spec, pool)
        self.assertEqual(sol.await_count, 0)
        self.assertEqual(plain.await_count, 1)
        self.assertEqual(plain.await_args.kwargs["reasoning_effort"], spec.reasoning_effort)
        self.assertEqual(plain.await_args.kwargs["retry"].attempts, 1)

    async def test_a_grok_tier_agent_keeps_the_plain_tier_client(self) -> None:
        spec = AGENTS["synopsis_agent"]
        self.assertNotEqual(spec.model, "openai-sol")
        pool = mock.Mock(spec=["explicit_client", "config"])
        sol, plain = await self._dispatch(spec, pool)
        self.assertEqual(sol.await_count, 0)
        self.assertEqual(plain.await_count, 1)

    async def test_without_a_pool_the_sol_agent_uses_its_tier_client(self) -> None:
        sol, plain = await self._dispatch(AGENTS["expand_prompt_agent"], None)
        self.assertEqual(sol.await_count, 0)
        self.assertEqual(plain.await_count, 1)


if __name__ == "__main__":
    unittest.main()
