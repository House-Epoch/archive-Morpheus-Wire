"""Real runtime/helper and frozen route; cloud/paid transports are test doubles.

Atomic accounting is exercised separately by observer-affordability.test.mjs.
These tests prove where the actual lane calls that boundary and cold recovery
skips it, not a hosted concurrency or provider billing result.
"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from core.production_outcomes import exception_fields
from persistence.client import SupabaseRequestError
from pipeline.directing import runtime as module
from pipeline.directing.executor_config import director_route
from pipeline.directing.prompts import DirectorInputError
from pipeline.production import observer_affordability as funding
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_still_observer_capacity import lane_runtime, prepared_context


def cloud_error(code, message):
    request = httpx.Request("POST", "https://private.invalid/rpc")
    response = httpx.Response(
        400, request=request, json={"code": code, "message": message}
    )
    error = SupabaseRequestError(
        "private credentials must stay private", database_code=code
    )
    error.__cause__ = httpx.HTTPStatusError(
        "secret request", request=request, response=response
    )
    return error


def service_runtime():
    runtime = SimpleNamespace(
        identity={
            "project_id": "project-test",
            "run_id": str(uuid4()),
            "user_id": str(uuid4()),
        },
        fence={"job_id": str(uuid4()), "fence_token": str(uuid4()), "fence_version": 3},
        config=config_fixture(),
        reasoning_reservation_options=lambda _: {"repair": False, "purpose": "normal"},
    )

    async def rpc(name, values):
        assert name == "morpheuswire_ensure_observer_commitment"
        return {
            **{key[2:]: value for key, value in values.items()},
            "id": str(uuid4()),
            "state": "held",
            "project_id": runtime.identity["project_id"],
            "maximum_micro_usd": values["p_tariff_snapshot"]["maximum_micro_usd"],
        }

    runtime.client = SimpleNamespace(rpc=AsyncMock(side_effect=rpc))
    identities = {
        "stage": "frames",
        "target": "frame-1",
        "revision": {"board_revision": "board-1"},
        "director_id": str(uuid4()),
        "media_id": str(uuid4()),
        "observer_id": str(uuid4()),
    }
    return runtime, identities


@pytest.mark.asyncio
async def test_real_helper_sends_exact_frozen_maximum_and_worker_identity_without_paid_request():
    runtime, identities = service_runtime()
    result = await funding.ensure_observer_affordability(runtime, **identities)
    price = director_route(runtime.config)
    payload = runtime.client.rpc.await_args.args[1]
    assert payload["p_tariff_snapshot"] == price.tariff.reservation_snapshot(
        price.maximum_quantities()
    )
    assert payload["p_observer_attempt_id"] == identities["observer_id"]
    assert payload["p_director_attempt_id"] == identities["director_id"]
    assert payload["p_media_attempt_id"] == identities["media_id"]
    assert payload["p_job_id"] == runtime.fence["job_id"]
    assert result["state"] == "held"
    assert "request_digest" not in result and "usage_job_id" not in result


@pytest.mark.asyncio
async def test_helper_preserves_distinct_director_repair_and_normal_observer_authority():
    runtime, identities = service_runtime()
    runtime.reasoning_reservation_options = lambda attempt: (
        {"repair": True, "purpose": "contract_repair"}
        if attempt == identities["director_id"]
        else {"repair": False, "purpose": "normal"}
    )
    result = await funding.ensure_observer_affordability(runtime, **identities)
    assert (
        result["director_repair"] is True
        and result["director_purpose"] == "contract_repair"
    )
    assert result["repair"] is False and result["purpose"] == "normal"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"state": []},
        {"id": "foreign"},
        {"run_id": str(uuid4())},
        {"maximum_micro_usd": 1},
        {"revision_stamp": {}},
        {"repair": True},
    ],
)
async def test_exact_private_allocation_response_fails_closed(change):
    runtime, identities = service_runtime()
    original = runtime.client.rpc.side_effect

    async def changed(*args):
        return {**await original(*args), **change}

    runtime.client.rpc.side_effect = changed
    with pytest.raises(DirectorInputError):
        await funding.ensure_observer_affordability(runtime, **identities)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", sorted(funding.MESSAGES))
async def test_budget_refusal_is_precise_safe_needs_input_not_database_text(code):
    runtime, identities = service_runtime()
    runtime.client.rpc.side_effect = cloud_error("P0001", code)
    with pytest.raises(DirectorInputError) as caught:
        await funding.ensure_observer_affordability(runtime, **identities)
    assert str(caught.value) == funding.MESSAGES[code]
    assert exception_fields(caught.value) == {
        "error_code": code,
        "database_code": "P0001",
        "outcome_class": "needs_input",
    }
    assert "private" not in str(caught.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code,message",
    [
        ("XX000", "production_observer_funding_required"),
        ("P0001", "production_observer_funding_required?token=private"),
    ],
)
async def test_unknown_database_details_never_become_safe_funding_advice(code, message):
    runtime, identities = service_runtime()
    error = cloud_error(code, message)
    runtime.client.rpc.side_effect = error
    with pytest.raises(SupabaseRequestError) as caught:
        await funding.ensure_observer_affordability(runtime, **identities)
    assert caught.value is error
    assert exception_fields(error)["error_code"] == "cloud_state_operation_failed"


async def lane(monkeypatch, stage, *, director_state=None, media_state=None):
    _, _, _, prepared, limits = await prepared_context(1)
    runtime = lane_runtime(prepared, limits, stage=stage)
    del runtime.__dict__["_ensure_observer_affordability"]
    runtime.config = config_fixture()
    runtime.project_dir = None
    identities = {kind: str(uuid4()) for kind in ("director", "render", "observer")}
    runtime.attempt_id = AsyncMock(
        side_effect=lambda target, purpose, revision: identities[purpose]
    )
    states = {identities["director"]: director_state, identities["render"]: media_state}
    runtime._attempt_exists = AsyncMock(
        side_effect=lambda key: states.get(key) is not None
    )
    runtime._attempt_is_reserved = AsyncMock(
        side_effect=lambda key: states[key] == "reserved"
    )
    runtime.client = SimpleNamespace(
        rpc=AsyncMock(
            side_effect=cloud_error("P0001", "production_observer_funding_required")
        )
    )
    monkeypatch.setattr(module, "preflight_video_renderer", lambda _: None)
    monkeypatch.setattr(
        module, "preflight_video_observer_capacity", lambda _, **__: None
    )
    if director_state == "complete":
        decision = {"operation": "generate", "target_duration_ms": 4000}
        runtime.directors[stage].execute.return_value = {
            "status": "direction_ready",
            "output_reference": {"artifact_id": "decision"},
        }
        original_read = runtime.read

        async def read(ref, role):
            if ref.get("artifact_id") == "decision":
                return (
                    {"result": decision}
                    if stage == "frames"
                    else {"envelope": {"result": decision}}
                )
            return await original_read(ref, role)

        runtime.read = read
        compiled = {
            "request_profile_id": "xai_i2v_480p_native_v2",
            "references": [],
            "timing": {"target_duration_ms": 4000},
        }
        monkeypatch.setattr(
            module, "compile_image_direction", AsyncMock(return_value=compiled)
        )
        monkeypatch.setattr(
            module, "compile_video_direction", AsyncMock(return_value=compiled)
        )
        runtime._stored_request = AsyncMock(return_value=compiled)
        monkeypatch.setattr(
            "pipeline.directing.video_routes.validate_compiled_video_request",
            lambda value: value,
        )
        runtime.renderers[stage].execute.return_value = {
            "status": "awaiting_same_artifact"
        }
    return runtime, prepared, identities


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["frames", "clips"])
@pytest.mark.parametrize("director_state", [None, "reserved"])
async def test_real_lane_funding_guard_precedes_new_or_reserved_director_post(
    monkeypatch, stage, director_state
):
    runtime, prepared, identities = await lane(
        monkeypatch, stage, director_state=director_state
    )
    before = deepcopy(prepared.record())
    with pytest.raises(DirectorInputError, match="remaining approved budget"):
        await runtime.execute_lane(stage)
    runtime.directors[stage].reserve.assert_not_awaited()
    runtime.directors[stage].execute.assert_not_awaited()
    runtime.renderers[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].execute.assert_not_awaited()
    assert (
        runtime.client.rpc.await_args.args[1]["p_observer_attempt_id"]
        == identities["observer"]
    )
    assert prepared.record() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["frames", "clips"])
@pytest.mark.parametrize("media_state", [None, "reserved", "submitted", "complete"])
async def test_cold_paid_direction_recovers_first_but_new_render_still_requires_observer_money(
    monkeypatch, stage, media_state
):
    runtime, prepared, _ = await lane(
        monkeypatch, stage, director_state="complete", media_state=media_state
    )
    before = deepcopy(prepared.record())
    if media_state in {None, "reserved"}:
        with pytest.raises(DirectorInputError, match="remaining approved budget"):
            await runtime.execute_lane(stage)
        runtime.renderers[stage].execute.assert_not_awaited()
        runtime.client.rpc.assert_awaited_once()
    else:
        assert (await runtime.execute_lane(stage))["status"] == "awaiting_provider"
        runtime.renderers[stage].execute.assert_awaited_once()
        runtime.client.rpc.assert_not_awaited()
    runtime.directors[stage].execute.assert_awaited_once()
    runtime.directors[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].reserve.assert_not_awaited()
    assert prepared.record() == before
