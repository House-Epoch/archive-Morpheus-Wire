"""A busy provider must not quietly become a different provider, or a stub.

The incident this file was written for: a live trailer lost 8 of its 17 frames to
DeepSeek HTTP 503 — "Service is too busy. We advise users to temporarily switch
to alternative LLM API service providers." Each failed call became a stub frame
with empty cast and a default camera, and the run still reported `in_scope: True`.

**v1 answered that by crossing to xAI, and v1.5 does not.** A 503 is retried on
the provider that issued it, and a provider is never substituted for another —
`ClientPool.for_model` raises on a missing key rather than rerouting, because a
run that silently answered every DeepSeek wave on grok is a difference no
artifact records. So the v1 assertions here (`_deepseek_disabled_reason`, the
transient-failover counter, the 503 crossing to xAI) are gone with `AgentBase`,
and what is tested instead is the property they were protecting: **a momentary
503 costs a wait, never a frame and never a silent change of model.**

`tests/test_llm_client.py` covers the retry predicate itself. This file works one
level up, at the pool and across a fan-out, where the v1 failure actually
happened — the thing that broke was not one call, it was the eighth of seventeen.

No network: `httpx.AsyncClient` is replaced by a scripted stand-in, and the
retry policy is built with a zero backoff so the test does not live through it.
"""

from __future__ import annotations

import dataclasses
import sys
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.config import Config  # noqa: E402
from storyatom.llm import client as client_module  # noqa: E402
from storyatom.llm.client import ClientPool, LlmError, RetryPolicy  # noqa: E402

XAI_URL = "https://api.x.ai/v1/chat/completions"
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"

# Zero backoff: the delays themselves are asserted in test_llm_client.py, and a
# test that proved them again by sleeping would add half a minute to the suite.
NO_WAIT = RetryPolicy(attempts=3, base_delay=0.0, max_delay=0.0)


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
        scope="trailer",
        max_concurrency=1,
        max_upload_mb=25,
        prompts_dir=ROOT / "agent_prompts",
        workspace_root=ROOT,
    )
    return dataclasses.replace(base, **overrides)


class _Response:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self) -> dict:
        return self._payload


def _frame(content: str = '{"nodes": []}') -> _Response:
    return _Response(
        200,
        {
            "model": "deepseek-v4-flash",
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 40},
        },
    )


def _busy() -> _Response:
    return _Response(503, text="Service is too busy. We advise users to temporarily switch")


class _Transport:
    """Replays a scripted list of outcomes and records the URL of every request.

    The URL is what says which provider took the call, which is the fact this
    file is about — a substitution is invisible in the response body and obvious
    in the host.
    """

    def __init__(self, script: Sequence[Any]) -> None:
        self.script = list(script)
        self.urls: list[str] = []

    def __call__(self, **kwargs: Any) -> "_Transport":
        return self

    async def __aenter__(self) -> "_Transport":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    async def post(self, url: str, headers: dict | None = None, json: dict | None = None):
        self.urls.append(url)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    @property
    def hosts(self) -> list[str]:
        return ["deepseek" if u == DEEPSEEK_URL else "xai" for u in self.urls]


class BusyProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.pool = ClientPool(make_config(), retry=NO_WAIT, conv_id="test-project")

    async def _call(self, transport: _Transport, model: str = "deepseek-v4"):
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            return await self.pool.chat_json(model, "system", "user")

    async def test_a_busy_provider_is_asked_again_not_replaced(self) -> None:
        transport = _Transport([_busy(), _frame()])
        result = await self._call(transport)
        self.assertEqual(result.content, '{"nodes": []}')
        # Both attempts went to DeepSeek. The advice in the 503 body is advice,
        # and taking it would change the model behind the run with nothing in any
        # artifact to say so.
        self.assertEqual(transport.hosts, ["deepseek", "deepseek"])

    async def test_a_frame_is_never_lost_to_a_spike(self) -> None:
        transport = _Transport([_busy(), _busy(), _frame('{"nodes": [{"cid": "frame_0008"}]}')])
        result = await self._call(transport)
        self.assertIn("frame_0008", result.content)
        self.assertEqual(transport.hosts, ["deepseek"] * 3)

    async def test_an_exhausted_retry_raises_rather_than_returning_a_stub(self) -> None:
        # The v1 failure was not the 503, it was what came back afterwards: a
        # frame object with empty cast and a default camera, indistinguishable
        # from one an agent had thought about. Nothing here manufactures a
        # result; the caller is told the call did not happen.
        transport = _Transport([_busy(), _busy(), _busy()])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await self.pool.chat_json("deepseek-v4", "system", "user")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(len(transport.urls), 3)

    async def test_a_spike_on_one_call_does_not_move_the_next_one(self) -> None:
        """The pool has no demotion state, which is how it cannot have a stale one.

        v1 kept `_deepseek_disabled_reason` on the agent, so one bad minute moved
        the rest of a run onto the fallback. The replacement is not a better
        heuristic — it is the absence of the switch.

        One transport scripts both calls: the pool caches the httpx client, so a
        second scripted transport would never be constructed after the first call
        primed `for_model`.
        """
        transport = _Transport([_busy(), _frame(), _frame()])
        await self._call(transport)
        await self._call(transport)
        # busy + ok on call 1, ok on call 2 — all still deepseek, never xAI.
        self.assertEqual(transport.hosts, ["deepseek", "deepseek", "deepseek"])

        # And the pool handed back the same client object both times, because the
        # conversation id is part of what keeps a wave on one cache.
        self.assertIs(
            self.pool.for_model("deepseek-v4"), self.pool.for_model("deepseek-v4")
        )

    async def test_a_billing_failure_does_not_reroute_either(self) -> None:
        transport = _Transport([_Response(402, text="Insufficient Balance")])
        with mock.patch.object(client_module.httpx, "AsyncClient", transport):
            with self.assertRaises(LlmError) as ctx:
                await self.pool.chat_json("deepseek-v4", "system", "user")
        self.assertTrue(ctx.exception.is_insufficient_balance)
        self.assertEqual(transport.hosts, ["deepseek"])

    async def test_a_healthy_provider_is_called_once(self) -> None:
        transport = _Transport([_frame()])
        await self._call(transport)
        self.assertEqual(transport.hosts, ["deepseek"])


class NoSubstitutionTests(unittest.TestCase):
    """The routing half: a tier goes to its provider or the run stops."""

    def test_each_tier_keeps_its_own_provider(self) -> None:
        pool = ClientPool(make_config(), retry=NO_WAIT, conv_id="test-project")
        self.assertEqual(pool.for_model("deepseek-v4").provider, "deepseek")
        self.assertEqual(pool.for_model("grok-4.3").provider, "xai")

    def test_a_missing_key_stops_instead_of_falling_back(self) -> None:
        # The v1 shape of this bug: DEEPSEEK_API unset, every DeepSeek wave
        # answered on grok, and a run that finished and reported success.
        pool = ClientPool(make_config(deepseek_api=""), retry=NO_WAIT, conv_id="test-project")
        with self.assertRaises(LlmError) as ctx:
            pool.for_model("deepseek-v4")
        self.assertIn("DEEPSEEK_API", str(ctx.exception))
        self.assertEqual(pool.for_model("grok-4.3").provider, "xai")


if __name__ == "__main__":
    unittest.main()
