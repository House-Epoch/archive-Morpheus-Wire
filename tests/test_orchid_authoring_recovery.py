from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import HTTPException

from web.authoring_gate import require_authoring_gate
from web.sidecar_pipeline_jobs import pipeline_execution_state_from_row


@pytest.mark.parametrize('status,action,retryable', [('error', 'retry', True), ('running', 'wait', False)])
def test_terminal_revision_refusal_is_not_an_automatic_refresh(status, action, retryable):
    result = pipeline_execution_state_from_row({
        'job_key': 'preproduction_build', 'status': status,
        'payload': {'failure_cause': 'authoring_revision_mismatch',
                    'revisionState': 'missing', 'replanRequired': True,
                    'resolutionAction': 'retry_current_revision'},
    })
    assert result['action'] == action
    assert result['retryable'] is retryable
    if status == 'error':
        assert 'refreshing' not in result['displayMessage'].lower()


@pytest.mark.parametrize('gate', ['outline', 'skeleton', 'entity_review', 'references'])
@pytest.mark.parametrize('complete,revision', [(False, 'sha256:partial'), (True, '')])
def test_gate_requires_complete_authoring_and_revision(monkeypatch, tmp_path, gate, complete, revision):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=complete)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: (revision, 'package', bool(revision)))
    with pytest.raises(HTTPException) as error:
        require_authoring_gate(tmp_path, gate)
    assert error.value.status_code == 409
    assert error.value.detail['jobKey'] == 'atom_outline'


def test_accepted_revision_is_returned_for_dispatch(monkeypatch, tmp_path):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=True)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:accepted', 'package', True))
    assert require_authoring_gate(tmp_path, 'outline') == 'sha256:accepted'


def test_casting_cannot_skip_failed_preparation(monkeypatch, tmp_path):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=True), script=SimpleNamespace(complete=False)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:outline', 'package', True))
    with pytest.raises(HTTPException) as error:
        require_authoring_gate(tmp_path, 'entity_review')
    assert error.value.detail['jobKey'] == 'preproduction_build'


@pytest.mark.asyncio
async def test_recovery_frontier_survives_cloud_storage_and_scratch_discard(monkeypatch, tmp_path):
    # Real artifact/store interfaces over the deterministic Supabase transport
    # double; the live Orchid checkpoint is checked separately in the report.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors' / 'story_atom'))
    from storyatom.store.db import Store
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.storyatom.authoring_checkpoint import incomplete_authoring_frontier
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    path = tmp_path / 'old-worker' / 'test-project' / 'store.db'
    path.parent.mkdir(parents=True)
    waves = ('1', '2', '3', '3.2')
    with Store(path, 'test-project') as store:
        for agent, wave in [('synopsis_agent', '1'), ('cast_agent', '2')]:
            call = store.begin_authoring_call(run='old', agent=agent, wave=wave, scope=None, target=None)
            store.finish_authoring_call(call, parsed=True, has_more=False)
        call = store.begin_authoring_call(run='old', agent='chrono_agent', wave='3', scope='feature-length', target=None)
        store.finish_authoring_call(call, parsed=True, has_more=True)
        for agent in ('relation_agent', 'faction_agent', 'lore_agent'):
            call = store.begin_authoring_call(run='old', agent=agent, wave='3', scope=None, target=None)
            store.finish_authoring_call(call, parsed=True, has_more=False)
    artifact = await CloudArtifacts(db, namespace='recovery-test').put(
        project_id='test-project', user_id=db.user, content=path.read_bytes(),
        media_type='application/vnd.sqlite3', role='checkpoint')
    path.unlink()
    _, content = await CloudArtifacts(db, namespace='recovery-test').read(
        project_id='test-project', user_id=db.user, artifact_id=artifact.artifact_id)
    restored = tmp_path / 'replacement-worker' / 'test-project'
    restored.mkdir(parents=True)
    (restored / 'store.db').write_bytes(content)
    assert incomplete_authoring_frontier(restored, waves, 'feature-length') == ('3', '3.2')
    with Store(restored / 'store.db', 'test-project') as store:
        assert all(store.completed_chrono_sibling_for_recovery(agent=a, scope='feature-length')
                   for a in ('relation_agent', 'faction_agent', 'lore_agent'))
        assert not store.completed_chrono_sibling_for_recovery(agent='chrono_agent', scope='feature-length')


@pytest.mark.asyncio
@pytest.mark.parametrize('gate', ['outline', 'skeleton', 'entity', 'entity_review', 'pre_asset', 'pre_assets', 'reference', 'references'])
async def test_route_refuses_before_any_approval_pricing_or_dispatch(monkeypatch, tmp_path, gate):
    from unittest.mock import AsyncMock, Mock
    import web.sidecar_app as server
    monkeypatch.setattr(server, '_assert_project', lambda _: tmp_path)
    monkeypatch.setattr(server, '_refresh_project_scaffold', AsyncMock())
    monkeypatch.setattr(server, '_workspace_state', lambda: {'approvals': {}})
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=False)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:partial', 'package', True))
    approval, spend, dispatch = Mock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(server, '_apply_gate_approval', approval)
    monkeypatch.setattr(server, '_authorize_paid_stage_spend', spend)
    monkeypatch.setattr(server, '_spawn_pipeline_phase_job', dispatch)
    with pytest.raises(HTTPException):
        await server._continue_workflow_gate('project', gate)
    approval.assert_not_called()
    spend.assert_not_called()
    dispatch.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('job', ['preproduction_build', 'reference_build'])
async def test_direct_retry_cannot_bypass_incomplete_authoring(monkeypatch, tmp_path, job):
    from unittest.mock import AsyncMock
    import web.sidecar_app as server
    monkeypatch.setattr(server, '_current_project_id', lambda: 'project')
    monkeypatch.setattr(server, '_assert_project', lambda _: tmp_path)
    hydration = AsyncMock()
    monkeypatch.setattr(server, '_refresh_project_scaffold', hydration)
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=False)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:partial', 'package', True))
    inherited, spend = AsyncMock(), AsyncMock()
    monkeypatch.setattr(server, '_authoring_revision_from_completed_jobs', inherited)
    monkeypatch.setattr(server, '_authorize_paid_stage_spend', spend)
    with pytest.raises(HTTPException) as error:
        await server._spawn_pipeline_phase_job(job, 3, expected_authoring_revision='sha256:partial')
    assert error.value.detail['jobKey'] == 'atom_outline'
    hydration.assert_awaited_once_with('project', force=True)
    inherited.assert_not_called()
    spend.assert_not_called()
