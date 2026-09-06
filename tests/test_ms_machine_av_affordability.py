"""Pure request binding tests. Atomic budget behavior is tested on PostgreSQL."""

from copy import deepcopy
from uuid import uuid4, uuid5

import pytest

from pipeline.directing.prompts import DirectorInputError
from pipeline.production import machine_av_affordability as module
from tests.test_ms_observer_affordability import cloud_error, service_runtime


def fixture():
    runtime, ids = service_runtime()
    runtime.context = {"review_policy": "automatic_clear"}
    args = {key: value for key, value in ids.items() if key not in {"stage", "observer_id"}}
    args.update(av_id=str(uuid4()), audio_id=str(uuid4()), evidence_reference={
        "artifact_id": str(uuid4()), "sha256": module.EVIDENCE_SHA,
        "media_type": "application/json", "durable_uri": "supabase://assets/exact"})

    async def rpc(name, payload):
        assert name == "morpheuswire_ensure_machine_av_commitment"
        result = {key[2:]: value for key, value in payload.items() if key != "p_observers"}
        result["id"] = result.pop("group_id")
        result["project_id"] = runtime.identity["project_id"]
        result["slots"] = [{**row, "group_id": result["id"], "state": "held", "id": str(uuid4()),
            "maximum_micro_usd": row["tariff_snapshot"]["maximum_micro_usd"]} for row in payload["p_observers"]]
        return result

    runtime.client.rpc.side_effect = rpc
    return runtime, args


@pytest.mark.asyncio
async def test_exact_same_run_pair_uses_original_frozen_tariff_revision_and_two_finite_maxima():
    runtime, args = fixture()
    result = await module.ensure_machine_av_affordability(runtime, **args)
    payload = runtime.client.rpc.await_args.args[1]
    assert result["id"] == str(uuid5(module.UUID(args["media_id"]), "ms.machine_av_commitment/v1:" + args["director_id"]))
    assert payload["p_job_id"] == runtime.fence["job_id"]
    assert [row["request_profile_id"] for row in payload["p_observers"]] == list(module.PROFILES)
    assert [row["tariff_snapshot"]["maximum_micro_usd"] for row in payload["p_observers"]] == [5_800_000, 200_000]
    assert {row["tariff_snapshot"]["revision"] for row in payload["p_observers"]} == {payload["p_director_tariff"]["revision"]}
    assert "usage_job_id" not in result and "request_digest" not in result


@pytest.mark.asyncio
async def test_independent_completed_and_stop_successor_ids_and_repair_partitions_are_preserved():
    runtime, args = fixture()
    runtime.reasoning_reservation_options = lambda attempt: ({"repair": True, "purpose": "contract_repair"}
        if attempt == args["director_id"] else {"repair": attempt == args["av_id"], "purpose": "normal"})
    result = await module.ensure_machine_av_affordability(runtime, **args)
    assert result["director_repair"] is True and result["director_purpose"] == "contract_repair"
    assert result["slots"][0]["attempt_id"] == args["av_id"] and result["slots"][0]["repair"] is True
    assert result["slots"][1]["attempt_id"] == args["audio_id"] and result["slots"][1]["repair"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda value: value.update(run_id=str(uuid4())),
    lambda value: value["slots"].reverse(),
    lambda value: value["slots"].pop(),
    lambda value: value["slots"][0].update(state=[]),
    lambda value: value["slots"][0].update(maximum_micro_usd=1),
    lambda value: value["slots"][1].update(attempt_id=str(uuid4())),
    lambda value: value["slots"][1].update(id="not-uuid"),
    lambda value: value["slots"][1].update(group_id=str(uuid4())),
])
async def test_changed_private_group_or_pair_fails_closed(change):
    runtime, args = fixture()
    original = runtime.client.rpc.side_effect

    async def rpc(*values):
        result = deepcopy(await original(*values))
        change(result)
        return result

    runtime.client.rpc.side_effect = rpc
    with pytest.raises(DirectorInputError):
        await module.ensure_machine_av_affordability(runtime, **args)


@pytest.mark.asyncio
async def test_legacy_policy_and_wrong_primary_evidence_do_not_allocate():
    runtime, args = fixture()
    runtime.context["review_policy"] = "human_every_frame"
    with pytest.raises(DirectorInputError, match="automatic production policy"):
        await module.ensure_machine_av_affordability(runtime, **args)
    runtime.context["review_policy"] = "automatic_clear"
    args["evidence_reference"]["sha256"] = "0" * 64
    with pytest.raises(DirectorInputError, match="frozen primary"):
        await module.ensure_machine_av_affordability(runtime, **args)
    runtime.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_known_affordability_failure_is_safe_and_unknown_database_detail_stays_private():
    runtime, args = fixture()
    runtime.client.rpc.side_effect = cloud_error("P0001", "production_observer_funding_required")
    with pytest.raises(DirectorInputError, match="remaining approved budget") as caught:
        await module.ensure_machine_av_affordability(runtime, **args)
    assert "private" not in str(caught.value) and "secret" not in str(caught.value)
