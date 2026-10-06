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


@pytest.mark.parametrize('current', [None, 'revision-before', 'revision-after'])
def test_revision_overlay_preserves_authoring_retry_from_checkpoint(current):
    from web.workspace_workers import apply_worker_revision_overlay

    execution = pipeline_execution_state_from_row({
        'job_key': 'atom_outline', 'status': 'error',
        'payload': {'failure_cause': 'storyatom_authoring_incomplete'},
    })
    worker = {'id': 'atom_outline', 'status': 'error',
              'expectedAuthoringRevision': 'revision-before', 'execution': execution}
    apply_worker_revision_overlay([worker], current_revision=current)
    assert worker['currentAuthoringRevision'] == current
    assert worker['execution']['state'] == 'failed'
    assert worker['execution']['action'] == 'retry'
    assert worker['execution']['retryable'] is True
    assert worker['execution']['requiresUserInput'] is True
    assert worker['execution']['recoveryMode'] == 'manual'
    assert worker['resolutionAction'] == 'resume_from_checkpoint'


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


def test_entity_gate_allows_outline_without_beats(monkeypatch, tmp_path):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=True), script=SimpleNamespace(complete=False)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:outline', 'package', True))
    assert require_authoring_gate(tmp_path, 'entity_review') == 'sha256:outline'


def test_script_gate_still_requires_beats(monkeypatch, tmp_path):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=True), script=SimpleNamespace(complete=False)))
    monkeypatch.setattr('pipeline.storyatom.consumption.resolve_presentation_revision', lambda _: ('sha256:outline', 'package', True))
    with pytest.raises(HTTPException) as error:
        require_authoring_gate(tmp_path, 'script')
    assert error.value.detail['jobKey'] == 'script_generation'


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


@pytest.mark.parametrize('mode', ['system', 'automatic'])
def test_structural_failure_projects_system_repair_without_user_retry(mode):
    result = pipeline_execution_state_from_row({
        'job_key': 'atom_outline', 'status': 'error',
        'payload': {'failure_cause': 'storyatom_authoring_incomplete',
                    'requires_user_input': False, 'recovery_mode': mode, 'retryable': True},
    })
    assert result['state'] == 'failed'
    assert result['requiresUserInput'] is False
    assert result['recoveryMode'] == mode
    assert result['action'] == 'none'
    assert result['retryable'] is False
    assert 'resume' not in result['displayMessage'].lower()


@pytest.mark.asyncio
async def test_semantic_receipt_reuses_paid_output_after_cloud_rehydration(monkeypatch, tmp_path):
    import json
    import shutil
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors' / 'story_atom'))
    from storyatom.store.db import Store
    from storyatom.intake.grid import Grid
    from storyatom.intake.normalize import reflow
    from storyatom.policy import resolve_policy
    from storyatom.llm.client import LlmResult, RetryPolicy
    from storyatom.agents.roles import PromptSet
    from storyatom.waves.runner import WaveRunner
    from storyatom.waves.spec import AGENTS
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble

    purchased = []
    class Provider:
        async def chat_json(self, system, user, **kwargs):
            purchased.append(user)
            return LlmResult(content='{"nodes": []}', model='gpt-5.6-sol',
                finish_reason='stop', input_tokens=1000, output_tokens=100, provider='openai',
                usage_raw={'prompt_tokens': 1000, 'completion_tokens': 100})
    pool = SimpleNamespace(config=SimpleNamespace(max_concurrency=1, gate_waves=()),
        retry=RetryPolicy(attempts=1), for_agent=lambda _: Provider())
    source = 'No relationships are described.'
    grid = Grid(rows=reflow(source, 'source.txt'), files=['source.txt'])
    policy = resolve_policy('strict', 'feature-length', project='test-project', run='first')
    prompts = PromptSet(Path(__file__).resolve().parents[1] / 'vendors/story_atom/agent_prompts')
    old = tmp_path/'old-worker'/'test-project'
    old.mkdir(parents=True)
    with Store(old/'store.db', 'test-project') as store:
        runner = WaveRunner(store=store, grid=grid, policy=policy, client_pool=pool, prompts=prompts)
        report = await runner.run_agent(AGENTS['relation_agent'])
        assert not report.calls[0].blocking_problems
        receipt = dict(store._conn.execute('SELECT * FROM authoring_calls').fetchone())
        assert receipt['accepted_artifact'] and receipt['actual_cost'] > 0
        assert receipt['response_text'] == '{"nodes": []}'
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='semantic-receipt')
    # Every resumable input and output goes through the application Storage interface.
    objects = {}
    for file in old.rglob('*'):
        if file.is_file():
            artifact = await cloud.put(project_id='test-project', user_id=db.user,
                content=file.read_bytes(), media_type='application/octet-stream', role='checkpoint')
            objects[str(file.relative_to(old))] = artifact.artifact_id
    source_artifact = await cloud.put(project_id='test-project', user_id=db.user,
        content=json.dumps(grid.to_dict()).encode(), media_type='application/json', role='source')
    shutil.rmtree(old)
    fresh = tmp_path/'replacement-worker'/'test-project'
    for relative, artifact_id in objects.items():
        _, content = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact_id)
        target = fresh/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    _, source_bytes = await cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=source_artifact.artifact_id)
    restored_grid = Grid.from_dict(json.loads(source_bytes))
    before = {str(p.relative_to(fresh)): p.read_bytes() for p in fresh.rglob('*.output.json')}
    with Store(fresh/'store.db', 'test-project') as store:
        recovered = WaveRunner(store=store, grid=restored_grid, policy=policy, client_pool=pool, prompts=prompts)
        report = await recovered.run_agent(AGENTS['relation_agent'])
        assert report.calls[0].usage['finish_reason'] == 'receipt_reuse'
        assert len(purchased) == 1
        assert store._conn.execute('SELECT COUNT(*) FROM authoring_calls').fetchone()[0] == 1
    assert before == {str(p.relative_to(fresh)): p.read_bytes() for p in fresh.rglob('*.output.json')}


@pytest.mark.parametrize('code,reason', [('SEMANTIC_REPAIR_LIMIT', 'storyatom_repair_limit'),
                                      ('SEMANTIC_OUTCOME_UNKNOWN', 'storyatom_outcome_unknown'),
                                      ('CHRONO_OUTPUT_CAPACITY', 'storyatom_output_capacity'),
                                      ('SOURCE_AUTHORITY_REPAIR', 'storyatom_source_authority')])
def test_semantic_recovery_fuses_have_terminal_system_owned_projection(code, reason):
    from workers.supabase_pipeline_worker import _classify_failure_cause
    assert _classify_failure_cause([f'{code} at /agents/chrono_agent: stopped'], 2, []) == reason
    assert _classify_failure_cause([f'{code} at /agents/chrono_agent: stopped'], 1, []) == 'unknown'
    state = pipeline_execution_state_from_row({'job_key': 'atom_outline', 'status': 'error',
        'payload': {'failure_cause': reason}})
    assert state['failureOwner'] == 'story_atom'
    assert state['state'] == 'failed'
    assert state['requiresUserInput'] is False
    assert state['recoveryMode'] == 'system'
    assert state['retryable'] is False
    assert state['action'] == 'none'
    assert code not in state['displayMessage']


def test_require_authoring_gate_completed_job_revision_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr('pipeline.storyatom.readiness.inspect_project', lambda _: SimpleNamespace(outline=SimpleNamespace(complete=True)))
    # With no packages on disk, resolve_presentation_revision uses completed_job_revision
    assert require_authoring_gate(tmp_path, 'outline', completed_job_revision='sha256:completed-worker-stamp') == 'sha256:completed-worker-stamp'

