"""Actual native service/route transport; no generic queue fallback or providers."""
import asyncio
from copy import deepcopy
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from persistence import SupabasePersistence, SupabaseSettings
from pipeline.production.runs import ProductionRunError, ProductionRuns
from web.routes import production_runs as routes


def inputs():
    return dict(project_id='project', user_id=str(uuid4()), job_key='frame_generation',
        authoring_revision='completed-output-v1', run_id=str(uuid4()), command_id=str(uuid4()),
        expected_version=3, approval_authority={'command_id': str(uuid4()), 'revision': 7,
            'required_gate': 'script', 'source_assets': []}, payload={'phaseNumbers': [5]})


class Transport:
    def __init__(self):
        self.client = SupabasePersistence(SupabaseSettings(url='http://localhost', service_role_key='isolated',
            asset_bucket='assets', export_bucket='exports', signed_url_ttl_seconds=60))
        self.client._request = self.request
        self.client.update_pipeline_job = AsyncMock(side_effect=AssertionError('generic queue fallback'))
        self.client.upsert_rows = AsyncMock(side_effect=AssertionError('generic REST mutation'))
        self.calls = []
        self.journal = None
        self.response = None
        self.lose_ack = False
        self.queue = {'worker_origin': 'isolated-local', 'dispatch_revision': 'original-build',
                      'dispatch_revision_pin_released': False}
        self.queue_context = lambda: deepcopy(self.queue)

    async def request(self, method, path, **kwargs):
        self.calls.append((method, path, deepcopy(kwargs)))
        if method == 'GET' and path == '/rest/v1/morpheuswire_native_dispatch_commands':
            assert kwargs['params']['select'] == 'command_id,request'
            return httpx.Response(200, json=[self.journal] if self.journal else [])
        assert method == 'POST' and path == '/rest/v1/rpc/morpheuswire_dispatch_production_stage'
        request = kwargs['json']
        if self.journal:
            # The SQL integration suite proves this immutable identity check;
            # here it exposes accidental caller rebasing of any RPC input.
            if request != self.original:
                raise ValueError('native_dispatch_command_identity_conflict')
            return httpx.Response(200, json=self.response)
        self.original = deepcopy(request)
        self.journal = {'command_id': request['p_command_id'], 'request': {'payload': request['p_payload']}}
        self.response = {'commandId': request['p_command_id'], 'jobId': str(uuid4()),
            'runId': request['p_run_id'], 'approval_authority': request['p_payload']['approval_authority'],
            'replayed': False, 'dispatchCurrent': True,
            'currentJob': {'status': 'queued', 'message': 'Queued', 'cancel_requested': False,
                           'payload': {'native_dispatch_command_id': request['p_command_id']}}}
        self.response['currentJob']['id'] = self.response['jobId']
        if self.lose_ack:
            self.lose_ack = False
            raise RuntimeError('lost acknowledgement after committed SQL admission')
        return httpx.Response(200, json=self.response)


def test_actual_dispatch_calls_only_sql_with_exact_observed_authority():
    db = Transport()
    args = inputs()
    fresh = AsyncMock()
    result = asyncio.run(ProductionRuns(db.client).dispatch(
        **args, queue_context=db.queue_context, before_admission=fresh))
    assert result['currentJob']['status'] == 'queued'
    assert db.original == {'p_project_id': args['project_id'], 'p_actor_user_id': args['user_id'],
        'p_command_id': args['command_id'], 'p_approval_command_id': args['approval_authority']['command_id'],
        'p_expected_approval_revision': 7, 'p_run_id': args['run_id'], 'p_expected_run_version': 3,
        'p_job_key': 'frame_generation', 'p_authoring_revision': 'completed-output-v1',
        'p_payload': {'phaseNumbers': [5], 'approval_authority': args['approval_authority'], **db.queue}}
    fresh.assert_awaited_once()
    db.client.update_pipeline_job.assert_not_awaited()
    db.client.upsert_rows.assert_not_awaited()


def test_lost_ack_uses_original_server_routing_and_skips_fresh_checks():
    db = Transport()
    args = inputs()
    fresh = AsyncMock()
    runs = ProductionRuns(db.client)
    db.lose_ack = True
    with pytest.raises(RuntimeError, match='lost acknowledgement'):
        asyncio.run(runs.dispatch(**args, queue_context=db.queue_context, before_admission=fresh))
    original = deepcopy(db.original)
    db.queue = {**db.queue, 'worker_origin': 'another-origin', 'dispatch_revision': 'new-build'}
    db.response.update(replayed=True)
    db.response['currentJob']['status'] = 'running'
    result = asyncio.run(runs.dispatch(**args, queue_context=lambda: pytest.fail('routing rebased'),
                                      before_admission=AsyncMock(side_effect=AssertionError('live checks after ACK'))))
    assert result['replayed'] and result['currentJob']['status'] == 'running'
    assert db.original == original
    fresh.assert_awaited_once()


@pytest.mark.parametrize('field,value', [('expected_version', 4), ('authoring_revision', 'new-output'),
                                        ('run_id', str(uuid4()))])
def test_command_reuse_never_rebases_client_observed_fields(field, value):
    db = Transport()
    args = inputs()
    runs = ProductionRuns(db.client)
    asyncio.run(runs.dispatch(**args, queue_context=db.queue_context))
    with pytest.raises(ValueError, match='identity_conflict'):
        asyncio.run(runs.dispatch(**(args | {field: value}), queue_context=db.queue_context,
                                 before_admission=AsyncMock(side_effect=AssertionError('new admission'))))
    db.client.update_pipeline_job.assert_not_awaited()


@pytest.mark.parametrize('changed', [{'command_id': None}, {'run_id': None}, {'expected_version': True},
                                   {'approval_authority': None}, {'expected_version': 0}])
def test_native_dispatch_missing_observed_authority_fails_before_io(changed):
    db = Transport()
    with pytest.raises(ProductionRunError, match='authority_required'):
        asyncio.run(ProductionRuns(db.client).dispatch(**(inputs() | changed), queue_context=db.queue_context))
    assert db.calls == []


def test_native_dispatch_missing_routing_fails_closed_before_mutation():
    db = Transport()
    with pytest.raises(ProductionRunError, match='queue_context_required'):
        asyncio.run(ProductionRuns(db.client).dispatch(**inputs()))
    assert len(db.calls) == 1 and db.calls[0][0] == 'GET'


def test_dispatch_freezes_client_inputs_before_fresh_prerequisite_await():
    db = Transport()
    args = inputs()

    async def mutate_caller_objects():
        args['approval_authority']['revision'] = 99
        args['payload']['phaseNumbers'].append(6)

    asyncio.run(ProductionRuns(db.client).dispatch(
        **args, queue_context=db.queue_context, before_admission=mutate_caller_objects))
    assert db.original['p_expected_approval_revision'] == 7
    assert db.original['p_payload']['approval_authority']['revision'] == 7
    assert db.original['p_payload']['phaseNumbers'] == [5]


def test_non_native_dispatch_retains_read_only_no_director_behavior():
    db = Transport()
    runs = ProductionRuns(db.client)
    runs.current = AsyncMock(return_value=None)
    assert asyncio.run(runs.dispatch(project_id='project', user_id=str(uuid4()),
        job_key='skeleton_generation', authoring_revision='input-v1')) is None
    assert db.calls == []
    runs.current.assert_awaited_once()


@pytest.fixture
def route_harness(monkeypatch):
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', '1')
    db = Transport()
    args = inputs()
    runs = ProductionRuns(db.client)
    runs.get = AsyncMock(return_value={'version': 3, 'context': {'revision_stamp': {'budget_revision': 'budget'}}})
    runs.validate_dispatch = AsyncMock()
    db.client.create_media_execution_authorization = AsyncMock()
    revision = AsyncMock(return_value=args['authoring_revision'])
    spawn = AsyncMock(side_effect=AssertionError('generic queue spawn'))
    monkeypatch.setattr(routes, 'ProductionRuns', lambda _client: runs)
    monkeypatch.setattr('pipeline.media.billing.per_item_media_billing_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.economy_enabled', lambda: True)
    monkeypatch.setattr('core.economy_settlement.get_economy_persistence', lambda: db.client)
    deps = routes.ProductionRunRouteDependencies(assert_project=lambda _project: Path('project'),
        current_actor_id=lambda: args['user_id'], get_client=lambda: db.client,
        current_authoring_revision=revision, spawn_pipeline_phase_job=spawn,
        bootstrap=AsyncMock(), web_build_revision=lambda: 'irrelevant-web-build',
        native_dispatch_payload=db.queue_context)
    app = FastAPI()
    app.include_router(routes.create_production_run_router(deps))
    body = {'authoring_revision': args['authoring_revision'], 'expected_version': 3,
        'stage': 'frames', 'authorize': True, 'approvalAuthority': args['approval_authority'],
        'dispatchCommandId': args['command_id']}
    return TestClient(app), db, runs, revision, spawn, args, body


def test_stage_route_returns_actual_sql_status_and_stable_grant(route_harness):
    client, db, runs, revision, spawn, args, body = route_harness
    url = f"/api/projects/project/production-runs/{args['run_id']}/stages"
    first = client.post(url, json=body)
    assert first.status_code == 200 and first.json()['status'] == 'queued'
    grant = db.client.create_media_execution_authorization.await_args.kwargs
    assert grant['metadata']['approval_authority'] == body['approvalAuthority']
    assert grant['authoring_revision'] == body['authoring_revision'] and not grant['defer_authoring_binding']
    assert db.original['p_payload']['phaseNumbers'] == [5]
    db.response.update(replayed=True)
    db.response['currentJob']['status'] = 'running'
    later = client.post(url, json=body)
    assert later.status_code == 200 and later.json()['status'] == 'running'
    db.client.create_media_execution_authorization.assert_awaited_once()
    revision.assert_awaited_once()
    spawn.assert_not_awaited()


@pytest.mark.parametrize('status', ['error', 'cancel_requested', 'complete'])
def test_obsolete_retry_returns_actual_projection_without_grant_or_spawn(route_harness, status):
    client, db, runs, revision, spawn, args, body = route_harness
    url = f"/api/projects/project/production-runs/{args['run_id']}/stages"
    db.lose_ack = True
    assert client.post(url, json=body).status_code == 503
    db.response.update(replayed=True, dispatchCurrent=False)
    db.response['currentJob'].update(status=status, cancel_requested=True)
    # New live state must not hide the original admission after lost ACK.
    runs.get.side_effect = AssertionError('live run looked up on replay')
    revision.side_effect = AssertionError('new authored revision looked up on replay')
    db.queue.update(worker_origin='another-origin', dispatch_revision='another-build')
    response = client.post(url, json=body)
    assert response.status_code == 409
    detail = response.json()['detail']
    assert detail['error'] == 'native_dispatch_obsolete'
    assert detail['admission']['currentJob']['status'] == status
    db.client.create_media_execution_authorization.assert_awaited_once()
    spawn.assert_not_awaited()


def test_route_missing_command_never_dispatches_or_spawns(route_harness):
    client, db, runs, revision, spawn, args, body = route_harness
    body.pop('dispatchCommandId')
    assert client.post(f"/api/projects/project/production-runs/{args['run_id']}/stages", json=body).status_code == 428
    assert db.calls == []
    runs.get.assert_not_awaited()
    spawn.assert_not_awaited()


@pytest.mark.parametrize('label', ['approval_authority_busy', 'approval_authority_stale',
                                 'native_dispatch_context_stale', 'native_dispatch_publication_stale',
                                 'native_dispatch_command_identity_conflict'])
def test_route_exposes_definitive_sql_label_for_request_recovery(route_harness, label):
    client, db, runs, revision, spawn, args, body = route_harness
    runs.dispatch = AsyncMock(side_effect=ValueError(label))
    response = client.post(f"/api/projects/project/production-runs/{args['run_id']}/stages", json=body)
    assert response.status_code == 409
    assert response.json()['detail']['error'] == label
    spawn.assert_not_awaited()
