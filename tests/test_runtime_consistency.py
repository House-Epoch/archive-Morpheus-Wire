import json
import logging

from core.runtime_consistency import project_runtime_projection
from workers.watchdog_policy import outline_watchdog_seconds


def test_active_authoring_overrides_artifact_ready_and_reports_contradictions():
    original = {'status': 'ready', 'metadata': {'sourceFiles': ['story.md', 'pitch.md']}}
    row = {'job_key': 'atom_outline', 'status': 'running', 'message': 'Rendering references',
           'payload': {'dispatch_revision': 'dev', 'worker_build_revision': '52c5a6883aba'}}
    view, anomalies = project_runtime_projection(original, [row])
    assert view['status'] == 'authoring'
    assert view['artifactStatus'] == 'ready'
    assert view['metadata']['inputFileInventory'] == ['story.md', 'pitch.md']
    assert 'sourceFiles' not in view['metadata']
    assert original['metadata']['sourceFiles'] == ['story.md', 'pitch.md']
    assert set(anomalies) == {'ready_with_active_authoring', 'authoring_with_reference_progress', 'deployed_job_missing_dispatch_revision'}
    row['status'] = 'error'
    assert project_runtime_projection(original, [row])[0]['status'] == 'needs_repair'
    assert 'ready_with_failed_authoring' in project_runtime_projection(original, [row])[1]


def test_outline_execution_cannot_inherit_reference_stage(tmp_path, monkeypatch):
    from web.workspace_phase_status import pipeline_runtime_progress
    monkeypatch.setattr('web.workspace_progress_storyatom.derive_storyatom_status', lambda *a: ('generating_references', 50))
    view = pipeline_runtime_progress(tmp_path, {}, 1, {'status': 'running', 'progress': 50})
    assert view['activePhase'] == 1
    assert 'reference' not in view['message'].lower()
    assert view['progress'] < 20
    complete = pipeline_runtime_progress(tmp_path, {}, 1, {'status': 'complete'})
    assert complete['progress'] == 20
    assert 'ready for review' in complete['message']


def test_outline_watchdog_follows_provider_with_save_margin(monkeypatch):
    monkeypatch.delenv('MORPHEUSWIRE_WORKER_OUTLINE_WATCHDOG_SECONDS', raising=False)
    monkeypatch.setenv('OPENAI_REQUEST_TIMEOUT_SECONDS', '1800')
    assert outline_watchdog_seconds() == 2160
    monkeypatch.setenv('OPENAI_REQUEST_TIMEOUT_SECONDS', '2400')
    assert outline_watchdog_seconds() == 2760
    monkeypatch.setenv('MORPHEUSWIRE_WORKER_OUTLINE_WATCHDOG_SECONDS', '1')
    assert outline_watchdog_seconds() == 2760


def test_uvicorn_preserves_real_log_severity():
    from core.logging import StructuredFormatter, uvicorn_logging_config
    config = uvicorn_logging_config('web-gateway')
    assert config['handlers']['console']['stream'] == 'ext://sys.stdout'
    formatter = StructuredFormatter(service_name='web-gateway', as_json=True)
    for level in (logging.INFO, logging.ERROR):
        record = logging.LogRecord('uvicorn.error', level, '', 0, 'startup or failure', (), None)
        assert json.loads(formatter.format(record))['level'] == logging.getLevelName(level)


def test_runtime_anomaly_types_have_distinct_persistent_dedup_keys():
    from core.logging import _dedup_key
    base = {'event': 'project_runtime_inconsistency', 'level': 'WARNING', 'project_id': 'orchid'}
    kinds = ['ready_with_active_authoring', 'authoring_with_reference_progress', 'deployed_job_missing_dispatch_revision']
    assert len({_dedup_key({**base, 'fields': {'error_type': kind}}) for kind in kinds}) == 3


def test_admin_project_query_projects_durable_execution(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from web import admin_console_api as api
    monkeypatch.setattr(api, '_require_admin_viewer', AsyncMock(return_value={'token': 'test-token'}))
    monkeypatch.setattr(api, '_ensure_team_member', AsyncMock())
    async def read(table, *, params):
        if table == 'morpheuswire_projects':
            return [{'id': 'orchid', 'name': 'Orchid', 'status': 'ready'}]
        assert table == 'morpheuswire_pipeline_jobs'
        assert params['project_id'] == 'in.(orchid)'
        return [{'project_id': 'orchid', 'job_key': 'atom_outline', 'status': 'running'}]
    monkeypatch.setattr(api, '_pgrest_service_get', read)
    request = SimpleNamespace(json=AsyncMock(return_value={'tables': ['projects']}))
    response = asyncio.run(api.agent_query('team', request))
    item = json.loads(response.body)['results'][0]
    assert item['status'] == 'authoring'
    assert item['data']['artifactStatus'] == 'ready'
