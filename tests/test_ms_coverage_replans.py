"""Exact optional-only source-owner revisions; offline, no production mutation."""

import gzip
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.coverage_capacity import validate_optional_reference_revision
from pipeline.directing.intent_authoring import _validate_coverage_replan_output
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest
from pipeline.production.coverage_replans import (
    CoverageReplans,
    optional_references_can_fit,
)
from pipeline.production.runs import ProductionRunError, ProductionRuns, canonical
from pipeline.storyatom.contracts import contract_call
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_coverage_capacity import captured


def owner_fixture():
    raw = gzip.decompress(
        (
            Path(__file__).parent
            / "fixtures/ms_coverage/brass_key_owner_request.json.gz"
        ).read_bytes()
    )
    value = json.loads(raw)
    assert (
        digest(value)
        == "433d322306c9bfc42d2aa723e60ac290692f605d71b8351b5d5c9e1a049e5a63"
    )
    return value


def narrowed(old, revision):
    result = deepcopy(old)
    result.update(coverage_revision=revision, parent_revision=old["coverage_revision"])
    for frame in result["frame_intents"]:
        frame["eligible_variant_ids"] = [
            item
            for item in frame["eligible_variant_ids"]
            if item in frame["required_variant_ids"]
        ]
    return result


class ReplanStorage(StorageDouble):
    """Storage and journal doubles; the separate SQL tests verify the mutation."""

    def __init__(self, project):
        super().__init__()
        self.project, self.run, self.history = project, None, {}
        self.attempts, self.calls = [], []
        self.plan = captured()["budget_plan"]

    async def select_rows(self, table, *, filters, columns=None):
        if table == "user_projects":
            return (
                [{"id": self.project}]
                if filters["id"] == "eq." + self.project
                and filters["owner_user_id"] == "eq." + self.user
                else []
            )
        if table == "morpheuswire_production_runs":
            return [deepcopy(self.run)]
        if table == "morpheuswire_coverage_replans":
            return [
                deepcopy(row)
                for row in self.history.values()
                if all(
                    str(row.get(key)) == value.removeprefix("eq.")
                    for key, value in filters.items()
                    if key != "limit"
                )
            ]
        if table == "morpheuswire_production_budgets":
            return [
                {
                    "plan": self.plan,
                    "revision_stamp": self.run["context"]["revision_stamp"],
                }
            ]
        if table == "morpheuswire_production_attempts":
            return deepcopy(self.attempts)
        if table.startswith("morpheuswire_production_") or table in {
            "morpheuswire_pipeline_jobs",
            "morpheuswire_reasoning_replacements",
        }:
            return []
        return await super().select_rows(table, filters=filters, columns=columns)

    async def rpc(self, name, args):
        assert name == "morpheuswire_authorize_coverage_replan"
        self.calls.append(deepcopy(args))
        proof, context = (
            json.loads(args["p_authorization_canonical"]),
            json.loads(args["p_context_canonical"]),
        )
        if proof["authorization_id"] not in self.history:
            self.history[proof["authorization_id"]] = {
                **{
                    key: proof[key]
                    for key in (
                        "authorization_id",
                        "run_id",
                        "project_id",
                        "owner_user_id",
                        "previous_context_reference",
                        "previous_coverage_reference",
                    )
                },
                "authorization_manifest": proof,
                "authorization_reference": args["p_authorization_reference"],
                "context": context,
                "context_reference": args["p_context_reference"],
            }
            self.run.update(
                context=context,
                context_reference=args["p_context_reference"],
                version=self.run["version"] + 1,
                status="pending_preparation",
            )
        return deepcopy(self.run)


async def replan_service(maximum=14):
    value = captured()
    context = deepcopy(value["context"])
    db = ReplanStorage(context["project_id"])
    runs = ProductionRuns(db)

    async def put(value, role):
        return (
            await runs.cloud.put(
                project_id=db.project,
                user_id=db.user,
                content=canonical(value),
                role=role,
                media_type="application/json",
            )
        ).reference()

    context["refs"].update(
        coverage=await put(value["coverage"], "intent"),
        catalog=await put(value["catalog"], "catalog"),
        executor_config=await put(
            {"limits": {"images": {"max_images": maximum}}}, "manifest"
        ),
    )
    db.run = {
        "run_id": context["run_id"],
        "project_id": db.project,
        "owner_user_id": db.user,
        "context": context,
        "context_reference": await put(context, "manifest"),
        "version": 5,
        "status": "ready",
    }
    return db, runs


@pytest.mark.asyncio
async def test_authorization_cloud_history_cold_replay_does_not_queue_or_rewrite_current_context():
    db, runs = await replan_service()
    before = deepcopy(db.run)
    args = {
        "project_id": db.project,
        "user_id": db.user,
        "run_id": db.run["run_id"],
        "authorization_id": str(uuid4()),
        "expected_version": 5,
        "reason": "Narrow redundant optional references only; preserve all eleven moments.",
    }
    result = await CoverageReplans(runs).authorize(**args)
    assert result["version"] == 6 and result["status"] == "pending_preparation"
    assert (
        result["context"]["authorized_revision_stamp"]
        == before["context"]["revision_stamp"]
    )
    assert result["context"]["refs"] == {
        **{
            key: ref
            for key, ref in before["context"]["refs"].items()
            if key != "coverage"
        },
        "coverage_replan": db.calls[0]["p_authorization_reference"],
    }
    sent = deepcopy(db.calls[0])
    assert json.loads(sent["p_previous_coverage_canonical"]) == captured()["coverage"]
    assert db.attempts == []
    del runs
    writes = len(db.requests)
    db.run["version"] = 7  # Later durable state must never be rewound by retry.
    restored = await CoverageReplans(ProductionRuns(db)).authorize(**args)
    assert restored["version"] == 7 and len(db.requests) == writes
    assert db.calls[-1] == sent
    with pytest.raises(ProductionRunError, match="already used"):
        await CoverageReplans(ProductionRuns(db)).authorize(
            **(args | {"reason": "Different request"})
        )
    db.corrupt = True
    with pytest.raises(RuntimeError, match="checksum"):
        await CoverageReplans(ProductionRuns(db)).authorize(**args)


@pytest.mark.asyncio
@pytest.mark.parametrize("maximum", [5, 32])
async def test_unnecessary_or_required_only_impossible_replan_cannot_publish_authorization(
    maximum,
):
    db, runs = await replan_service(maximum)
    service = CoverageReplans(runs)
    available = await service.availability(
        project_id=db.project, user_id=db.user, row=db.run
    )
    assert available["available"] is False
    writes = len(db.requests)
    with pytest.raises(
        ProductionRunError, match="Required references|fits the current"
    ):
        await service.authorize(
            project_id=db.project,
            user_id=db.user,
            run_id=db.run["run_id"],
            authorization_id=str(uuid4()),
            expected_version=5,
            reason="Narrow only optional references",
        )
    assert not db.calls and len(db.requests) == writes


@pytest.mark.asyncio
async def test_direct_context_attachment_cannot_bypass_optional_only_owner_scope():
    db, runs = await replan_service()
    await CoverageReplans(runs).authorize(
        project_id=db.project,
        user_id=db.user,
        run_id=db.run["run_id"],
        authorization_id=str(uuid4()),
        expected_version=5,
        reason="Narrow optional references only.",
    )
    revised = narrowed(
        captured()["coverage"], db.run["context"]["revision_stamp"]["coverage_revision"]
    )
    revised["frame_intents"][0]["narrative_purpose"] += (
        " An unauthorized semantic change."
    )
    reference = (
        await runs.cloud.put(
            project_id=db.project,
            user_id=db.user,
            role="intent",
            media_type="application/json",
            content=canonical(revised),
        )
    ).reference()
    calls = len(db.calls)
    with pytest.raises(
        DirectorInputError, match="preserve every non-eligibility field"
    ):
        await runs.attach(
            project_id=db.project,
            user_id=db.user,
            run_id=db.run["run_id"],
            expected_version=6,
            refs={"coverage": reference},
        )
    assert len(db.calls) == calls and "coverage" not in db.run["context"]["refs"]


def test_required_only_floor_keeps_future_retake_evidence():
    evidence = {
        "frames": [
            {
                "repair_observation_images": 16,
                "catalog_artifacts": list(range(13)),
                "required_catalog_artifacts": list(range(12)),
                "maximum_images": 14,
            }
        ]
    }
    assert optional_references_can_fit(evidence) is False
    evidence["frames"][0]["required_catalog_artifacts"].pop()
    assert optional_references_can_fit(evidence) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("recover", [False, True])
async def test_claimed_owner_binds_explicit_replan_before_attempt_identity_and_recovers_first(
    monkeypatch, recover
):
    import pipeline.directing.intent_authoring as owner
    from pipeline.directing.media import DirectorMediaLimits

    db, runs = await replan_service()
    source = owner_fixture()["task"]
    original_stamp = deepcopy(db.run["context"]["revision_stamp"])
    await CoverageReplans(runs).authorize(
        project_id=db.project,
        user_id=db.user,
        run_id=db.run["run_id"],
        authorization_id=str(uuid4()),
        expected_version=5,
        reason="Only narrow redundant optional variants; retain all moments.",
    )
    context = deepcopy(db.run["context"])
    context.update(plan=db.plan, usage_job_id=str(uuid4()))
    refs = context["refs"]
    policy = {
        "format": "ms.authoring_authorization/v1",
        "project_id": db.project,
        "owner_user_id": db.user,
        "revision_stamp": original_stamp,
        "approval": "approved",
        "scope": "feature-length",
        "frame_policy": deepcopy(owner.FRAME_POLICY),
        "clip_policy": deepcopy(owner.CLIP_POLICY),
        "approved_omission_chr_ids": [],
        "permitted_treatments_by_chr": {},
        "reason": "Original source-owned production.",
    }

    async def read(ref, role):
        if recover:
            raise AssertionError(
                "Purchased recovery cannot need source or authorization body"
            )
        if ref == refs["authoring_authorization"]:
            return policy
        if ref == refs["graph"]:
            return source["projected_graph"]
        for scene, reference in refs["looks"].items():
            if ref == reference:
                return source["runtime_context"]["look_snapshots"][scene]
        return await runs._json(db.project, db.user, ref, role)

    runtime = SimpleNamespace(
        context=context,
        runs=runs,
        client=db,
        cloud=runs.cloud,
        identity={
            "project_id": db.project,
            "user_id": db.user,
            "run_id": context["run_id"],
        },
        fence={},
        limits=SimpleNamespace(
            images=DirectorMediaLimits(14, 2_000_000, 8_000_000, 40_000_000)
        ),
        config={"limits": {"images": {"max_images": 14}}},
        repair=None,
        directors={"frames": SimpleNamespace(transport=object())},
        read=read,
        _attempt_exists=AsyncMock(return_value=recover),
        id=lambda *args: "assigned",
        _pending=AsyncMock(return_value={"status": "awaiting_provider"}),
    )

    async def identity(target, purpose, revision):
        assert runtime.repair == {
            "id": refs["coverage_replan"]["artifact_id"],
            "purpose": "semantic_replan",
        }
        assert (
            target == "authoring_coverage"
            and purpose == "owner"
            and revision == context["revision_stamp"]
        )
        return "exact-paid-attempt"

    runtime.attempt_id = identity
    paid = SimpleNamespace(
        execute=AsyncMock(return_value={"status": "awaiting_same_response"}),
        reserve=AsyncMock(),
    )
    monkeypatch.setattr(owner, "PaidStoryOwner", lambda *args, **kwargs: paid)
    prepared = AsyncMock(side_effect=DirectorInputError("Reached paid owner boundary"))
    monkeypatch.setattr(owner, "prepare_story_owner", prepared)
    if recover:
        assert await owner.prepare_claimed_production(runtime) == {
            "status": "awaiting_provider"
        }
        paid.execute.assert_awaited_once()
        prepared.assert_not_awaited()
    else:
        with pytest.raises(DirectorInputError, match="Reached paid owner boundary"):
            await owner.prepare_claimed_production(runtime)
        passed = prepared.await_args.kwargs["runtime_context"]
        assert (
            passed["assignment"]["parent_revision"]
            == captured()["coverage"]["coverage_revision"]
        )
        assert (
            passed["coverage_reference_replan"]["previous_coverage"]
            == captured()["coverage"]
        )
        assert passed["catalog"] == captured()["catalog"]
        assert passed["source_reference"] == refs["source"]
        assert passed["owner_preparation_instruction"] == policy["reason"]
        paid.execute.assert_not_awaited()
    paid.reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_source_owner_accepts_only_full_eleven_moment_optional_reference_revision():
    original, source = captured()["coverage"], owner_fixture()
    runtime = deepcopy(source["task"]["runtime_context"])
    runtime.update(
        request_id="owner_replan_fixture", context_manifest_id="context_replan_fixture"
    )
    runtime["revision_stamp"]["coverage_revision"] = "coverage-replan-fixture"
    runtime["assignment"].update(
        coverage_revision="coverage-replan-fixture",
        parent_revision=original["coverage_revision"],
    )
    prepared = (
        await contract_call(
            {
                "operation": "prepare_production_authoring",
                "context": {
                    "projected_graph": source["task"]["projected_graph"],
                    "source_text": source["task"]["source_text"],
                    "runtime_context": runtime,
                },
            }
        )
    )["result"]
    assert (
        prepared["task"]["complete_chronology_ids"]
        == source["task"]["complete_chronology_ids"]
    )
    assert len(prepared["task"]["complete_chronology_ids"]) == 11
    assert (
        prepared["task"]["required_dialogue_ids"]
        == source["task"]["required_dialogue_ids"]
    )
    result = narrowed(original, runtime["revision_stamp"]["coverage_revision"])
    validate_optional_reference_revision(
        original, result, revision=runtime["revision_stamp"]["coverage_revision"]
    )
    envelope = {
        "request_id": runtime["request_id"],
        "status": "ready",
        "result": result,
        "errors": [],
        "missing_ids": [],
        "decision_summary": "Offline test owner narrows optional references only.",
    }
    accepted = (
        await contract_call(
            {
                "operation": "accept_production_authoring",
                "prepared": prepared,
                "raw_response": json.dumps(envelope, ensure_ascii=False),
            }
        )
    )["result"]
    assert accepted["status"] == "accepted", accepted.get("diagnostic")
    assert accepted["result"]["moment_accounts"] == original["moment_accounts"]
    assert (
        accepted["result"]["unmet_required_chr_ids"]
        == original["unmet_required_chr_ids"]
        == []
    )
    for before, after in zip(
        original["frame_intents"], accepted["result"]["frame_intents"], strict=True
    ):
        assert {k: v for k, v in before.items() if k != "eligible_variant_ids"} == {
            k: v for k, v in after.items() if k != "eligible_variant_ids"
        }
    malformed = deepcopy(envelope)
    malformed["result"]["moment_accounts"].pop()
    rejected = (
        await contract_call(
            {
                "operation": "accept_production_authoring",
                "prepared": prepared,
                "raw_response": json.dumps(malformed),
            }
        )
    )["result"]
    assert rejected["status"] == "rejected"


def test_paid_validation_uses_full_previous_coverage_and_exact_assigned_revision():
    old = captured()["coverage"]
    request = {
        "task": {
            "runtime_context": {
                "revision_stamp": {"coverage_revision": "coverage-repair"},
                "coverage_reference_replan": {"previous_coverage": old},
            }
        }
    }
    result = narrowed(old, "coverage-repair")
    _validate_coverage_replan_output(request, result)
    result["frame_intents"][0]["required_variant_ids"] = []
    with pytest.raises(
        DirectorInputError, match="preserve every non-eligibility field"
    ):
        _validate_coverage_replan_output(request, result)


@pytest.mark.asyncio
async def test_original_consent_stamp_requires_exact_durable_replan_identity():
    value = captured()
    context = deepcopy(value["context"])
    original = deepcopy(context["revision_stamp"])
    revised = {**original, "coverage_revision": "coverage-replan-fixture"}
    reference = {"artifact_id": "proof", "sha256": "a" * 64}
    owner_id = "9835f239-5a5d-4797-a1b2-b3f8915e6e44"
    proof = {
        "format": "ms.coverage_replan_authorization/v1",
        "authorization_id": "c266a2ea-b657-4ab4-a57e-000000000001",
        "run_id": context["run_id"],
        "project_id": context["project_id"],
        "owner_user_id": owner_id,
        "purpose": "semantic_replan",
        "allowed_change": "ordered_optional_eligible_variant_narrowing_only",
        "automatic_dispatch": False,
        "revision_stamp": revised,
        "authorized_revision_stamp": original,
    }
    context.update(
        revision_stamp=deepcopy(revised), authorized_revision_stamp=deepcopy(original)
    )
    context["refs"]["coverage_replan"] = reference
    row = {
        "authorization_manifest": proof,
        "authorization_reference": reference,
        "project_id": context["project_id"],
    }
    runs = SimpleNamespace(
        _json=AsyncMock(return_value=proof),
        client=SimpleNamespace(select_rows=AsyncMock(return_value=[row])),
    )
    service = CoverageReplans(runs)
    assert (
        await service.for_context(
            project_id=context["project_id"], user_id=owner_id, context=context
        )
        == proof
    )
    context["revision_stamp"]["look_revision"] = "changed"
    with pytest.raises(ProductionRunError, match="exact durable owner authorization"):
        await service.for_context(
            project_id=context["project_id"], user_id=owner_id, context=context
        )
    context["revision_stamp"] = revised
    runs.client.select_rows.return_value = []
    with pytest.raises(ProductionRunError, match="exact durable owner authorization"):
        await service.for_context(
            project_id=context["project_id"], user_id=owner_id, context=context
        )


@pytest.mark.asyncio
async def test_exact_replan_owner_context_restores_from_cloud_without_old_scratch():
    from pipeline.directing.coverage_capacity import coverage_constraints
    from pipeline.directing.intent_authoring import (
        accept_story_owner,
        prepare_story_owner,
        restore_story_owner,
    )
    from pipeline.directing.media import DirectorMediaLimits
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.production.board import canonical
    from tests.test_ms_cloud_artifacts import StorageDouble

    original = owner_fixture()
    runtime = deepcopy(original["task"]["runtime_context"])
    project_id = runtime["project_id"]

    class ProjectStorage(StorageDouble):
        async def select_rows(self, table, *, filters, columns=None):
            if table == "user_projects":
                return (
                    [{"id": project_id}]
                    if filters
                    == {
                        "id": "eq." + project_id,
                        "owner_user_id": "eq." + self.user,
                        "limit": "1",
                    }
                    else []
                )
            return await super().select_rows(table, filters=filters, columns=columns)

    db = ProjectStorage()
    cloud = CloudArtifacts(db, namespace="offline-coverage-owner")

    async def put(value, role):
        return (
            await cloud.put(
                project_id=project_id,
                user_id=db.user,
                role=role,
                media_type="application/json",
                content=canonical(value),
            )
        ).reference()

    source = {
        "format": "ms.production_source/v1",
        "text": original["task"]["source_text"],
        "grid": runtime["source_grid"],
        "source_sha256": runtime["source_sha256"],
    }
    runtime["source_reference"] = await put(source, "source")
    runtime["graph_reference"] = await put(original["task"]["projected_graph"], "graph")
    previous = captured()["coverage"]
    previous_ref = await put(previous, "intent")
    before_stamp = deepcopy(runtime["revision_stamp"])
    runtime["revision_stamp"]["coverage_revision"] = "coverage-replan-fixture"
    runtime.update(
        request_id="owner_replan_fixture", context_manifest_id="context_replan_fixture"
    )
    runtime["assignment"].update(
        coverage_revision="coverage-replan-fixture",
        parent_revision=previous["coverage_revision"],
    )
    config = {"limits": {"images": {"max_images": 14}}}
    config_ref, catalog_ref = (
        await put(config, "manifest"),
        await put(runtime["catalog"], "catalog"),
    )
    constraints = coverage_constraints(
        config=config,
        executor_reference=config_ref,
        catalog=runtime["catalog"],
        catalog_reference=catalog_ref,
        plan=runtime["budget_plan"],
    )
    runtime["coverage_observer_constraints"] = constraints
    proof = {
        "format": "ms.coverage_replan_authorization/v1",
        "authorization_id": "c266a2ea-b657-4ab4-a57e-000000000001",
        "project_id": project_id,
        "owner_user_id": db.user,
        "purpose": "semantic_replan",
        "allowed_change": "ordered_optional_eligible_variant_narrowing_only",
        "automatic_dispatch": False,
        "previous_coverage_reference": previous_ref,
        "parent_revision": previous["coverage_revision"],
        "authorized_revision_stamp": before_stamp,
        "revision_stamp": deepcopy(runtime["revision_stamp"]),
        "reason": "Keep every required reference and all eleven moments; narrow redundant optional references only.",
    }
    proof_ref = await put(proof, "manifest")
    runtime["coverage_reference_replan"] = {
        "authorization_reference": proof_ref,
        "authorization": proof,
        "previous_coverage": previous,
    }
    limits = DirectorMediaLimits(14, 2_000_000, 8_000_000, 40_000_000)
    prepared = await prepare_story_owner(
        cloud=cloud,
        project_id=project_id,
        user_id=db.user,
        runtime_context=runtime,
        limits=limits,
    )
    record = prepared.record()
    reference = await put(record, "manifest")
    del prepared
    restored = await restore_story_owner(
        cloud=CloudArtifacts(db, namespace="offline-coverage-owner"),
        project_id=project_id,
        user_id=db.user,
        input_reference=reference,
        limits=limits,
    )
    assert restored.record() == record
    task = json.loads(restored.assembled.task_json)["OWNER_REQUEST"]["task"]
    assert task["source_text"] == original["task"]["source_text"]
    assert (
        task["complete_chronology_ids"] == original["task"]["complete_chronology_ids"]
    )
    assert (
        task["runtime_context"]["coverage_reference_replan"]["previous_coverage"]
        == previous
    )
    bad_result = narrowed(previous, runtime["revision_stamp"]["coverage_revision"])
    bad_result["frame_intents"][0]["narrative_purpose"] += (
        " This non-eligibility edit is outside the narrow repair."
    )
    raw_response = json.dumps(
        {
            "request_id": runtime["request_id"],
            "status": "ready",
            "result": bad_result,
            "errors": [],
            "missing_ids": [],
            "decision_summary": "Offline result tests scope rejection.",
        }
    )
    outcome = await accept_story_owner(
        cloud=cloud,
        project_id=project_id,
        user_id=db.user,
        prepared=restored,
        raw_response=raw_response,
    )
    assert outcome["status"] == "rejected" and outcome["result_reference"]
    _, raw_receipt = await cloud.read(
        project_id=project_id,
        user_id=db.user,
        artifact_id=outcome["receipt_reference"]["artifact_id"],
    )
    receipt = json.loads(raw_receipt)
    assert receipt["status"] == "accepted" and receipt["raw_response"] == raw_response
    _, diagnostic = await cloud.read(
        project_id=project_id,
        user_id=db.user,
        artifact_id=outcome["diagnostic_reference"]["artifact_id"],
    )
    assert json.loads(diagnostic)["code"] == "COVERAGE_REPLAN_SCOPE"
    runtime["coverage_reference_replan"]["previous_coverage"] = narrowed(
        previous, "unauthorized"
    )
    with pytest.raises(
        DirectorInputError, match="exact authorized source-owner boundary"
    ):
        await prepare_story_owner(
            cloud=cloud,
            project_id=project_id,
            user_id=db.user,
            runtime_context=runtime,
            limits=limits,
        )
