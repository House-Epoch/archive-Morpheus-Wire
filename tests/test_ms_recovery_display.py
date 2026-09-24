"""Cloud-index/API doubles; no hosted wallet, native UI or recovery claim."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.production.artifacts import CloudArtifacts
from tests.test_ms_cloud_artifacts import StorageDouble
from web.production_recovery import (
    OPERATOR_MESSAGE,
    SAVED_MESSAGE,
    saved_media_recovery,
)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [None, 'pending', 'second_director', 'revision',
    'output', 'release', 'job'])
async def test_settled_old_clip_emit_can_resume_one_versioned_contract_repair(change):
    run_id, attempt_id, clip_id = str(uuid4()), str(uuid4()), 'clip-1'
    revision = {'board_revision': 'board-2', 'story_revision': 'story-1'}
    attempt = {'id': attempt_id, 'run_id': run_id, 'category': 'agent',
        'target_id': clip_id + ':director', 'status': 'complete', 'outcome': 'delivered',
        'provider_request_id': 'paid-1', 'artifact_id': 'output-1',
        'revision_stamp': revision, 'input_manifest': {'artifact_id': 'request-1'}}
    rows = [attempt]
    if change == 'pending':
        rows.append({**attempt, 'id': str(uuid4()), 'target_id': 'other:director', 'status': 'submitted'})
    if change == 'second_director':
        rows.append({**attempt, 'id': str(uuid4())})
    saved = {'format': 'morpheus.video_director_input/v2',
        'prompt_release': 'ms.director-semantics/2.0.2',
        'task_json': __import__('json').dumps({'CALL': {
            'prompt_release': 'ms.director-semantics/2.0.2',
            'director_contract_version': 'storyatom.director_semantics/v2',
            'selected_moment_video_contract': 'morpheus.selected_moment_video/v1'},
            'TARGET_CLIP': {'intent': {'clip_id': clip_id}}})}
    if change == 'release':
        saved['prompt_release'] = 'ms.director-semantics/2.0.3'
    runs = SimpleNamespace(
        client=SimpleNamespace(select_rows=AsyncMock(return_value=rows)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})),
        _json=AsyncMock(side_effect=[{'format': 'morpheus.paid_video_director/v2',
            'input_reference': {'artifact_id': 'input-1'}}, saved]),
    )
    detail = {'format': 'ms.director_pending/v1', 'reason': 'needs_input',
        'provider_reason': 'paid_response_validation_failed', 'target_id': clip_id,
        'attempt_id': attempt_id, 'output_reference': {'artifact_id': 'output-1'},
        'revision_stamp': revision}
    if change == 'output':
        detail['output_reference']['artifact_id'] = 'other-output'
    if change == 'revision':
        attempt['revision_stamp'] = {'board_revision': 'old-board', 'story_revision': 'story-1'}
    job = {'job_key': 'video_generation', 'status': 'error'}
    if change == 'job':
        job['status'] = 'running'
    outcome = await saved_media_recovery(runs, project_id='project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp': {
            'board_revision': 'board-1', 'story_revision': 'story-1'}}},
        job=job, result={'run_id': run_id, 'stage': 'clips', 'target_id': clip_id}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': 'clips',
        'attempt_ids': [attempt_id]} if change is None else {'action': 'operator_attention'})


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [None, 'message', 'paid', 'pending', 'revision'])
async def test_unpaid_catalog_mapping_failure_can_resume_only_from_exact_saved_state(change):
    run_id = str(uuid4())
    revision = {'board_revision': 'board-1'}
    detail = {
        'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id,
        'stage': 'frames', 'error_type': 'DirectorInputError',
        'error_code': 'authored_input_invalid',
        'message': 'Director media requires exact unique source and role mappings',
        'revision_stamp': revision,
        'paid_recovery': {'format': 'ms.paid_recovery/v1', 'run_id': run_id,
            'results': [], 'next_cursor': None},
        'failure_details': {'call_sites': [
            {'path': 'pipeline/directing/runtime.py', 'function': '_prepare_frame_turn'},
            {'path': 'pipeline/directing/media.py', 'function': 'prepare_image_director'}]},
    }
    pending = []
    if change == 'message':
        detail['message'] = 'Other frame contract failure'
    elif change == 'paid':
        detail['paid_recovery']['results'] = [{'attempt_id': str(uuid4())}]
    elif change == 'pending':
        pending = [{'id': str(uuid4())}]
    elif change == 'revision':
        detail['revision_stamp'] = {'board_revision': 'older-board'}
    runs = SimpleNamespace(
        client=SimpleNamespace(select_rows=AsyncMock(return_value=pending)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})),
    )
    outcome = await saved_media_recovery(runs, project_id='test-project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp': revision}},
        job={'job_key': 'frame_generation', 'status': 'error'},
        result={'run_id': run_id, 'stage': 'frames'}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': 'frames',
        'attempt_ids': []} if change is None else {'action': 'operator_attention'})


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['frames', 'clips'])
@pytest.mark.parametrize('change', [None, 'board', 'story', 'stack', 'paid', 'pending', 'revision', 'job'])
async def test_unpaid_cloud_reservation_fault_resumes_only_from_exact_saved_state(stage, change):
    run_id = str(uuid4())
    revision = {'board_revision': 'board-1', 'story_revision': 'story-1'}
    run_revision = dict(revision)
    detail = {
        'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id,
        'stage': stage, 'error_type': 'SupabaseRequestError',
        'error_code': 'cloud_state_operation_failed', 'revision_stamp': revision,
        'paid_recovery': {'format': 'ms.paid_recovery/v1', 'run_id': run_id,
            'results': [], 'next_cursor': None},
        'failure_details': {'call_sites': [
            {'path': 'pipeline/directing/paid.py', 'function': 'reserve'},
            {'path': 'pipeline/production/budget.py', 'function': 'reserve_attempt'}]},
    }
    job = {'job_key': {'frames': 'frame_generation', 'clips': 'video_generation'}[stage], 'status': 'error'}
    pending = []
    if change == 'board':
        run_revision['board_revision'] = 'board-before-frames'
    elif change == 'story':
        run_revision['story_revision'] = 'other-story'
    elif change == 'stack':
        detail['failure_details']['call_sites'] = []
    elif change == 'paid':
        detail['paid_recovery']['results'] = [{'attempt_id': str(uuid4())}]
    elif change == 'pending':
        pending = [{'id': str(uuid4())}]
    elif change == 'revision':
        detail['revision_stamp'] = {'board_revision': 'old'}
    elif change == 'job':
        job['status'] = 'running'
    runs = SimpleNamespace(
        client=SimpleNamespace(select_rows=AsyncMock(return_value=pending)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})),
    )
    outcome = await saved_media_recovery(runs, project_id='test-project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp': run_revision}},
        job=job, result={'run_id': run_id, 'stage': stage}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': stage,
        'attempt_ids': []} if change in {None, 'board'} else {'action': 'operator_attention'})


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [None, 'stack', 'pending', 'video', 'decision', 'revision', 'job'])
async def test_clip_intent_binding_fault_resumes_only_before_video_purchase(change):
    run_id = str(uuid4())
    revision = {'board_revision': 'board-2', 'story_revision': 'story-1'}
    attempt = {'id': str(uuid4()), 'run_id': run_id, 'category': 'agent',
        'target_id': 'clip_one:director', 'status': 'complete', 'outcome': 'delivered',
        'revision_stamp': revision}
    attempts = [attempt]
    decisions = []
    detail = {'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id,
        'stage': 'clips', 'error_type': 'NameError', 'error_code': 'runtime_failed',
        'revision_stamp': revision,
        'paid_recovery': {'format': 'ms.paid_recovery/v1', 'run_id': run_id,
            'results': [], 'next_cursor': None},
        'failure_details': {'call_sites': [{'path': 'pipeline/directing/runtime.py',
            'function': 'execute_lane', 'line': 1107}]}}
    job = {'job_key': 'video_generation', 'status': 'error'}
    if change == 'stack':
        detail['failure_details']['call_sites'] = []
    elif change == 'pending':
        attempts.append({**attempt, 'id': str(uuid4()), 'status': 'submitted'})
    elif change == 'video':
        attempts.append({**attempt, 'id': str(uuid4()), 'category': 'video'})
    elif change == 'decision':
        decisions.append({'decision_id': str(uuid4())})
    elif change == 'revision':
        detail['revision_stamp'] = {'board_revision': 'older'}
    elif change == 'job':
        job['status'] = 'running'

    async def select_rows(table, **_kwargs):
        return decisions if table == 'morpheuswire_production_video_decisions' else attempts

    runs = SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(side_effect=select_rows)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})))
    outcome = await saved_media_recovery(runs, project_id='project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp': revision}},
        job=job, result={'run_id': run_id, 'stage': 'clips'}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': 'clips',
        'attempt_ids': []} if change is None else {'action': 'operator_attention'})


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [None, 'stack', 'pending', 'purchase', 'stale', 'incomplete'])
async def test_finished_cloud_clip_resumes_only_assembly_without_media_replay(monkeypatch, change):
    from pipeline.production.output import ProductionOutput

    run_id = str(uuid4())
    revision = {'board_revision': 'board-generated', 'story_revision': 'story-1'}
    attempt = {'id': str(uuid4()), 'run_id': run_id, 'category': 'video',
        'status': 'complete', 'outcome': 'delivered'}
    attempts = [attempt]
    detail = {'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id,
        'stage': 'clips', 'error_type': 'KeyError', 'error_code': 'runtime_failed',
        'revision_stamp': revision,
        'failure_details': {'call_sites': [
            {'path': 'pipeline/production/autonomous_output.py', 'function': 'assemble'},
            {'path': 'pipeline/production/output.py', 'function': 'current'}]}}
    projection = {'run_id': run_id, 'stale': False, 'frames_complete': True,
        'clips_complete': True, 'clips': [{'id': 'clip-one', 'generated': True}]}
    if change == 'stack':
        detail['failure_details']['call_sites'] = []
    elif change == 'pending':
        attempts.append({**attempt, 'id': str(uuid4()), 'status': 'submitted'})
    elif change == 'purchase':
        attempts[0]['outcome'] = 'provider_failed'
    elif change == 'stale':
        projection['stale'] = True
    elif change == 'incomplete':
        projection['clips_complete'] = False
    monkeypatch.setattr(ProductionOutput, 'current', AsyncMock(return_value=projection))
    runs = SimpleNamespace(client=SimpleNamespace(enabled=True,
        select_rows=AsyncMock(return_value=attempts)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})))
    outcome = await saved_media_recovery(runs, project_id='project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp': revision,
            'authoring_revision': 'story-1'}},
        job={'job_key': 'video_generation', 'status': 'error'},
        result={'run_id': run_id, 'stage': 'clips'}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': 'clips',
        'attempt_ids': []} if change is None else {'action': 'operator_attention'})


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [None, 'stack', 'pending', 'video', 'release', 'revision'])
async def test_old_semantics_video_preflight_recovers_only_exact_settled_lane(change):
    run_id = str(uuid4())
    revision = {'board_revision': 'board-2', 'story_revision': 'story-1'}
    attempt = {'id': str(uuid4()), 'run_id': run_id, 'category': 'agent',
        'target_id': 'clip_one:director', 'status': 'complete', 'outcome': 'delivered',
        'revision_stamp': revision, 'input_manifest': {'artifact_id': 'request-1'}}
    attempts = [attempt]
    supplied = {'format': 'morpheus.video_director_input/v2',
        'prompt_release': 'ms.director-semantics/2.0.2',
        'task_json': __import__('json').dumps({'CALL': {'prompt_release':
            'ms.director-semantics/2.0.2'}, 'TARGET_CLIP': {'intent': {'clip_id': 'clip_one'}}})}
    detail = {'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id,
        'stage': 'clips', 'error_type': 'KeyError', 'error_code': 'runtime_failed',
        'revision_stamp': revision,
        'paid_recovery': {'format': 'ms.paid_recovery/v1', 'run_id': run_id,
            'results': [], 'next_cursor': None},
        'failure_details': {'call_sites': [
            {'path': 'pipeline/directing/video_compile.py', 'function': 'video_renderer_capacity'},
            {'path': 'pipeline/directing/video_compile.py', 'function': '_fixed'}]}}
    if change == 'stack':
        detail['failure_details']['call_sites'] = []
    elif change == 'pending':
        attempts.append({**attempt, 'id': str(uuid4()), 'status': 'submitted'})
    elif change == 'video':
        attempts.append({**attempt, 'id': str(uuid4()), 'category': 'video'})
    elif change == 'release':
        supplied['prompt_release'] = 'ms.director-semantics/2.0.3'
    elif change == 'revision':
        detail['revision_stamp'] = {'board_revision': 'other'}
    runs = SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(return_value=attempts)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={
            'state': 'authorized', 'revision_stamp': revision})),
        _json=AsyncMock(side_effect=[{'format': 'morpheus.paid_video_director/v2',
            'input_reference': {'artifact_id': 'input-1'}}, supplied]))
    outcome = await saved_media_recovery(runs, project_id='project', user_id='owner',
        run={'run_id': run_id, 'status': 'ready', 'context': {'revision_stamp':
            {'board_revision': 'board-1', 'story_revision': 'story-1'}}},
        job={'job_key': 'video_generation', 'status': 'error'},
        result={'run_id': run_id, 'stage': 'clips'}, detail=detail)
    assert outcome['resolution'] == ({'action': 'resume_saved_work', 'stage': 'clips',
        'attempt_ids': []} if change is None else {'action': 'operator_attention'})


async def fixture(category="image"):
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace="production")
    source = await cloud.put(
        project_id="test-project",
        user_id=db.user,
        content=b'{"immutable":"submitted renderer payload"}',
        media_type="application/json",
        role="manifest",
    )
    run_id, attempt_id, wallet_id, job_id, token = (str(uuid4()) for _ in range(5))
    stage = "frames" if category == "image" else "clips"
    run = {"run_id": run_id, "status": "ready"}
    attempt = {
        "id": attempt_id,
        "run_id": run_id,
        "target_id": "target-1",
        "category": category,
        "status": "submitted",
        "provider_request_id": "saved-provider-1",
        "request_digest": "a" * 64,
        "revision_stamp": {"board_revision": "original-board"},
        "maximum_micro_usd": 34000,
        "input_manifest": source.reference(),
        "tariff_snapshot": {"provider": "replicate", "model": "exact-model"},
        "media_wallet": {"item_charge_id": wallet_id, "lease_token": token},
    }
    wallet = {
        "id": wallet_id,
        "project_id": "test-project",
        "user_id": db.user,
        "status": "settled",
        "item_id": "target-1",
        "input_hash": "a" * 64,
        "stage": stage,
        "lease_token": None,
        "provider_request_id": "saved-provider-1",
        "provider": "replicate",
        "model": "exact-model",
        "metadata": {
            "production_attempt_id": attempt_id,
            "production_run_id": run_id,
            "request_digest": "a" * 64,
        },
    }
    record = {
        "attempt_id": attempt_id,
        "target_id": "target-1",
        "category": category,
        "result": {
            "status": "awaiting_reconciliation",
            "reason": "SupabaseRequestError",
        },
    }
    args = {
        "project_id": "test-project",
        "user_id": db.user,
        "run": run,
        "job": {
            "id": job_id,
            "job_key": "frame_generation"
            if category == "image"
            else "video_generation",
            "status": "error",
        },
        "result": {"run_id": run_id, "stage": stage},
        "detail": {
            "format": "ms.paid_recovery/v1",
            "run_id": run_id,
            "results": [record],
            "next_cursor": None,
        },
    }
    original_select = db.select_rows
    db.attempts, db.wallets, db.calls = [attempt], [wallet], []

    async def select(table, **kwargs):
        db.calls.append((table, kwargs))
        if table == "morpheuswire_production_attempts":
            assert kwargs["filters"] == {
                "run_id": "eq." + run_id,
                "status": "in.(reserved,submitting,submitted,reconcile_required)",
                "limit": "101",
            }
            return db.attempts
        if table == "morpheuswire_media_item_charges":
            assert kwargs["filters"] == {
                "id": "eq." + wallet_id,
                "project_id": "eq.test-project",
                "user_id": "eq." + db.user,
                "limit": "2",
            }
            return db.wallets
        return await original_select(table, **kwargs)

    db.select_rows = select
    db.requests.clear()
    db.download_storage_object = AsyncMock(
        side_effect=AssertionError("GET must not download renderer image payloads")
    )
    db.rpc = AsyncMock(side_effect=AssertionError("GET cannot mutate durable state"))
    return SimpleNamespace(client=db, cloud=cloud), args, attempt, wallet


@pytest.mark.asyncio
@pytest.mark.parametrize("category", ["image", "video"])
@pytest.mark.parametrize("reason", ["historical", "database_transaction_retry"])
async def test_original_saved_request_is_previewed_from_exact_cloud_identity_without_download(
    category, reason
):
    runs, args, attempt, _ = await fixture(category)
    if reason != "historical":
        args["detail"]["results"][0]["result"] = {
            "status": "awaiting_wallet_settlement",
            "reason": reason,
        }
    # A fresh API service has no scratch, provider credentials or cached bytes.
    runs.cloud = CloudArtifacts(runs.client, namespace="production")
    actual = await saved_media_recovery(runs, **args)
    assert actual == {
        "message": SAVED_MESSAGE,
        "resolution": {
            "action": "resume_saved_work",
            "stage": args["result"]["stage"],
            "attempt_ids": [attempt["id"]],
        },
    }
    assert "generated" not in actual["message"] and "charged" not in actual["message"]
    assert (
        len(
            [
                row
                for row in runs.client.calls
                if row[0] == "morpheuswire_project_assets"
            ]
        )
        == 1
    )
    assert not runs.client.requests
    runs.client.rpc.assert_not_awaited()
    runs.client.download_storage_object.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    [
        "foreign_run",
        "foreign_wallet",
        "wrong_wallet_owner",
        "wrong_wallet_digest",
        "wrong_wallet_model",
        "wrong_target",
        "wrong_category",
        "unknown_reason",
        "missing_provider",
        "reserved",
        "missing_wallet",
        "wrong_request_sha",
        "wrong_request_role",
        "wrong_request_uri",
        "oversize_request",
        "unknown_submission",
        "duplicate_report",
        "many_attempts",
        "cursor",
        "running_job",
        "wrong_job_stage",
        "wrong_detail_run",
        "malformed_result",
        "request_missing",
        "wrong_wallet_provider_id",
        "wrong_wallet_metadata",
    ],
)
async def test_unproven_identity_or_unknown_failure_never_offers_paid_approval(
    mutation,
):
    runs, args, attempt, wallet = await fixture()
    report = args["detail"]["results"][0]
    if mutation == "foreign_run":
        attempt["run_id"] = str(uuid4())
    elif mutation == "foreign_wallet":
        wallet["project_id"] = "other"
    elif mutation == "wrong_wallet_owner":
        wallet["user_id"] = str(uuid4())
    elif mutation == "wrong_wallet_digest":
        wallet["input_hash"] = "b" * 64
    elif mutation == "wrong_wallet_model":
        wallet["model"] = "other"
    elif mutation == "wrong_target":
        report["target_id"] = "other"
    elif mutation == "wrong_category":
        report["category"] = "video"
    elif mutation == "unknown_reason":
        report["result"]["reason"] = "secret provider/DB text"
    elif mutation == "missing_provider":
        attempt["provider_request_id"] = None
    elif mutation == "reserved":
        attempt["status"] = "reserved"
    elif mutation == "missing_wallet":
        runs.client.wallets = []
    elif mutation == "wrong_request_sha":
        attempt["input_manifest"]["sha256"] = "b" * 64
    elif mutation == "wrong_request_role":
        runs.client.rows[attempt["input_manifest"]["artifact_id"]]["metadata"][
            "role"
        ] = "observation"
    elif mutation == "wrong_request_uri":
        attempt["input_manifest"]["durable_uri"] += "/other"
    elif mutation == "oversize_request":
        runs.client.rows[attempt["input_manifest"]["artifact_id"]]["byte_size"] = (
            100_000_001
        )
    elif mutation == "unknown_submission":
        runs.client.attempts.append(
            {**attempt, "id": str(uuid4()), "provider_request_id": None}
        )
    elif mutation == "duplicate_report":
        args["detail"]["results"].append(deepcopy(report))
    elif mutation == "many_attempts":
        runs.client.attempts = [attempt] * 101
    elif mutation == "cursor":
        args["detail"]["next_cursor"] = str(uuid4())
    elif mutation == "running_job":
        args["job"]["status"] = "running"
    elif mutation == "wrong_job_stage":
        args["job"]["job_key"] = "video_generation"
    elif mutation == "wrong_detail_run":
        args["detail"]["run_id"] = str(uuid4())
    elif mutation == "malformed_result":
        report["result"] = []
    elif mutation == "request_missing":
        runs.client.rows.clear()
    elif mutation == "wrong_wallet_provider_id":
        wallet["provider_request_id"] = "other-provider-request"
    elif mutation == "wrong_wallet_metadata":
        wallet["metadata"]["request_digest"] = "b" * 64
    assert await saved_media_recovery(runs, **args) == {
        "message": OPERATOR_MESSAGE,
        "resolution": {"action": "operator_attention"},
    }
    assert not runs.client.requests
    runs.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("valid", [True, False])
async def test_earlier_unknown_reasoning_hold_is_ignored_only_with_exact_durable_replacement(
    monkeypatch, valid
):
    runs, args, attempt, _ = await fixture()
    old = {
        **attempt,
        "id": str(uuid4()),
        "category": "agent",
        "target_id": "owner:owner",
    }
    outcome = {
        "status": "operator_replaced_pending_reconciliation",
        "authorization_id": str(uuid4()),
        "replacement_attempt_id": str(uuid4()),
        "retained_maximum_micro_usd": old["maximum_micro_usd"],
    }
    runs.client.attempts.append(old)
    args["detail"]["results"].append(
        {
            "attempt_id": old["id"],
            "target_id": old["target_id"],
            "category": "agent",
            "result": outcome,
        }
    )
    mappings = [
        {
            "original_attempt_id": old["id"],
            "authorization_id": outcome["authorization_id"],
            "replacement_attempt_id": outcome["replacement_attempt_id"],
            "revision_stamp": old["revision_stamp"],
            "original_request_digest": old["request_digest"],
            "original_provider_request_id": old["provider_request_id"],
            "original_maximum_micro_usd": old["maximum_micro_usd"],
        }
    ]
    if not valid:
        mappings[0]["original_provider_request_id"] = "wrong-paid-request"
    read = AsyncMock(return_value=mappings)
    monkeypatch.setattr(
        "pipeline.production.replacements.ReasoningReplacements",
        lambda _: SimpleNamespace(list_for_run=read),
    )
    actual = await saved_media_recovery(runs, **args)
    assert actual["resolution"]["action"] == (
        "resume_saved_work" if valid else "operator_attention"
    )
    read.assert_awaited_once_with(
        project_id=args["project_id"],
        user_id=args["user_id"],
        run_id=args["run"]["run_id"],
    )
    assert not runs.client.requests


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_type,message,preserved",
    [
        (
            "DirectorInputError",
            "Still observation requires 15 images; the approved limit is 14.",
            True,
        ),
        (
            "HandoffContractError",
            "Authored dialogue is outside the exact source extent.",
            True,
        ),
        (
            "VideoProfileError",
            "The complete renderer prompt exceeds the selected profile limit.",
            True,
        ),
        (
            "SupabaseRequestError",
            (
                "This production plan has used its approved response-repair or creative-replan call allowance. "
                "No new request was submitted. Review the existing results and approve a revised plan before requesting another repair."
            ),
            True,
        ),
        (
            "SupabaseRequestError",
            (
                "Morpheus could not complete a cloud-state operation. "
                "A Morpheus operator must resolve the cloud-state error before this plan resumes."
            ),
            True,
        ),
        (
            "SupabaseRequestError",
            "production_run_purpose_limit; private HTTP body and token",
            False,
        ),
        ("ProviderHTTPFailure", "private provider response", False),
    ],
)
async def test_classified_runtime_explanations_survive_without_becoming_paid_actions(
    error_type, message, preserved
):
    runs, args, _, _ = await fixture()
    args["detail"] = {
        "format": "ms.director_runtime_diagnostic/v1",
        "run_id": args["run"]["run_id"],
        "stage": args["result"]["stage"],
        "error_type": error_type,
        "message": message,
    }
    actual = await saved_media_recovery(runs, **args)
    assert actual == {
        "message": message if preserved else OPERATOR_MESSAGE,
        "resolution": {"action": "operator_attention"},
    }
    assert (
        runs.client.calls == []
    )  # classified blocked reads need no extra ledger lookups
    args["detail"]["run_id"] = str(uuid4())
    assert (await saved_media_recovery(runs, **args))["message"] == OPERATOR_MESSAGE
