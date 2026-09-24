"""Regression tests for Replicate prediction lifecycle hardening.

W2  — _poll_prediction must tolerate transient poll-GET errors and must
      best-effort cancel an abandoned (timed-out / poll-dead) prediction so
      upstream retries don't double-bill against a still-running one.
W8  — safety-filter failures are deterministic for an unchanged
      (model, input) pair: exactly one create per model, no identical re-POST.
W12 — the UPSTREAM_TRANSIENT capacity rescue runs at any resolution; the
      downshift step only applies when a lower tier exists.
W13 — local special-frame sentinels must be anchored at the start of the
      prompt, not substring-matched anywhere.
"""

from __future__ import annotations

import asyncio

import pytest

import pipeline.handlers.base as handler_base
from pipeline.handlers.frame import FrameHandler, _local_frame_mode
from pipeline.handlers.replicate_recovery import ProviderOutcomeUncertain


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code
        self.text = ""

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._payload


class _FakeClient:
    """Minimal httpx.AsyncClient stand-in for poll/cancel traffic."""

    def __init__(self, get_results):
        # get_results: list of dict payloads or Exception instances, consumed
        # in order; the last entry repeats once exhausted.
        self._get_results = list(get_results)
        self.get_calls: list[str] = []
        self.post_calls: list[str] = []

    async def get(self, url, headers=None):
        self.get_calls.append(url)
        result = self._get_results[0]
        if len(self._get_results) > 1:
            self._get_results.pop(0)
        if isinstance(result, Exception):
            raise result
        return _FakeResponse(result)

    async def post(self, url, headers=None, json=None):
        self.post_calls.append(url)
        return _FakeResponse({"status": "canceled"})


def _handler_with_client(fake_client) -> FrameHandler:
    handler = FrameHandler(replicate_token="rep-token")
    handler._client = fake_client  # bypass lazy httpx client
    return handler


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch):
    monkeypatch.setattr(handler_base, "POLL_INITIAL_INTERVAL_S", 0)
    monkeypatch.setattr(handler_base, "POLL_MAX_INTERVAL_S", 0)


# ── W2 ──────────────────────────────────────────────────────────────


def test_poll_prediction_retries_transient_errors_then_succeeds(monkeypatch):
    monkeypatch.setattr(handler_base, "POLL_MAX_ATTEMPTS", 10)
    fake = _FakeClient(
        [
            RuntimeError("transient 502"),
            RuntimeError("transient 502"),
            {"id": "pred_1", "status": "succeeded", "output": "https://x/y.png"},
        ]
    )
    handler = _handler_with_client(fake)

    data = asyncio.run(handler._poll_prediction("pred_1"))

    assert data["status"] == "succeeded"
    assert fake.post_calls == []  # no cancel — the prediction completed


def test_poll_prediction_cancels_after_persistent_poll_errors(monkeypatch):
    monkeypatch.setattr(handler_base, "POLL_MAX_ATTEMPTS", 20)
    fake = _FakeClient([RuntimeError("poll dead")])
    handler = _handler_with_client(fake)

    with pytest.raises(ProviderOutcomeUncertain, match="cannot be confirmed"):
        asyncio.run(handler._poll_prediction("pred_1"))

    # An extra GET after cancel is needed before another paid model can run.
    assert len(fake.get_calls) == handler_base.POLL_TRANSIENT_ERROR_RETRIES + 2
    assert fake.post_calls == [
        f"{handler_base.REPLICATE_API_BASE}/predictions/pred_1/cancel"
    ]


def test_poll_prediction_cancels_on_timeout(monkeypatch):
    monkeypatch.setattr(handler_base, "POLL_MAX_ATTEMPTS", 2)
    fake = _FakeClient([{"id": "pred_1", "status": "processing"}])
    handler = _handler_with_client(fake)

    with pytest.raises(ProviderOutcomeUncertain, match="still active"):
        asyncio.run(handler._poll_prediction("pred_1"))
    assert fake.post_calls == [
        f"{handler_base.REPLICATE_API_BASE}/predictions/pred_1/cancel"
    ]


def test_poll_timeout_recovers_success_racing_with_cancel(monkeypatch):
    monkeypatch.setattr(handler_base, "POLL_MAX_ATTEMPTS", 2)
    fake = _FakeClient([
        {"id": "pred_1", "status": "processing"},
        {"id": "pred_1", "status": "processing"},
        {"id": "pred_1", "status": "succeeded", "output": "https://x/y.png"},
    ])
    handler = _handler_with_client(fake)
    result = asyncio.run(handler._poll_prediction("pred_1"))
    assert result["status"] == "succeeded"
    assert result["output"] == "https://x/y.png"
    assert len(fake.post_calls) == 1


# ── W8 ──────────────────────────────────────────────────────────────


def test_safety_flagged_prediction_is_not_re_posted():
    handler = FrameHandler(replicate_token="rep-token")
    create_calls: list[dict] = []

    async def fake_predict(model, pred_input, *, extra_headers=None):
        create_calls.append(pred_input)
        return {
            "id": "pred_1",
            "status": "failed",
            "error": "NSFW content detected (E005)",
            "logs": "",
        }

    handler._replicate_predict = fake_predict  # type: ignore[method-assign]

    result = asyncio.run(
        handler._replicate_predict_with_safety_retries(
            "google/nano-banana-2",
            {"prompt": "p"},
        )
    )

    assert len(create_calls) == 1  # deterministic re-flag: never re-POST
    assert result["status"] == "failed"
    assert result["error_detail"]["failure_type"] == "SAFETY_FILTER"


def test_successful_prediction_passes_through_safety_wrapper():
    handler = FrameHandler(replicate_token="rep-token")

    async def fake_predict(model, pred_input, *, extra_headers=None):
        return {"id": "pred_1", "status": "succeeded", "output": "https://x/y.png"}

    handler._replicate_predict = fake_predict  # type: ignore[method-assign]

    result = asyncio.run(
        handler._replicate_predict_with_safety_retries(
            "google/nano-banana-2",
            {"prompt": "p"},
        )
    )

    assert result["status"] == "succeeded"


# ── W12 ─────────────────────────────────────────────────────────────


def _rescue_handler(predictions: list[dict]) -> FrameHandler:
    handler = FrameHandler(replicate_token="rep-token")
    inputs: list[dict] = []

    async def fake_safety(model, adapted_input, *, extra_headers=None):
        inputs.append(dict(adapted_input))
        return {"id": "pred_r", "status": "succeeded", "output": "https://x/y.png"}

    handler._replicate_predict_with_safety_retries = fake_safety  # type: ignore[method-assign]
    handler._track_replicate_cost = lambda **kwargs: None  # type: ignore[method-assign]
    handler._rescue_inputs = inputs  # type: ignore[attr-defined]
    return handler


def test_capacity_rescue_runs_at_1k_without_downshift():
    handler = _rescue_handler([])

    rescue = asyncio.run(
        handler._try_capacity_rescue({"prompt": "p", "resolution": "1K"})
    )

    assert rescue is not None
    prediction, model, resolution_used = rescue
    assert prediction["status"] == "succeeded"
    assert model == "google/nano-banana-pro"
    assert resolution_used == "1K"
    sent = handler._rescue_inputs[0]  # type: ignore[attr-defined]
    assert sent["resolution"] == "1K"
    assert sent["allow_fallback_model"] is True


def test_capacity_rescue_downshifts_4k_to_2k():
    handler = _rescue_handler([])

    rescue = asyncio.run(
        handler._try_capacity_rescue({"prompt": "p", "resolution": "4K"})
    )

    assert rescue is not None
    _prediction, _model, resolution_used = rescue
    assert resolution_used == "2K"
    assert handler._rescue_inputs[0]["resolution"] == "2K"  # type: ignore[attr-defined]


# ── W13 ─────────────────────────────────────────────────────────────


def test_local_frame_mode_matches_anchored_sentinels():
    assert _local_frame_mode("Output clean pure black only.") == "pure_black"
    assert (
        _local_frame_mode("  white loading spinner centered on pure black\nNo chrome.")
        == "loading_wheel"
    )
    assert _local_frame_mode("Authored title-card insert: 'GO GO'") == "title_card"


def test_local_frame_mode_ignores_incidental_mentions():
    # Quoting a sentinel mid-prompt must not ship a locally drawn frame.
    assert (
        _local_frame_mode(
            "Sarah stares at a monitor that reads 'output clean pure black only'."
        )
        is None
    )
    assert (
        _local_frame_mode(
            "SHOT NOTES:\n- The laptop shows a white loading spinner centered on pure black."
        )
        is None
    )
    assert (
        _local_frame_mode(
            "The editor reviews an authored title-card insert on the timeline."
        )
        is None
    )
    assert _local_frame_mode("") is None
