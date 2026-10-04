"""The transport layer routes, waits and reports — and judges nothing.

Three properties are worth the test: a missing provider key stops the run
instead of rerouting it, a retry happens for transport faults and for nothing
else, and an image never reaches a provider that cannot read one.

No network: `httpx.AsyncClient` is replaced by a scripted stand-in, and the
backoff sleep is injected.
"""

from __future__ import annotations

import asyncio
import dataclasses
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.config import MODEL_TIERS, Config  # noqa: E402
from storyatom.llm import client as client_module  # noqa: E402
from storyatom.llm.client import (  # noqa: E402
    CHRONO_FALLBACK_EFFORT,
    CHRONO_FALLBACK_MODEL,
    CHRONO_OPENAI_EFFORT,
    CHRONO_REQUEST_TIMEOUT_SECONDS,
    CHRONO_SINGLE_LANE_TIMEOUT_SECONDS,
    ClientPool,
    LlmError,
    LlmResult,
    OpenAICompatClient,
    RetryPolicy,
    chat_json_chrono,
    chat_json_with_retry,
)

# One PNG-ish byte string. The client only reads and base64s it.
PIXEL = b"\x89PNG\r\n\x1a\n-not-a-real-png"


def make_config(**overrides: Any) -> Config:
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
    return dataclasses.replace(base, **overrides)


def test_external_operator_never_constructs_provider_transport(monkeypatch):
    monkeypatch.setenv("STORYATOM_EXTERNAL_OPERATOR", "1")
    pool = ClientPool(make_config(xai_api_key="", deepseek_api=""), conv_id="project_test")
    for tier in MODEL_TIERS:
        client = pool.for_model(tier)
        assert client.provider == "external_operator"
        assert client.model == "client_reasoning"
        with unittest.TestCase().assertRaisesRegex(RuntimeError, "durable host journal"):
            asyncio.run(client.chat_json())
    assert pool._clients == {}


class _Response:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload


def _ok_payload(content: str = '{"ok": true}') -> dict:
    return {
        "model": "grok-4.3",
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 3},
    }


class _ScriptedTransport:
    """Stands in for `httpx.AsyncClient`, replaying a scripted list of outcomes.

    Constructed once and returned for every `httpx.AsyncClient(...)` call so the
    script and the request log survive across retries.
    """

    def __init__(self, script: Sequence[Any]) -> None:
        self.script = list(script)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> "_ScriptedTransport":
        return self

    async def __aenter__(self) -> "_ScriptedTransport":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    async def post(self, url: str, headers: dict | None = None, json: dict | None = None):
        self.requests.append({"url": url, "headers": headers or {}, "body": json or {}})
        # IndexError here means the code under test made more calls than the
        # test scripted, which is exactly what these tests are counting.
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _Clock:
    """Records what the retry wrapper would have slept, instead of sleeping."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)


def _client(provider: str = "xai", **kwargs: Any) -> OpenAICompatClient:
    return OpenAICompatClient(
        api_key="k",
        base_url="https://example.invalid/v1",
        model="test-model",
        provider=provider,
        **kwargs,
    )


class ClientPoolTests(unittest.TestCase):
    def test_global_viewer_has_one_bounded_whole_graph_window(self) -> None:
        from storyatom.waves.spec import AGENTS
        pool = ClientPool(make_config(), conv_id='test-project')
        ordinary = pool.for_model(AGENTS['viewer_agent'].model)
        viewer = pool.for_agent(AGENTS['viewer_agent'])
        self.assertEqual(viewer.timeout, 1800.0)
        self.assertEqual(ordinary.timeout, 180.0)
        self.assertEqual(viewer.model, ordinary.model)
        self.assertEqual(viewer.max_output_tokens, ordinary.max_output_tokens)
        self.assertIs(pool.for_agent(AGENTS['viewer_agent']), viewer)

    def test_default_transport_tree_fits_the_durable_recovery_window(self) -> None:
        self.assertLessEqual(
            client_module.transport_tree_budget_seconds(
                provider_lanes=client_module.MAX_SEQUENTIAL_PROVIDER_LANES
            ),
            client_module.MAX_DEFAULT_TRANSPORT_TREE_SECONDS,
        )
        self.assertEqual(client_module.DEFAULT_REQUEST_TIMEOUT_SECONDS, 180.0)
        self.assertEqual(client_module.DEFAULT_RETRY.attempts, 3)

    def test_missing_xai_key_names_the_env_var(self) -> None:
        pool = ClientPool(make_config(xai_api_key=""), conv_id="test-project")
        with self.assertRaises(LlmError) as ctx:
            pool.for_model("grok-4.3")
        self.assertIn("XAI_API_KEY", str(ctx.exception))
        self.assertIn("grok-4.3", str(ctx.exception))

    def test_missing_deepseek_key_stops_rather_than_rerouting(self) -> None:
        # v1 fell back to the other provider here, so an unset key produced a run
        # that finished and reported success having used the wrong model
        # throughout. The pool must refuse, not substitute.
        pool = ClientPool(make_config(deepseek_api=""), conv_id="test-project")
        with self.assertRaises(LlmError) as ctx:
            pool.for_model("deepseek-v4")
        message = str(ctx.exception)
        self.assertIn("DEEPSEEK_API", message)
        self.assertNotIn("xai-key", message)
        # And the xAI tier is still usable — the refusal is per tier.
        self.assertEqual(pool.for_model("grok-4.3").provider, "xai")

    def test_each_tier_gets_its_provider_and_concrete_model(self) -> None:
        pool = ClientPool(make_config(openai_api="openai-key"), conv_id="storyatom-proj")
        grok = pool.for_model("grok-4.3")
        deepseek = pool.for_model("deepseek-v4")
        sol = pool.for_model("openai-sol")

        self.assertEqual(grok.provider, "xai")
        self.assertEqual(grok.model, "grok-4.3")
        self.assertEqual(grok.base_url, "https://api.x.ai/v1")
        self.assertEqual(grok.conv_id, "storyatom-proj")

        self.assertEqual(deepseek.provider, "deepseek")
        self.assertEqual(deepseek.model, "deepseek-v4-flash")
        self.assertEqual(deepseek.base_url, "https://api.deepseek.com")

        self.assertEqual(sol.provider, "openai")
        self.assertEqual(sol.model, "gpt-5.6-sol")
        self.assertEqual(sol.base_url, "https://api.openai.com/v1")

    def test_clients_are_reused(self) -> None:
        # A fresh client per call would hand out a fresh conversation id, and the
        # wave is the cache unit.
        pool = ClientPool(make_config(), conv_id="test-project")
        self.assertIs(pool.for_model("grok-4.3"), pool.for_model("grok-4.3"))

    def test_unknown_tier_names_the_known_tiers(self) -> None:
        pool = ClientPool(make_config(), conv_id="test-project")
        with self.assertRaises(LlmError) as ctx:
            pool.for_model("gpt-9")
        for tier in MODEL_TIERS:
            self.assertIn(tier, str(ctx.exception))


class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def _run(
        self,
        script: Sequence[Any],
        *,
        client: OpenAICompatClient | None = None,
        retry: RetryPolicy = RetryPolicy(attempts=3, base_delay=1.0, max_delay=8.0),
        **kwargs: Any,
    ):
        transport = _ScriptedTransport(script)
        clock = _Clock()
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            result = await chat_json_with_retry(
                client or _client(),
                "system",
                "user",
                retry=retry,
                sleep=clock.sleep,
                **kwargs,
            )
        return result, transport, clock

    async def test_503_is_retried(self) -> None:
        result, transport, clock = await self._run(
            [_Response(503, text="Service is too busy"), _Response(200, _ok_payload())]
        )
        self.assertEqual(result.content, '{"ok": true}')
        self.assertEqual(len(transport.requests), 2)
        self.assertEqual(clock.delays, [1.0])

    async def test_400_is_not_retried(self) -> None:
        transport = _ScriptedTransport([_Response(400, text="bad request")])
        clock = _Clock()
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await chat_json_with_retry(
                    _client(), "system", "user", sleep=clock.sleep
                )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(clock.delays, [])

    async def test_402_is_not_retried(self) -> None:
        transport = _ScriptedTransport([_Response(402, text="Insufficient Balance")])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await chat_json_with_retry(_client(), "system", "user", sleep=_Clock().sleep)
        self.assertTrue(ctx.exception.is_insufficient_balance)
        self.assertEqual(len(transport.requests), 1)

    async def test_bare_402_is_payment_required_even_without_copy(self) -> None:
        err = LlmError("openai HTTP 402: ", status_code=402, provider="openai", body="")
        self.assertTrue(err.is_insufficient_balance)

    async def test_429_quota_is_not_retried(self) -> None:
        transport = _ScriptedTransport(
            [_Response(429, text='{"error":{"code":"insufficient_quota"}}')]
        )
        clock = _Clock()
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await chat_json_with_retry(
                    _client(), "system", "user", sleep=clock.sleep
                )
        self.assertTrue(ctx.exception.is_insufficient_balance)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(clock.delays, [])

    async def test_timeouts_and_connection_faults_are_retried(self) -> None:
        result, transport, clock = await self._run(
            [
                httpx.ConnectTimeout("timed out"),
                httpx.ReadError("connection reset"),
                _Response(200, _ok_payload()),
            ]
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 3)
        self.assertEqual(clock.delays, [1.0, 2.0])

    async def test_each_attempt_has_a_wall_clock_deadline(self) -> None:
        client = _client(timeout=0.01)
        calls = 0

        async def never_finishes(*args: Any, **kwargs: Any) -> LlmResult:
            nonlocal calls
            calls += 1
            await asyncio.sleep(1.0)
            raise AssertionError("the attempt deadline did not cancel the call")

        client.chat_json = never_finishes  # type: ignore[method-assign]
        with self.assertRaises(TimeoutError):
            await chat_json_with_retry(
                client,
                "system",
                "user",
                retry=RetryPolicy(attempts=2, base_delay=0.0, max_delay=0.0),
            )
        self.assertEqual(calls, 2)

    async def test_attempts_are_capped_and_the_last_error_surfaces(self) -> None:
        transport = _ScriptedTransport([_Response(429, text="rate limited")] * 4)
        clock = _Clock()
        retry = RetryPolicy(attempts=4, base_delay=1.0, max_delay=3.0)
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await chat_json_with_retry(
                    _client(), "system", "user", retry=retry, sleep=clock.sleep
                )
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(len(transport.requests), 4)
        # 1, 2, then the cap — and no sleep after the attempt that gave up.
        self.assertEqual(clock.delays, [1.0, 2.0, 3.0])

    async def test_a_bad_answer_is_never_retried(self) -> None:
        # The rule this module exists to hold: 200 with unusable content is an
        # answer, not a transport fault. It is returned verbatim for an agent to
        # judge, never re-rolled by the transport layer.
        result, transport, clock = await self._run(
            [_Response(200, _ok_payload("I would rather not answer that."))]
        )
        self.assertEqual(result.content, "I would rather not answer that.")
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(clock.delays, [])

    async def test_empty_response_is_not_retried_either(self) -> None:
        result, transport, _ = await self._run(
            [_Response(200, {"choices": [{"message": {"content": ""}}]})]
        )
        self.assertEqual(result.content, "")
        self.assertEqual(len(transport.requests), 1)

    def test_backoff_is_exponential_and_capped(self) -> None:
        retry = RetryPolicy(attempts=6, base_delay=0.5, max_delay=4.0)
        self.assertEqual(
            [retry.delay_for(n) for n in range(1, 6)], [0.5, 1.0, 2.0, 4.0, 4.0]
        )


class ImageGatingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.image = Path(self._tmp.name) / "still.png"
        self.image.write_bytes(PIXEL)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def test_deepseek_refuses_an_image_call(self) -> None:
        transport = _ScriptedTransport([])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await _client("deepseek").chat_json(
                    "system", "user", images=[(self.image, "image/png")]
                )
        message = str(ctx.exception)
        self.assertIn("deepseek", message)
        self.assertIn("image_url", message)
        # Refused before anything left the machine, and not by stripping the
        # images and answering from the prose alone.
        self.assertEqual(transport.requests, [])

    async def test_deepseek_still_takes_a_text_call(self) -> None:
        transport = _ScriptedTransport([_Response(200, _ok_payload())])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            result = await _client("deepseek").chat_json("system", "user")
        self.assertEqual(result.provider, "deepseek")
        self.assertEqual(len(transport.requests), 1)

    async def test_the_pool_routes_deepseek_image_calls_into_the_same_refusal(self) -> None:
        pool = ClientPool(make_config(), conv_id="test-project")
        transport = _ScriptedTransport([])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError):
                await pool.chat_json(
                    "deepseek-v4", "system", "user", images=[(self.image, "image/png")]
                )
        self.assertEqual(transport.requests, [])

    async def test_xai_carries_the_image_parts(self) -> None:
        transport = _ScriptedTransport([_Response(200, _ok_payload())])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            await _client("xai").chat_json(
                "system", "user", images=[(self.image, "image/png")]
            )
        content = transport.requests[0]["body"]["messages"][1]["content"]
        self.assertEqual(content[0], {"type": "text", "text": "user"})
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))


class ShimTests(unittest.TestCase):
    def test_xai_client_re_exports_the_same_objects(self) -> None:
        # Re-exported rather than re-declared: a v1 test patching
        # `xai_client.OpenAICompatClient.chat_json` must patch the class v1.5 calls.
        from storyatom.llm import xai_client

        self.assertIs(xai_client.OpenAICompatClient, OpenAICompatClient)
        self.assertIs(xai_client.LlmError, LlmError)
        self.assertIs(xai_client.parse_json_loose, client_module.parse_json_loose)


if __name__ == "__main__":
    unittest.main()


class ConvIdIsRequiredTests(unittest.TestCase):
    """The most expensive mistake in the system, made inexpressible.

    Measured on wave 1 of a 27k-token source: with no conv_id every non-priming
    call reported 192 cached tokens out of 27,000 — 0.7% — and cost three times
    what it should. With a stable id the same calls report 61-81%. The output is
    byte-identical either way, so the only symptom is the invoice, which is why
    this is a constructor error rather than a warning or a convention.
    """

    def test_a_pool_cannot_be_built_without_one(self) -> None:
        with self.assertRaises(LlmError) as caught:
            ClientPool(make_config(), conv_id="")
        self.assertIn("conv_id", str(caught.exception))

    def test_the_id_reaches_the_header_that_carries_it(self) -> None:
        pool = ClientPool(make_config(), conv_id="interknotted-ep1")
        client = pool.for_model("grok-4.3")
        self.assertEqual(client.conv_id, "interknotted-ep1")

    def test_every_tier_of_one_pool_shares_the_id(self) -> None:
        # The wave is the cache unit, so two tiers in one run must not hand out
        # two ids — a fan-out that switches model mid-wave would otherwise pay a
        # second cache write for the same source.
        pool = ClientPool(make_config(), conv_id="one-project")
        self.assertEqual(
            {pool.for_model("grok-4.3").conv_id, pool.for_model("deepseek-v4").conv_id},
            {"one-project"},
        )


class ChronoFallbackTests(unittest.IsolatedAsyncioTestCase):
    """Chrono may leave its wave-spec tier; every other agent still may not.

    OpenAI Sol answers when the call succeeds. A failed *call* — missing key,
    HTTP error after retry — is recorded and handed to grok-4.6 high. A 200
    with a bad story is an answer and is not replaced.
    """

    _retry = RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0)

    async def _chrono(self, script: Sequence[Any], **overrides: Any):
        transport = _ScriptedTransport(script)
        pool = ClientPool(
            make_config(**overrides),
            retry=self._retry,
            conv_id="chrono-test",
        )
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            result = await chat_json_chrono(
                pool, "system", "user", retry=self._retry
            )
        return result, transport

    async def test_openai_success_does_not_call_grok(self) -> None:
        result, transport = await self._chrono(
            [_Response(200, _ok_payload('{"nodes": []}'))],
            openai_api="sk-test",
        )
        self.assertEqual(result.provider, "openai")
        self.assertEqual(len(transport.requests), 1)
        request = transport.requests[0]
        self.assertIn("api.openai.com", request["url"])
        self.assertEqual(request["body"]["model"], "gpt-5.6-sol")
        self.assertEqual(request["body"]["reasoning_effort"], CHRONO_OPENAI_EFFORT)
        self.assertNotIn("temperature", request["body"])
        self.assertIn("max_completion_tokens", request["body"])
        self.assertNotIn("fallback_from", result.usage_raw or {})

    async def test_openai_http_error_falls_back_to_grok_4_6_high(self) -> None:
        result, transport = await self._chrono(
            [
                _Response(400, text="model not available"),
                _Response(200, _ok_payload('{"nodes": []}')),
            ],
            openai_api="sk-test",
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 2)
        self.assertIn("api.openai.com", transport.requests[0]["url"])
        grok = transport.requests[1]
        self.assertIn("api.x.ai", grok["url"])
        self.assertEqual(grok["body"]["model"], CHRONO_FALLBACK_MODEL)
        self.assertEqual(grok["body"]["reasoning_effort"], CHRONO_FALLBACK_EFFORT)
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertEqual(raw["fallback_model"], CHRONO_FALLBACK_MODEL)
        self.assertEqual(raw["fallback_effort"], CHRONO_FALLBACK_EFFORT)
        self.assertIn("HTTP 400", raw["fallback_reason"])

    async def test_openai_outer_deadline_falls_back_to_grok(self) -> None:
        pool = ClientPool(
            make_config(openai_api="sk-test"),
            retry=self._retry,
            conv_id="chrono-test",
        )
        fallback = LlmResult(
            content='{"nodes": []}',
            model=CHRONO_FALLBACK_MODEL,
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )
        with mock.patch.object(
            client_module,
            "chat_json_with_retry",
            new=mock.AsyncMock(side_effect=[TimeoutError(), fallback]),
        ) as call:
            result = await chat_json_chrono(
                pool, "system", "user", retry=self._retry
            )

        self.assertEqual(call.await_count, 2)
        self.assertEqual(result.provider, "xai")
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertEqual(raw["fallback_model"], CHRONO_FALLBACK_MODEL)

    async def test_openai_402_falls_back_without_retrying_payment(self) -> None:
        result, transport = await self._chrono(
            [
                _Response(402, text="Payment Required"),
                _Response(200, _ok_payload('{"nodes": []}')),
            ],
            openai_api="sk-test",
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 2)
        self.assertIn("api.openai.com", transport.requests[0]["url"])
        self.assertEqual(transport.requests[1]["body"]["model"], CHRONO_FALLBACK_MODEL)
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertIn("402", raw["fallback_reason"])

    async def test_openai_quota_429_falls_back_without_retrying_payment(self) -> None:
        result, transport = await self._chrono(
            [
                _Response(
                    429,
                    text='{"error":{"code":"insufficient_quota","message":"You exceeded your current quota"}}',
                ),
                _Response(200, _ok_payload('{"nodes": []}')),
            ],
            openai_api="sk-test",
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 2)
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertIn("insufficient_quota", raw["fallback_reason"])

    async def test_missing_openai_key_uses_the_recorded_fallback(self) -> None:
        result, transport = await self._chrono(
            [_Response(200, _ok_payload('{"nodes": []}'))],
            xai_service_tier="priority",
        )
        self.assertEqual(result.provider, "xai")
        self.assertEqual(len(transport.requests), 1)
        self.assertIn("api.x.ai", transport.requests[0]["url"])
        self.assertEqual(transport.requests[0]["body"]["model"], CHRONO_FALLBACK_MODEL)
        self.assertEqual(transport.requests[0]["body"]["service_tier"], "priority")
        self.assertEqual(
            transport.requests[0]["body"]["reasoning_effort"],
            CHRONO_FALLBACK_EFFORT,
        )
        raw = result.usage_raw or {}
        self.assertEqual(raw["fallback_from"], "openai")
        self.assertIn("OPENAI_API is not set", raw["fallback_reason"])

    async def test_chrono_uses_one_continuous_bounded_provider_attempt(self) -> None:
        pool = ClientPool(
            make_config(openai_api=""),
            retry=RetryPolicy(attempts=3),
            conv_id="chrono-test",
        )
        answer = LlmResult(
            content='{"nodes": []}',
            model=CHRONO_FALLBACK_MODEL,
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )
        with mock.patch.object(
            client_module,
            "chat_json_with_retry",
            new=mock.AsyncMock(return_value=answer),
        ) as call:
            await chat_json_chrono(pool, "system", "user")

        client = call.await_args.args[0]
        self.assertEqual(client.timeout, CHRONO_SINGLE_LANE_TIMEOUT_SECONDS)
        self.assertEqual(client.service_tier, "standard")
        self.assertEqual(call.await_args.kwargs["retry"].attempts, 1)

    async def test_chrono_carries_configured_xai_service_tier(self) -> None:
        pool = ClientPool(
            make_config(openai_api="", xai_service_tier="priority"),
            retry=self._retry,
            conv_id="chrono-test",
        )
        answer = LlmResult(
            content='{"nodes": []}',
            model=CHRONO_FALLBACK_MODEL,
            finish_reason="stop",
            input_tokens=1,
            output_tokens=1,
            provider="xai",
            usage_raw={},
        )
        with mock.patch.object(
            client_module,
            "chat_json_with_retry",
            new=mock.AsyncMock(return_value=answer),
        ) as call:
            await chat_json_chrono(pool, "system", "user", retry=self._retry)

        self.assertEqual(call.await_args.args[0].service_tier, "priority")

    async def test_both_providers_failing_raises_the_grok_error(self) -> None:
        transport = _ScriptedTransport(
            [_Response(401, text="no openai"), _Response(503, text="grok down")]
        )
        pool = ClientPool(
            make_config(openai_api="sk-test"),
            retry=self._retry,
            conv_id="chrono-test",
        )
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await chat_json_chrono(pool, "system", "user", retry=self._retry)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.provider, "xai")
        self.assertEqual(len(transport.requests), 2)

    async def test_missing_both_keys_names_the_fallback_gap(self) -> None:
        pool = ClientPool(
            make_config(openai_api="", xai_api_key=""),
            retry=self._retry,
            conv_id="chrono-test",
        )
        with self.assertRaises(LlmError) as ctx:
            await chat_json_chrono(pool, "system", "user", retry=self._retry)
        message = str(ctx.exception)
        self.assertIn("OPENAI_API is not set", message)
        self.assertIn("XAI_API_KEY", message)
        self.assertIn(CHRONO_FALLBACK_MODEL, message)

    async def test_a_well_formed_openai_answer_is_never_replaced(self) -> None:
        result, transport = await self._chrono(
            [_Response(200, _ok_payload("I would rather not answer that."))],
            openai_api="sk-test",
        )
        self.assertEqual(result.content, "I would rather not answer that.")
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(result.provider, "openai")
        self.assertNotIn("fallback_from", result.usage_raw or {})
