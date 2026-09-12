"""Paid output classification preserves cloud bytes and settled request identity."""

import json
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from core.production_outcomes import worker_outcome
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import PaidImageDirector
from pipeline.directing.prompts import DirectorInputError
from tests.test_ms_cloud_artifacts import StorageDouble

SECRET = "PRIVATE_OBSERVER_CONTRACT_DETAIL_123"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ready_status,model,expected",
    [
        ("observation_ready", "original-model", "observation_validation_failed"),
        ("direction_ready", "original-model", "paid_response_validation_failed"),
        ("authoring_ready", "original-model", "paid_response_validation_failed"),
        ("observation_ready", "other-model", "provider_model_mismatch"),
    ],
)
async def test_fixed_validation_reason_keeps_exact_paid_response_and_settlement(
    ready_status, model, expected
):
    db = StorageDouble()
    from tests.provider_recovery_double import install_recovery_rpc
    install_recovery_rpc(db)
    run_id = str(uuid4())
    attempt = {
        "id": str(uuid4()),
        "target_id": "frame_one:director",
        "category": "agent",
        "status": "submitted",
        "provider_request_id": "original-response",
        "request_digest": "a" * 64,
        "tariff_snapshot": {
            "provider": "xai",
            "operation": "responses",
            "model": "original-model",
        },
    }
    output = {"exact_original_output": SECRET}
    response = {
        "id": "original-response",
        "status": "completed",
        "model": model,
        "usage": {"cost_in_usd_ticks": 30000},
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(output)}],
            }
        ],
    }
    settlements = []
    events = []

    class Budget:
        async def snapshot(self, **kwargs):
            return {}

        async def recover_attempt(self, **kwargs):
            return {"attempt": deepcopy(attempt), "action": "recover_same_request"}

        async def record_response(self, **kwargs):
            events.append("response-saved")
            attempt["response_manifest"] = kwargs["response_manifest"]
            return deepcopy(attempt)

        async def settle_attempt(self, **kwargs):
            events.append("settled")
            assert attempt["response_manifest"]
            if settlements:
                assert kwargs == settlements[0]
            else:
                settlements.append(deepcopy(kwargs))
            attempt.update(status="complete", artifact_id=kwargs["artifact_id"])
            return deepcopy(attempt)

    async def rejected(*args):
        events.append("validated")
        raise DirectorInputError(SECRET)

    def fresh():
        transport = AsyncMock()
        transport.retrieve.return_value = response
        service = PaidImageDirector(
            db,
            transport=transport,
            namespace="test-outcome-codes",
            limits=DirectorMediaLimits(1, 1_000_000, 4_000_000, 1_000_000),
        )
        service.ready_status = ready_status
        service.budget = Budget()
        service._restore = AsyncMock(return_value=(object(), None))
        service.validate_output = rejected
        return service, transport

    service, transport = fresh()
    args = {
        "project_id": "test-project",
        "user_id": db.user,
        "run_id": run_id,
        "attempt_id": attempt["id"],
        "job_id": str(uuid4()),
        "fence_token": str(uuid4()),
        "fence_version": 1,
    }
    result = await service.execute(**args)
    assert result["status"] == "needs_input" and result["reason"] == expected
    assert settlements[0]["actual_micro_usd"] == 3
    assert settlements[0]["outcome"] == "delivered"
    assert events[:2] == ["response-saved", "settled"]
    transport.submit.assert_not_called()
    artifact, raw = await service.cloud.read(
        project_id="test-project",
        user_id=db.user,
        artifact_id=attempt["response_manifest"]["artifact_id"],
    )
    assert artifact.reference() == attempt["response_manifest"]
    assert json.loads(raw) == response
    artifact, raw = await service.cloud.read(
        project_id="test-project",
        user_id=db.user,
        artifact_id=result["output_reference"]["artifact_id"],
    )
    assert artifact.reference() == result["output_reference"]
    assert json.loads(raw) == output

    # A new service instance reads the saved provider response. The mock ledger
    # asserts exact settlement replay; this is not a hosted wallet proof.
    del service, transport, raw
    restored, replay_transport = fresh()
    replay = await restored.execute(**args)
    assert replay == result and len(settlements) == 1
    replay_transport.submit.assert_not_called()
    replay_transport.retrieve.assert_not_called()
    value = {
        "run_id": run_id,
        "stage": "frames",
        "target_id": "frame_one",
        "status": "needs_input",
        "diagnostic_reference": {"artifact_id": str(uuid4())},
    }
    outcome = worker_outcome(
        {"run_id": run_id, "operation": "frames"},
        value,
        diagnostic={
            "format": "ms.director_pending/v1",
            "target_id": "frame_one",
            "reason": "needs_input",
            "provider_reason": replay["reason"],
        },
        verified=True,
    )
    assert outcome["error_code"] == expected and outcome["location"] == "paid_request"
    assert SECRET not in json.dumps(outcome)
