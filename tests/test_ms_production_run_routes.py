import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes import production_runs as routes


@pytest.mark.asyncio
async def test_unavailable_graph_bootstrap_keeps_complete_blocked_response(monkeypatch, tmp_path):
    from web import sidecar_app

    monkeypatch.setattr(sidecar_app, '_production_run_authoring_revision', AsyncMock(return_value='revision-1'))
    monkeypatch.setattr(sidecar_app, '_assert_project', lambda _: tmp_path)
    monkeypatch.setattr(sidecar_app, 'get_persistence_bundle', lambda _: None)
    monkeypatch.setattr(sidecar_app, 'current_request_user_ctx', lambda: {'id': 'owner-1'})
    monkeypatch.setattr('pipeline.directing.executor_config.executor_bootstrap', AsyncMock(return_value={
        'available': False, 'prerequisites': ['server_executor_configuration']}))
    monkeypatch.setattr('pipeline.storyatom.graph_handle.open_story_atom_graph',
                        lambda _: SimpleNamespace(ready=False))

    result = await sidecar_app._production_run_bootstrap('project-1')

    assert result == {'available': False, 'authoring_revision': 'revision-1', 'scenes': [], 'scopes': [],
                      'desired_frame_count': None,
                      'prerequisites': ['server_executor_configuration', 'authored_story']}


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', '1')
    user, run_id = str(uuid4()), str(uuid4())
    row = {'run_id': run_id, 'version': 2, 'status': 'ready', 'context': {'authoring_revision': 'revision-1',
        'revision_stamp': {'budget_revision': 'budget-1'}, 'refs': {}, 'prerequisites': []}}
    persistence = SimpleNamespace(create_media_execution_authorization=AsyncMock())
    service = SimpleNamespace(client=persistence, cloud=SimpleNamespace(authorize=AsyncMock()),
        current=AsyncMock(return_value=row), get=AsyncMock(return_value=row),
        coverage_capacity=AsyncMock(return_value=None),
        dispatch=AsyncMock(return_value={'mode': 'ms.director', 'run_id': run_id}),
        create=AsyncMock(return_value=row), attach=AsyncMock(return_value=row), close=AsyncMock(return_value={**row, 'status': 'closed'}), review=AsyncMock(return_value={'decision': 'approved'}))
    monkeypatch.setattr(routes, 'ProductionRuns', lambda _: service)
    spawn = AsyncMock(return_value={'status': 'queued'})
    deps = routes.ProductionRunRouteDependencies(assert_project=lambda _: Path('test-project'), current_actor_id=lambda: user,
        web_build_revision=lambda: 'web123456789',
        get_client=lambda: persistence, current_authoring_revision=AsyncMock(return_value='revision-1'),
        spawn_pipeline_phase_job=spawn, bootstrap=AsyncMock(return_value={'prerequisites': [], 'scenes': [{'scene_id': 'scene-1'}],
            'tariff_revision': 'tariff-1', 'capability_revision': 'capability-1'}))
    app = FastAPI(); app.include_router(routes.create_production_run_router(deps))
    return TestClient(app), service, spawn, run_id, deps


def test_stage_approval_requires_current_context(harness):
    client, service, spawn, run_id, _ = harness
    url = f'/api/projects/test-project/production-runs/{run_id}/stages'
    body = {'authoring_revision': 'revision-1', 'expected_version': 1, 'stage': 'frames', 'authorize': True}
    assert client.post(url, json=body).status_code == 409
    spawn.assert_not_awaited(); service.client.create_media_execution_authorization.assert_not_awaited()


def test_stage_approval_creates_exact_non_deferred_grant_before_queued_claim(harness, monkeypatch):
    client, service, spawn, run_id, _ = harness
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: service.client)
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/stages', json={
        'authoring_revision': 'revision-1', 'expected_version': 2, 'stage': 'frames', 'authorize': True})
    assert response.status_code == 200
    grant = service.client.create_media_execution_authorization.await_args.kwargs
    assert grant['authoring_revision'] == 'revision-1' and grant['defer_authoring_binding'] is False
    assert grant['metadata']['production_run_id'] == run_id
    assert spawn.await_args.kwargs['production_run_id'] == run_id
    # Explicit resume authorizes a new wallet key; previously canceled leases
    # remain terminal and cannot be rebound to the replacement attempt.
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/stages', json={
        'authoring_revision': 'revision-1', 'expected_version': 2, 'stage': 'frames', 'authorize': True})
    assert response.status_code == 200
    later = service.client.create_media_execution_authorization.await_args.kwargs
    assert later['authorization_id'] != grant['authorization_id']
    assert later['idempotency_key'] != grant['idempotency_key']
    assert later['metadata'] == grant['metadata']


def test_autonomous_recovery_does_not_report_a_legacy_human_gate(harness, monkeypatch):
    client, service, spawn, run_id, _ = harness
    service.get.return_value['context']['review_policy'] = 'automatic_clear'
    spawn.return_value = {'status': 'queued', 'message': 'Queued: References ready for review.'}
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: service.client)
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/stages', json={
        'authoring_revision': 'revision-1', 'expected_version': 2, 'stage': 'clips', 'authorize': True})
    assert response.status_code == 200
    assert response.json()['message'] == 'Autonomous production queued'


def test_review_only_records_owner_decision_and_never_implicitly_spends(harness):
    client, service, spawn, run_id, _ = harness
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/reviews/{uuid4()}', json={
        'revision_stamp': {'board_revision': 'board-1'}, 'decision': 'approved', 'reason': 'I inspected the exact pixels'})
    assert response.status_code == 200
    assert service.review.await_args.kwargs['decision'] == 'approved'
    assert 'fence_token' not in service.review.await_args.kwargs
    spawn.assert_not_awaited()


def test_look_get_returns_exact_semantic_preflight_and_never_starts_work(harness):
    client, service, spawn, run_id, deps = harness
    stamp = service.get.return_value['context']['revision_stamp']
    review = {'id': str(uuid4()), 'stage': 'look', 'target_id': 'bible-1', 'decision': 'pending',
        'revision_stamp': stamp, 'candidate_reference': {'artifact_id': 'candidate'}}
    checked = {'valid': False, 'bible_sha256': 'a'*64, 'issues': [
        {'code': 'LOOK_LOCKED', 'pointer': '/values/lighting_grammar', 'message': '<script>private text</script>'}]}
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': stamp, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[review])
    service._json = AsyncMock(return_value={'stage': 'look'})
    capacity = {'applicable': True, 'blocked': True, 'bible_sha256': checked['bible_sha256'],
        'issues': [{'code': 'VISUAL_RENDERER_CAPACITY', 'message': 'Exact look alone exceeds 4096.'}]}
    service.look_review = AsyncMock(return_value={'visual_bible': {'bible_id': 'bible-1'},
        'look_preflight': checked, 'renderer_capacity': capacity, 'catalog': None, 'component_names': {}, 'artifacts': {}})
    service.client.select_rows = AsyncMock(return_value=[])
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200 and response.json()['reviews'][0]['look_preflight'] == checked
    assert response.json()['reviews'][0]['renderer_capacity'] == capacity
    service.look_review.assert_awaited_once_with(project_id='test-project', user_id=deps.current_actor_id(), row=review,
        context={**service.get.return_value['context'], 'plan': {}})
    spawn.assert_not_awaited()
    service.review.assert_not_awaited()
    service.look_review.side_effect = routes.ProductionRunError('Exact look bytes changed')
    assert client.get(f'/api/projects/test-project/production-runs/{run_id}').status_code == 409
    spawn.assert_not_awaited()


def test_summary_get_preserves_owned_review_state_without_reading_preview_bytes(harness):
    client, service, spawn, run_id, deps = harness
    stamp = service.get.return_value['context']['revision_stamp']
    review = {'id': str(uuid4()), 'stage': 'look', 'target_id': 'bible-1', 'decision': 'pending',
        'revision_stamp': stamp, 'candidate_reference': {'artifact_id': 'candidate'}}
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': stamp, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[review])
    service._json = AsyncMock(side_effect=AssertionError('Summary must not download candidate bytes'))
    service.look_review = AsyncMock(side_effect=AssertionError('Summary must not enrich previews'))
    service.client.select_rows = AsyncMock(return_value=[])

    response = client.get(f'/api/projects/test-project/production-runs/{run_id}?summary_only=true')

    assert response.status_code == 200
    assert response.json()['reviews'] == [{**review, 'current': True}]
    assert response.json()['run']['run_id'] == run_id
    service.get.assert_awaited_once_with(project_id='test-project', user_id=deps.current_actor_id(), run_id=run_id)
    service._json.assert_not_awaited()
    service.look_review.assert_not_awaited()
    service.coverage_capacity.assert_not_awaited()
    spawn.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()
    service.get.side_effect = routes.ProductionRunError('Run is not owned by this actor')
    assert client.get(f'/api/projects/test-project/production-runs/{run_id}?summary_only=true').status_code == 409


def test_promoted_look_is_historical_without_fabricating_a_human_decision(harness):
    client, service, _, run_id, _ = harness
    stamp = service.get.return_value['context']['revision_stamp']
    service.get.return_value['context']['refs'] = {'visual_bible': {'artifact_id': 'exact-approved-bible'}}
    review = {'id': str(uuid4()), 'stage': 'look', 'target_id': 'bible-1', 'decision': 'pending',
        'reviewer_user_id': None, 'revision_stamp': stamp, 'candidate_reference': {'artifact_id': 'draft'}}
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': stamp, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[review])
    service._json = AsyncMock(side_effect=AssertionError('Promoted drafts do not require preview reads'))
    service.client.select_rows = AsyncMock(return_value=[])
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}?summary_only=true')
    assert response.status_code == 200, response.text
    assert response.json()['reviews'] == [{**review, 'current': False}]
    assert response.json()['reviews'][0]['decision'] == 'pending'
    assert response.json()['reviews'][0]['reviewer_user_id'] is None
    service._json.assert_not_awaited()


@pytest.mark.parametrize('status', [None, 'complete', 'queued', 'running', 'error', 'cancelled'])
def test_get_reports_latest_owned_run_job_without_granting_work(harness, status):
    client, service, spawn, run_id, deps = harness
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[])
    job_id = str(uuid4())
    job = {'id': job_id, 'job_key': 'production_prepare', 'status': status,
           'message': 'Private failure text must not enter the queue summary',
           'payload': {'ms_director': {'run_id': run_id}, 'fence_token': 'private'}}
    service.client.select_rows = AsyncMock(side_effect=lambda table, **kwargs:
        [job] if table == 'morpheuswire_pipeline_jobs' and status else [])
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200
    assert response.json()['latest_job'] == ({'id': job_id, 'job_key': 'production_prepare',
                                             'status': status, 'run_id': run_id} if status else None)
    assert response.json()['next_stage'] == ('frames' if status in {None, 'complete'} else None)
    service.client.select_rows.assert_any_await('morpheuswire_pipeline_jobs', filters={
        'project_id': 'eq.test-project', 'owner_user_id': 'eq.' + deps.current_actor_id(),
        'payload->ms_director->>run_id': 'eq.' + run_id, 'order': 'updated_at.desc', 'limit': '1'},
        columns='id,job_key,status,message,payload,cancel_requested')
    spawn.assert_not_awaited()
    service.dispatch.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()


@pytest.mark.parametrize('frames,clips,expected', [
    ([], [], 'frames'),
    ([None, 'frame-take'], ['clip-take'], 'frames'),
    (['frame-take'], [], 'clips'),
    (['frame-take'], ['clip-take', None], 'clips'),
    (['frame-take'], ['clip-take'], None),
])
def test_next_stage_follows_owned_current_acceptances_not_last_job_name(harness, frames, clips, expected):
    client, service, spawn, run_id, _ = harness
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[])
    rows = {'morpheuswire_pipeline_jobs': [{'id': str(uuid4()), 'job_key': 'production_prepare',
            'status': 'complete', 'payload': {}}],
        'morpheuswire_production_frame_slots': [{'frame_id': f'frame-{i}', 'accepted_take_id': value} for i, value in enumerate(frames)],
        'morpheuswire_production_clip_slots': [{'clip_id': f'clip-{i}', 'accepted_take_id': value} for i, value in enumerate(clips)]}
    service.client.select_rows = AsyncMock(side_effect=lambda table, **kwargs: rows[table])
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200 and response.json()['next_stage'] == expected
    for call in service.client.select_rows.await_args_list[1:]:
        assert call.kwargs['filters']['run_id'] == 'eq.' + run_id
        assert 'accepted_take_id' in call.kwargs['columns']
    assert response.json()['execution']['lanes']['frames']['accepted'] == sum(bool(value) for value in frames)
    spawn.assert_not_awaited()
    service.dispatch.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()


def test_browser_cannot_mint_executor_evidence_or_supply_worker_fence(harness):
    client, service, _, run_id, _ = harness
    path = f'/api/projects/test-project/production-runs/{run_id}/artifacts'
    assert client.post(path, json={'expected_version': 2, 'refs': {'executor_config': {'artifact_id': str(uuid4())}}}).status_code == 409
    assert client.post(path, json={'expected_version': 2, 'refs': {}, 'fence_token': str(uuid4())}).status_code == 422
    service.attach.assert_not_awaited()


def test_disabled_rollout_reads_mode_without_new_schema_calls(harness, monkeypatch):
    client, service, *_ = harness
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', '0')
    assert client.get('/api/projects/test-project/production-mode').json() == {'enabled': False}
    assert client.get('/api/projects/test-project/production-runs/current').json() == {'enabled': False, 'run': None}
    service.current.assert_not_awaited()


@pytest.mark.parametrize('scopes,enabled', [(['comic'], False), (['film'], True), (['trailer'], True)])
def test_production_mode_routes_comics_to_page_packages(harness, monkeypatch, scopes, enabled):
    client, service, *_ = harness
    monkeypatch.setattr('pipeline.project_runtime_config.read_project_scopes', lambda _: scopes)
    assert client.get('/api/projects/test-project/production-mode').json() == {'enabled': enabled}
    service.current.assert_not_awaited()


@pytest.mark.parametrize('timing', [False, True])
def test_new_run_timing_permission_is_explicit_and_current_story_pinned(harness, monkeypatch, timing):
    client, service, spawn, run_id, deps = harness
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: service.client)
    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: '1234567abcde')
    monkeypatch.setattr('core.economy.economy_preflight_gate', AsyncMock(return_value=SimpleNamespace(allowed=True, audit_only=False, balance_credits=100)))
    deps.bootstrap.return_value = {'prerequisites': [], 'scenes': [{'scene_id': 'scene-1', 'scope': 'short-film'}],
        'scopes': ['short-film'], 'tariff_revision': 'tariff-1', 'capability_revision': 'capability-1',
        'desired_frame_count': 30}
    monkeypatch.setattr('pipeline.directing.executor_config.persist_server_config', AsyncMock(return_value={'artifact_id': 'server-config'}))
    service.cloud.put = AsyncMock(return_value=SimpleNamespace(reference=lambda: {'artifact_id': 'owner-consent'}))
    body = {'mode': 'ms.director', 'run_id': run_id, 'authoring_revision': 'revision-1',
        'review_policy': 'automatic_clear', 'authorize_clip_timing': timing,
        'scope': 'short-film'}
    assert client.post('/api/projects/test-project/production-runs', json=body).status_code == 200
    consent = json.loads(service.cloud.put.await_args.kwargs['content'])
    assert ('target_duration_ms' in consent['clip_policy']['allowed_changes']) is timing
    assert consent['approved_omission_chr_ids'] == []
    plan = service.create.await_args.kwargs['plan']
    assert plan['format'] == 'ms.spend_authorization/v1'
    assert plan['scene_ids'] == ['scene-1'] and plan['max_attempts'] == 4
    assert 'scene_allocations' not in plan and 'per_image_attempt_cap' not in plan
    assert service.create.await_args.kwargs['desired_frame_count'] == 30
    assert service.create.await_args.kwargs['web_build_revision'] == 'web123456789'
    assert 'plan' not in body
    spawn.assert_not_awaited()
    service.create.reset_mock()
    body['authoring_revision'] = 'stale-story'
    assert client.post('/api/projects/test-project/production-runs', json=body).status_code == 409
    service.create.assert_not_awaited()


def test_paid_stage_cannot_start_without_wallet_reconciliation(harness, monkeypatch):
    client, _service, spawn, run_id, _ = harness
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: False)
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/stages', json={
        'authoring_revision': 'revision-1', 'expected_version': 2, 'stage': 'prepare', 'authorize': True})
    assert response.status_code == 409 and 'wallet reconciliation' in response.json()['detail']
    spawn.assert_not_awaited()


def test_automatic_policy_amendment_is_one_owned_transaction_with_no_separate_stage_post(harness, monkeypatch):
    client, service, spawn, run_id, deps = harness
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: service.client)
    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: '1234567abcde')
    gate = AsyncMock(return_value=SimpleNamespace(allowed=True, audit_only=False, balance_credits=40))
    monkeypatch.setattr('core.economy.economy_preflight_gate', gate)
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'plan': {'authorized_micro_usd': 40000000}}))
    amend = AsyncMock(return_value={'id': 'immutable-amendment'})
    monkeypatch.setattr('pipeline.production.automatic_policy.AutomaticPolicy', lambda _: SimpleNamespace(amend=amend))
    identity = str(uuid4())
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/automatic-policy', json={
        'expected_version': 2, 'amendment_id': identity, 'review_policy': 'automatic_clear',
        'reason': 'Continue within the current budget; retain nonblocking observations.'})
    assert response.status_code == 200, response.text
    assert amend.await_args.kwargs == {'project_id': 'test-project', 'user_id': deps.current_actor_id(),
        'run_id': run_id, 'expected_version': 2, 'amendment_id': identity,
        'reason': 'Continue within the current budget; retain nonblocking observations.'}
    gate.assert_awaited_once()
    spawn.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()
    service.dispatch.assert_not_awaited()


def test_default_automatic_run_checks_wallet_and_rejects_client_budget_plan(harness, monkeypatch):
    client, service, spawn, run_id, deps = harness
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: service.client)
    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: '1234567abcde')
    gate = AsyncMock(return_value=SimpleNamespace(allowed=True, audit_only=False, balance_credits=40))
    monkeypatch.setattr('core.economy.economy_preflight_gate', gate)
    deps.bootstrap.return_value = {'prerequisites': [], 'scenes': [{'scene_id': 'scene-1', 'scope': 'short-film'}],
        'scopes': ['short-film'], 'tariff_revision': 'tariff-1', 'capability_revision': 'capability-1',
        'desired_frame_count': 24}
    monkeypatch.setattr('pipeline.directing.executor_config.persist_server_config', AsyncMock(return_value={'artifact_id': 'config'}))
    service.cloud.put = AsyncMock(return_value=SimpleNamespace(reference=lambda: {'artifact_id': 'consent'}))
    body = {'mode': 'ms.director', 'run_id': run_id, 'authoring_revision': 'revision-1',
        'scope': 'short-film'}
    assert client.post('/api/projects/test-project/production-runs', json=body).status_code == 200
    assert service.create.await_args.kwargs['review_policy'] == 'automatic_clear'
    assert service.create.await_args.kwargs['plan']['authorized_micro_usd'] == 4_000_000
    assert client.post('/api/projects/test-project/production-runs', json={**body, 'plan': {'image_attempt_cap': 9}}).status_code == 422
    gate.assert_awaited_once()
    spawn.assert_not_awaited()  # SQL creation owns the durable first queue.
    service.create.reset_mock()
    gate.return_value = SimpleNamespace(allowed=False, audit_only=False, balance_credits=0)
    assert client.post('/api/projects/test-project/production-runs', json=body).status_code == 402
    service.create.assert_not_awaited()


def test_owner_can_close_stale_authored_plan_without_scheduling_or_deleting(harness):
    client, service, spawn, run_id, deps = harness
    deps.current_authoring_revision.return_value = 'new-source'
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/close',
        json={'expected_version': 2, 'reason': 'Use updated approved reference images'})
    assert response.status_code == 200 and response.json()['status'] == 'closed'
    assert service.close.await_args.kwargs['expected_version'] == 2
    spawn.assert_not_awaited()
    service.close.side_effect = RuntimeError('production_close_unsettled_usage')
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/close',
        json={'expected_version': 2, 'reason': 'Use updated references'})
    assert response.status_code == 409 and 'reconciled' in response.json()['detail']


@pytest.mark.parametrize('failure_kind', [None, 'provider_response_unavailable'])
def test_replacement_authorization_requires_acknowledgment_owner_and_current_source(harness, monkeypatch, failure_kind):
    client, service, spawn, run_id, deps = harness
    authorize = AsyncMock(return_value={'authorization_id': str(uuid4())})
    monkeypatch.setattr('pipeline.production.replacements.ReasoningReplacements',
                        lambda persistence: SimpleNamespace(authorize=authorize))
    attempt_id = str(uuid4())
    url = f'/api/projects/test-project/production-runs/{run_id}/replacements'
    body = {'expected_version': 2, 'attempt_id': attempt_id,
            'reason': 'The original charge stays reserved; authorize a separate stored request.',
            'acknowledge_uncertain_charge': False}
    if failure_kind:
        body['failure_kind'] = failure_kind
    assert client.post(url, json=body).status_code == 422
    authorize.assert_not_awaited()
    body['acknowledge_uncertain_charge'] = True
    deps.current_authoring_revision.return_value = 'new-source'
    assert client.post(url, json=body).status_code == 409
    authorize.assert_not_awaited()
    deps.current_authoring_revision.return_value = 'revision-1'
    assert client.post(url, json=body).status_code == 200
    assert authorize.await_args.kwargs == {'project_id': 'test-project',
        'user_id': deps.current_actor_id(), 'run_id': run_id, 'expected_version': 2,
        'attempt_id': attempt_id, 'reason': body['reason'],
        **({'unavailable_response': True} if failure_kind else {})}
    service.get.assert_awaited_with(project_id='test-project', user_id=deps.current_actor_id(), run_id=run_id)
    spawn.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()


def test_replacement_authorization_conflict_does_not_queue_or_grant(harness, monkeypatch):
    client, service, spawn, run_id, _ = harness
    authorize = AsyncMock(side_effect=ValueError('Production context changed'))
    monkeypatch.setattr('pipeline.production.replacements.ReasoningReplacements',
                        lambda persistence: SimpleNamespace(authorize=authorize))
    url = f'/api/projects/test-project/production-runs/{run_id}/replacements'
    body = {'expected_version': 1, 'attempt_id': str(uuid4()), 'reason': 'Replacement within repair cap',
            'acknowledge_uncertain_charge': True}
    assert client.post(url, json=body).status_code == 409
    spawn.assert_not_awaited()
    service.client.create_media_execution_authorization.assert_not_awaited()


@pytest.mark.parametrize('authorized', [False, True])
def test_unavailable_response_get_exposes_exact_existing_replacement_flow(harness, monkeypatch, authorized):
    client, service, spawn, run_id, deps = harness
    service.get.return_value['context']['review_policy'] = 'automatic_clear'
    attempt = str(uuid4())
    ref = {'artifact_id': str(uuid4())}
    detail = {'format': 'ms.paid_recovery/v1', 'run_id': run_id, 'next_cursor': None, 'results': [{
        'attempt_id': attempt, 'target_id': 'frame:observer', 'category': 'agent',
        'result': {'status': 'operator_reconciliation', 'reason': 'provider_response_unavailable'}}]}
    job = {'id': str(uuid4()), 'job_key': 'frame_generation', 'status': 'error', 'payload': {
        'ms_director_result': {'run_id': run_id, 'stage': 'frames', 'status': 'needs_input', 'diagnostic_reference': ref}}}
    service.client.select_rows = AsyncMock(side_effect=lambda table, **kwargs:
        [job] if table == 'morpheuswire_pipeline_jobs' else [])
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[])
    service._json = AsyncMock(return_value=detail)
    mapping = AsyncMock(return_value={'authorization_id': str(uuid4())} if authorized else None)
    monkeypatch.setattr('pipeline.production.replacements.ReasoningReplacements',
        lambda _: SimpleNamespace(for_original=mapping))
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200, response.text
    diagnostic = response.json()['diagnostic']
    assert 'could not retrieve' in diagnostic['message']
    assert 'cost remains unknown and reserved' in diagnostic['message']
    if authorized:
        assert 'replacement' not in diagnostic
        assert diagnostic['resolution'] == {'action': 'resume_authorized_replacement', 'stage': 'frames'}
    else:
        assert diagnostic['replacement'] == {'attempt_id': attempt, 'stage': 'frames',
            'failure_kind': 'provider_response_unavailable'}
    service._json.assert_awaited_once_with('test-project', deps.current_actor_id(), ref, 'manifest')
    spawn.assert_not_awaited()


@pytest.mark.parametrize(('code', 'message'), [
    ('active_work', 'active project work'), ('revision_conflict', 'Production context changed'),
    ('capacity_unavailable', 'retry limit'), ('identity_conflict', 'already exists'),
])
def test_replacement_rpc_conflicts_offer_a_safe_action_without_exposing_database_details(harness, monkeypatch, code, message):
    client, _, spawn, run_id, _ = harness
    authorize = AsyncMock(side_effect=RuntimeError('reasoning_replacement_' + code + ' private details'))
    monkeypatch.setattr('pipeline.production.replacements.ReasoningReplacements',
                        lambda persistence: SimpleNamespace(authorize=authorize))
    response = client.post(f'/api/projects/test-project/production-runs/{run_id}/replacements', json={
        'expected_version': 2, 'attempt_id': str(uuid4()), 'reason': 'Proceed within the existing repair cap',
        'acknowledge_uncertain_charge': True})
    assert response.status_code == 409 and message in response.json()['detail']
    assert 'private details' not in response.text
    spawn.assert_not_awaited()


@pytest.mark.parametrize('known', [True, False])
@pytest.mark.parametrize('reason', [None, 'storyatom_stale_context'])
def test_get_projects_exact_saved_recovery_or_safe_operator_action_without_raw_errors(harness, known, reason):
    from tests.test_ms_recovery_display import fixture
    from web.production_recovery import OPERATOR_MESSAGE, SAVED_MESSAGE

    client, service, spawn, _, deps = harness
    saved, args, _, wallet = asyncio.run(fixture())
    run_id = args['run']['run_id']
    # The route uses the authenticated actor, then an exact owned manifest.
    saved.client.user = args['user_id'] = wallet['user_id'] = deps.current_actor_id()
    service.client = saved.client
    service.cloud = saved.cloud
    service.get.return_value = {**service.get.return_value, **args['run']}
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}, 'plan': {}}))
    service.reviews = AsyncMock(return_value=[])
    ref = {'artifact_id': str(uuid4()), 'sha256': 'e'*64, 'media_type': 'application/json',
           'durable_uri': 'supabase://exact-owned-manifest'}
    detail = args['detail']
    detail['message'] = 'private DB/provider failure text'
    if not known:
        detail['results'][0]['result']['reason'] = 'unknown private exception'
    service._json = AsyncMock(return_value=detail)
    job = {**args['job'], 'message': 'private job error', 'payload': {'ms_director_result': {
        **args['result'], 'status': 'needs_input', 'diagnostic_reference': ref}}}
    if reason:
        job['payload']['ms_director_result']['reason'] = reason
    original_select = service.client.select_rows
    async def select(table, **kwargs):
        if table in {'morpheuswire_production_frame_slots', 'morpheuswire_production_clip_slots'}:
            return []
        if table == 'morpheuswire_pipeline_jobs':
            assert kwargs['filters']['owner_user_id'] == 'eq.' + args['user_id']
            assert kwargs['filters']['payload->ms_director->>run_id'] == 'eq.' + run_id
            return [job]
        return await original_select(table, **kwargs)
    service.client.select_rows = select
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200, response.text
    diagnostic = response.json()['diagnostic']
    assert diagnostic['message'] == (SAVED_MESSAGE if known else OPERATOR_MESSAGE)
    assert diagnostic['resolution']['action'] == ('resume_saved_work' if known else 'operator_attention')
    assert diagnostic['reference'] == ref
    assert 'private' not in response.text and 'SupabaseRequestError' not in response.text
    assert response.json()['next_stage'] is None
    service._json.assert_awaited_once_with('test-project', args['user_id'], ref, 'manifest')
    service.dispatch.assert_not_awaited()
    service.client.rpc.assert_not_awaited()
    spawn.assert_not_awaited()

@pytest.mark.parametrize('replay', [False, True])
@pytest.mark.parametrize('fault', [None, 'legacy', 'closed_budget', 'capacity', 'unresolved', 'stale', 'other_issue', 'candidate'])
def test_saved_machine_look_reads_observation_and_only_resumes_current_schema_repair(harness, fault, replay):
    client, service, spawn, run_id, deps = harness
    row = service.get.return_value
    row['status'] = 'pending_preparation'
    row['context']['review_policy'] = 'automatic_clear'
    stamp = row['context']['revision_stamp']
    candidate = {'artifact_id': 'candidate'}
    review = {'stage': 'look', 'decision': 'pending', 'target_id': 'bible',
              'revision_stamp': stamp, 'candidate_reference': candidate}
    budget = {'state': 'authorized', 'revision_stamp': stamp, 'plan': {'format': 'ms.spend_authorization/v1'}}
    detail = {'format': 'ms.machine_look_verdict/v1', 'run_id': run_id, 'project_id': 'test-project',
              'owner_user_id': deps.current_actor_id(), 'revision_stamp': stamp, 'actor': 'machine',
              'decision': 'repair', 'stage': 'look', 'policy': 'automatic_clear', 'target_id': 'bible',
              'candidate_reference': candidate, 'unresolved_decisions': [],
              'look_preflight': {'issues': [{'code': 'LOOK_APPEND'}]},
              'renderer_capacity': {'available': True, 'blocked': False, 'issues': []}}
    if fault == 'legacy': budget['plan']['format'] = 'legacy'
    if fault == 'closed_budget': budget['state'] = 'closed'
    if fault == 'capacity': detail['renderer_capacity']['blocked'] = True
    if fault == 'unresolved': detail['unresolved_decisions'] = ['Keep owner choice']
    if fault == 'stale': detail['revision_stamp'] = {'budget_revision': 'stale'}
    if fault == 'other_issue': detail['look_preflight']['issues'].append({'code': 'LOOK_LOCKED'})
    if fault == 'candidate': detail['candidate_reference'] = {'artifact_id': 'other'}
    ref = {'artifact_id': 'verdict'}
    result = {'status': 'needs_input', 'stage': 'prepare', 'run_id': run_id,
              'reason': 'automatic_look_repair_budget_exhausted', 'diagnostic_reference': ref}
    job = {'id': 'job', 'status': 'error', 'job_key': 'production_prepare', 'payload': {'ms_director_result': result}}
    service.budget = SimpleNamespace(snapshot=AsyncMock(return_value=budget))
    service.reviews = AsyncMock(return_value=[review])
    service._json = AsyncMock(return_value=detail)
    if replay:
        result.pop('reason')
        result['diagnostic_reference'] = {'artifact_id': 'replay-error'}
        service._json.side_effect = [
            {'format': 'ms.director_runtime_diagnostic/v1', 'run_id': run_id, 'stage': 'prepare',
             'error_type': 'SupabaseRequestError', 'database_code': 'P0001',
             'failure_details': {'call_sites': [{'function': 'record_machine_look',
                 'path': 'pipeline/directing/machine_visual_review.py'}]}}, detail]
    service.client.select_rows = AsyncMock(side_effect=lambda table, **kw:
        [job] if table == 'morpheuswire_pipeline_jobs' else
        [{'verdict_reference': ref}] if table == 'morpheuswire_machine_look_verdicts' else [])
    response = client.get(f'/api/projects/test-project/production-runs/{run_id}')
    assert response.status_code == 200, response.text
    service._json.assert_any_await('test-project', deps.current_actor_id(), ref, 'observation')
    assert response.json()['diagnostic']['resolution']['action'] == (
        'operator_attention' if fault else 'resume_authorized_look_repair')
    spawn.assert_not_awaited()
