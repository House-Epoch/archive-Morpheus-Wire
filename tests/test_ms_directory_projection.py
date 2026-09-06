"""Offline directory control/API tests; native live proof belongs to deployment."""
import asyncio
from copy import deepcopy

import pytest
from fastapi import HTTPException

from tests.test_gateway_bridge_project_routes import _deps
from web.routes import gateway_bridge_projects as routes


@pytest.mark.parametrize('run_status', ['pending_preparation', 'ready'])
def test_active_plan_replaces_legacy_video_status_with_one_owned_batch_and_no_graph(tmp_path, monkeypatch, run_status):
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'true')
    calls = {}
    rows = [{'id': 'project_'+str(i), 'name': 'Project '+str(i), 'status': 'generating_video', 'progress': 85}
            for i in range(3)]
    original = deepcopy(rows)
    for row in rows:
        directory = tmp_path/'owner_1'/row['id']
        directory.mkdir(parents=True)
        (directory/'project_manifest.json').write_text('{}')

    async def fetch(_owner, **kwargs):
        return rows

    async def select(table, *, params):
        calls.setdefault('tables', []).append(table)
        if table == 'morpheuswire_production_runs':
            assert params['owner_user_id'] == 'eq.owner_1' and params['status'] == 'neq.closed'
            assert params['project_id'] == 'in.(project_0,project_1,project_2)'
            return [{'project_id': row['id'], 'owner_user_id': 'owner_1', 'run_id': 'run_'+row['id'],
                     'status': run_status, 'context': {}} for row in rows]
        assert table == 'morpheuswire_pipeline_jobs'
        return [{'project_id': row['id'], 'job_key': 'video_generation', 'status': 'error', 'progress': 100,
                 'payload': {'ms_director': {'run_id': 'old_run'}}} for row in rows] + [{
            'project_id': row['id'], 'job_key': 'production_prepare', 'status': 'error', 'progress': 0,
            'payload': {'ms_director': {'run_id': 'run_'+row['id'], 'operation': 'prepare'},
                'ms_director_result': {'run_id': 'run_'+row['id'], 'stage': 'prepare', 'status': 'needs_input',
                    'completed': 0, 'total': 0}}} for row in rows]

    def graph(*args, **kwargs):
        raise AssertionError('An active MS directory row must not read a legacy graph')

    deps = _deps(tmp_path, calls, fetch_user_projects_rows=fetch, supabase_rest_select=select,
        build_project_summary_scoped=graph)
    result = asyncio.run(routes.bridge_list_projects(object(), deps=deps, hydrate=True))
    assert calls['tables'] == ['morpheuswire_production_runs', 'morpheuswire_pipeline_jobs']
    assert all(item['status'] == 'generating_assets' and item['progress'] == 0
               and item['currentGate'] is None and item['pipelineJob']['key'] == 'production_prepare'
               for item in result['items'])
    assert not calls.get('touches') and not calls.get('writes') and not calls.get('hydrates')
    assert rows == original


@pytest.mark.parametrize('mode', ['disabled', 'no_run', 'closed', 'other_owner'])
def test_closed_absent_or_disabled_run_preserves_existing_directory(tmp_path, monkeypatch, mode):
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'false' if mode == 'disabled' else 'true')
    tables = []

    async def fetch(_owner, **kwargs):
        return [{'id': 'project_1', 'name': 'Existing', 'status': 'generating_video', 'progress': 85}]

    async def select(table, *, params):
        tables.append(table)
        if table == 'morpheuswire_production_runs' and mode in {'closed', 'other_owner'}:
            return [{'project_id': 'project_1', 'run_id': 'unusable', 'context': {},
                'status': 'closed' if mode == 'closed' else 'ready',
                'owner_user_id': 'foreign' if mode == 'other_owner' else 'owner_1'}]
        return []

    result = asyncio.run(routes.bridge_list_projects(object(), deps=_deps(tmp_path, {},
        fetch_user_projects_rows=fetch, supabase_rest_select=select)))
    assert result['items'][0]['status'] == 'generating_video' and result['items'][0]['progress'] == 85
    assert ('morpheuswire_production_runs' in tables) == (mode != 'disabled')


@pytest.mark.parametrize(('stage', 'completed', 'total', 'status', 'progress'), [
    ('frames', 1, 6, 'generating_frames', 16), ('frames', 6, 6, 'timeline_review', 100),
    ('clips', 3, 6, 'generating_video', 50), ('clips', 6, 6, 'video_review', 100)])
def test_current_plan_progress_requires_matching_durable_runtime_result(stage, completed, total, status, progress):
    summary = {'status': 'generating_video', 'progress': 85}
    run = {'run_id': 'current', 'status': 'ready'}
    job = {'payload': {'ms_director': {'run_id': 'current', 'operation': stage},
        'ms_director_result': {'run_id': 'current', 'stage': stage, 'completed': completed, 'total': total}}}
    routes._apply_directory_production_run(summary, run, job)
    assert summary['status'] == status and summary['progress'] == progress
    job['payload']['ms_director_result']['run_id'] = 'old_run'
    routes._apply_directory_production_run(summary, run, job)
    assert summary['progress'] == 0


@pytest.mark.parametrize('job_status', ['queued', 'running', 'paused', 'error', 'complete'])
def test_ready_run_keeps_current_prepare_job_in_planning_without_inventing_media_completion(job_status):
    summary = {'status': 'generating_video', 'progress': 85, 'currentGate': 'video'}
    run = {'run_id': 'current', 'status': 'ready'}
    job = {'job_key': 'production_prepare', 'status': job_status, 'payload': {
        'ms_director': {'run_id': 'current', 'operation': 'prepare'},
        'ms_director_result': {'run_id': 'current', 'stage': 'prepare', 'completed': 1, 'total': 1}}}
    routes._apply_directory_production_run(summary, run, job)
    assert summary == {'status': 'generating_assets', 'progress': 0, 'currentGate': None}
    # A different run's preparation must not supersede the ready current run.
    job['payload']['ms_director']['run_id'] = 'old_run'
    routes._apply_directory_production_run(summary, run, job)
    assert summary == {'status': 'generating_frames', 'progress': 0, 'currentGate': None}


def test_unavailable_active_run_authority_does_not_display_old_success(tmp_path, monkeypatch):
    monkeypatch.setenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', 'true')

    async def select(table, *, params):
        raise TimeoutError('synthetic database unavailable')

    deps = _deps(tmp_path, {}, supabase_rest_select=select)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes._current_directory_production_runs(['project_1'], 'owner_1', deps=deps))
    assert error.value.status_code == 503


def test_current_frame_completion_outranks_prior_prepare_failure(tmp_path):
    async def select(table, *, params):
        return [{'project_id': 'project_1', 'job_key': 'frame_generation', 'status': 'complete',
                 'payload': {'ms_director': {'run_id': 'current', 'operation': 'frames'}}},
                {'project_id': 'project_1', 'job_key': 'production_prepare', 'status': 'error',
                 'payload': {'ms_director': {'run_id': 'current', 'operation': 'prepare'}}}]
    result = asyncio.run(routes._latest_pipeline_jobs_for_projects(['project_1'],
        deps=_deps(tmp_path, {}, supabase_rest_select=select), production_runs={'project_1': {'run_id': 'current'}}))
    assert result['project_1']['job_key'] == 'frame_generation'
