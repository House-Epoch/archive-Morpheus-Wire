"""A 502 may hide a completed paid prediction; it must not mint a second one."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from pipeline.handlers import base
from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.replicate_recovery import (
    ProviderOutcomeUncertain, choose_existing, input_digest,
)
from pipeline.storyatom.packages.execute import _keep_reservation_on_failure


class _Persistence:
    def __init__(self, stamp: str):
        self.stamp = stamp
        self.intents = []

    async def upsert_rows(self, table, rows, *, on_conflict, return_representation):
        assert table == "morpheuswire_api_call_logs"
        self.intents.append(rows)
        return None

    async def select_rows(self, table, *, filters, columns="*"):
        if table == "morpheuswire_media_item_charges":
            return [{"id": "charge", "project_id": "p", "stage": "references", "item_id": "prop_base:p",
                     "input_hash": "sha256:package", "reserved_at": self.stamp,
                     "created_at": self.stamp}]
        if table == "morpheuswire_api_call_logs":
            return [{"request_id": None, "status_code": None,
                     "metadata": row["metadata"]} for row in self.intents
                    if filters["api_name"] == "eq." + row["api_name"]]
        raise AssertionError(table)


class _HTTP:
    def __init__(self, prediction, *, hidden_until_post=False, post_status=202):
        self.prediction = prediction
        self.hidden_until_post = hidden_until_post
        self.post_status = post_status
        self.posts = 0
        self.gets = 0

    async def get(self, url, *, headers):
        self.gets += 1
        if url.endswith("/predictions"):
            results = [] if self.hidden_until_post and not self.posts else [
                {**self.prediction, "status": "starting", "output": None}
            ] if self.prediction else []
            return httpx.Response(200, json={"results": results, "next": None},
                                  request=httpx.Request("GET", url))
        if self.prediction and url.endswith("/" + self.prediction["id"]):
            return httpx.Response(200, json=self.prediction,
                                  request=httpx.Request("GET", url))
        raise AssertionError(url)

    async def post(self, url, *, json, headers):
        self.posts += 1
        return httpx.Response(self.post_status,
                              json={"detail": "gateway failed"} if self.post_status >= 400 else self.prediction,
                              request=httpx.Request("POST", url))


@asynccontextmanager
async def _audit(**kwargs):
    yield SimpleNamespace(set_response=lambda *args, **more: None)


@pytest.fixture
def setup(monkeypatch):
    stamp = datetime.now(timezone.utc).isoformat()
    monkeypatch.setattr(base, "get_current_context", lambda: SimpleNamespace(billing_item_id="charge"))
    monkeypatch.setattr(base, "get_persistence_client", lambda: _Persistence(stamp))
    monkeypatch.setattr(base, "_REPLICATE_BREAKER", None)

    async def no_modulate():
        return None

    monkeypatch.setattr(base, "_maybe_modulate_replicate_breaker", no_modulate)
    monkeypatch.setattr("observability.api_call_logger.record_api_call_async", _audit)
    monkeypatch.setattr("pipeline.llm._prompt_trace.record_replicate_call", lambda **kwargs: None)
    return stamp


def _prediction(stamp):
    return {"id": "abcd1234", "model": "google/nano-banana-2-lite",
            "input": {"prompt": "a bicycle", "aspect_ratio": "1:1"},
            "created_at": stamp, "status": "succeeded",
            "output": "https://replicate.delivery/image.png", "data_removed": False}


@pytest.mark.asyncio
async def test_gateway_502_reuses_the_prediction_it_created(setup):
    http = _HTTP(_prediction(setup), hidden_until_post=True, post_status=502)
    handler = CastImageHandler("token", http_client=http)
    result = await handler._replicate_predict(
        "google/nano-banana-2-lite", _prediction(setup)["input"])
    assert result["id"] == "abcd1234"
    assert http.posts == 1
    assert http.gets >= 2  # list, then a fresh GET by id


@pytest.mark.asyncio
async def test_create_intent_write_failure_prevents_paid_post(setup, monkeypatch):
    class Unavailable(_Persistence):
        async def upsert_rows(self, table, rows, *, on_conflict, return_representation):
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(base, "get_persistence_client", lambda: Unavailable(setup))
    http = _HTTP(_prediction(setup), hidden_until_post=True)
    handler = CastImageHandler("token", http_client=http)
    with pytest.raises(ProviderOutcomeUncertain, match="intent could not be persisted"):
        await handler._replicate_predict(
            "google/nano-banana-2-lite", _prediction(setup)["input"])
    assert http.posts == 0


@pytest.mark.asyncio
async def test_replacement_worker_reuses_paid_response_before_post(setup, monkeypatch):
    persistence = _Persistence(setup)
    persistence.intents.append({"api_name": "predictions.intent", "metadata": {
        "model": "google/nano-banana-2-lite",
        "billing_item_id": "charge",
        "input_sha256": input_digest(_prediction(setup)["input"]),
    }})
    monkeypatch.setattr(base, "get_persistence_client", lambda: persistence)
    http = _HTTP(_prediction(setup))
    handler = CastImageHandler("token", http_client=http)
    result = await handler._replicate_predict(
        "google/nano-banana-2-lite", _prediction(setup)["input"])
    assert result["status"] == "succeeded"
    assert http.posts == 0


@pytest.mark.asyncio
async def test_saved_single_prediction_recovers_when_list_is_unavailable(setup, monkeypatch):
    class Accepted(_Persistence):
        async def select_rows(self, table, *, filters, columns="*"):
            if table == "morpheuswire_api_call_logs" and filters["api_name"] == "eq.predictions.create":
                return [{"api_name": "predictions.create", "request_id": "abcd1234",
                         "status_code": 202, "metadata": {
                             "model": "google/nano-banana-2-lite", "billing_item_id": "charge",
                             "input_sha256": input_digest(_prediction(setup)["input"]),
                         }}]
            return await super().select_rows(table, filters=filters, columns=columns)

    class DetailOnly(_HTTP):
        async def get(self, url, *, headers):
            if url.endswith("/predictions"):
                raise AssertionError("list must not be needed for one durable ID")
            return await super().get(url, headers=headers)

    monkeypatch.setattr(base, "get_persistence_client", lambda: Accepted(setup))
    http = DetailOnly(_prediction(setup))
    handler = CastImageHandler("token", http_client=http)
    result = await handler._replicate_predict(
        "google/nano-banana-2-lite", _prediction(setup)["input"])
    assert result["id"] == "abcd1234"
    assert http.posts == 0


@pytest.mark.asyncio
async def test_changed_signed_input_cannot_evade_prior_create(setup, monkeypatch):
    persistence = _Persistence(setup)
    persistence.intents.append({"api_name": "predictions.intent", "metadata": {
        "model": "google/nano-banana-2-lite", "billing_item_id": "charge",
        "input_sha256": input_digest({"prompt": "a bicycle", "image": "signed-url-old"}),
    }})
    monkeypatch.setattr(base, "get_persistence_client", lambda: persistence)
    http = _HTTP(None)
    handler = CastImageHandler("token", http_client=http)
    with pytest.raises(ProviderOutcomeUncertain, match="changed exact input"):
        await handler._replicate_predict("google/nano-banana-2-lite", {
            "prompt": "a bicycle", "image": "signed-url-new"})
    assert http.posts == 0


@pytest.mark.asyncio
async def test_released_charge_retains_original_recovery_frontier(setup, monkeypatch):
    class Released(_Persistence):
        async def select_rows(self, table, *, filters, columns="*"):
            if table == "morpheuswire_media_item_charges":
                return [{"id": "charge", "project_id": "p", "stage": "references",
                         "item_id": "prop_base:p", "input_hash": "sha256:package",
                         "reserved_at": None, "created_at": self.stamp}]
            return await super().select_rows(table, filters=filters, columns=columns)

    monkeypatch.setattr(base, "get_persistence_client", lambda: Released(setup))
    http = _HTTP(_prediction(setup), hidden_until_post=True)
    handler = CastImageHandler("token", http_client=http)
    await handler._replicate_predict("google/nano-banana-2-lite", {"prompt": "new"})
    assert http.posts == 1


@pytest.mark.asyncio
async def test_ambiguous_create_without_provider_proof_refuses_repost(setup, monkeypatch):
    http = _HTTP(None, hidden_until_post=True, post_status=502)
    handler = CastImageHandler("token", http_client=http)

    async def no_wait(_):
        return None

    monkeypatch.setattr(base.asyncio, "sleep", no_wait)
    with pytest.raises(ProviderOutcomeUncertain, match="replacement refused"):
        await handler._replicate_predict("google/nano-banana-2-lite", {"prompt": "a bicycle"})
    assert http.posts == 1


def test_multiple_paid_matches_are_not_silently_chosen():
    rows = [_prediction(datetime.now(timezone.utc).isoformat()) for _ in range(2)]
    rows[1] = {**rows[1], "id": "other123"}
    with pytest.raises(ProviderOutcomeUncertain, match="Multiple matching paid"):
        choose_existing(rows)
    assert _keep_reservation_on_failure(ProviderOutcomeUncertain("outcome unknown"))


def test_terminal_cancellation_allows_the_model_chain_to_advance():
    canceled = {**_prediction(datetime.now(timezone.utc).isoformat()),
                "status": "canceled", "output": None}
    assert choose_existing([canceled])["status"] == "canceled"


@pytest.mark.asyncio
async def test_prior_ambiguous_create_blocks_new_post_when_listing_is_empty(setup, monkeypatch):
    class Prior(_Persistence):
        async def select_rows(self, table, *, filters, columns="*"):
            if table == "morpheuswire_api_call_logs" and filters["api_name"] == "eq.predictions.create":
                return [{"status_code": 502, "request_id": None,
                         "metadata": {"model": "google/nano-banana-2-lite",
                                      "billing_item_id": "charge",
                                      "input_sha256": input_digest({"prompt": "a bicycle"})}}]
            return await super().select_rows(table, filters=filters, columns=columns)

    monkeypatch.setattr(base, "get_persistence_client", lambda: Prior(setup))
    http = _HTTP(None)
    handler = CastImageHandler("token", http_client=http)
    with pytest.raises(ProviderOutcomeUncertain, match="Earlier provider create"):
        await handler._replicate_predict("google/nano-banana-2-lite", {"prompt": "a bicycle"})
    assert http.posts == 0


def test_input_digest_is_order_independent():
    assert input_digest({"b": 1, "a": 2}) == input_digest({"a": 2, "b": 1})


def test_multiple_active_predictions_chooses_latest():
    earlier = {"id": "pred_1", "status": "processing", "created_at": "2026-10-04T12:00:00Z"}
    later = {"id": "pred_2", "status": "starting", "created_at": "2026-10-04T12:05:00Z"}
    chosen = choose_existing([earlier, later])
    assert chosen is not None
    assert chosen["id"] == "pred_2"
