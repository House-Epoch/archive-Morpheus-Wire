"""STRICT's empty DLGX wave must not restart paid upstream authoring."""
from pathlib import Path
import json

import pytest

from pipeline.storyatom.authoring_checkpoint import OUTLINE_WAVES, incomplete_authoring_frontier


@pytest.mark.asyncio
@pytest.mark.parametrize('freedom,absent,failed,expected', [
    ('strict', '3.2', {'3.5'}, ('3.5',)), ('balanced', '3.2', {'3.5'}, None),
    (None, '3.2', {'3.5'}, None), ('strict', '2.5', {'3.5'}, None),
    ('strict', None, {'3.2', '3.5'}, ('3.2', '3.4', '3.5')),
])
async def test_cold_viewer_recovery_accounts_for_disabled_dlgx(monkeypatch, tmp_path, freedom, absent, failed, expected):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.store.db import Store
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    scratch = tmp_path / 'original' / 'test-project'
    scratch.mkdir(parents=True)
    with Store(scratch / 'store.db', 'test-project') as store:
        for wave in OUTLINE_WAVES:
            if wave == absent:
                continue
            sequence = store.begin_authoring_call(run='original', agent='agent_' + wave,
                wave=wave, scope='feature-length', target=None)
            store.finish_authoring_call(sequence, parsed=True, has_more=wave in failed)
    cloud = CloudArtifacts(db, namespace='strict-recovery-test')
    artifact = await cloud.put(project_id='test-project', user_id=db.user,
        content=(scratch / 'store.db').read_bytes(), media_type='application/vnd.sqlite3', role='checkpoint')
    (scratch / 'store.db').unlink()
    scratch.rmdir()
    _, restored_bytes = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact.artifact_id)
    restored = tmp_path / 'replacement' / 'test-project'
    restored.mkdir(parents=True)
    (restored / 'store.db').write_bytes(restored_bytes)
    assert incomplete_authoring_frontier(restored, OUTLINE_WAVES, 'feature-length', freedom=freedom) == expected
    assert (restored / 'store.db').read_bytes() == restored_bytes


def test_strict_disabled_wave_matches_published_sdk(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.policy import resolve_policy
    from storyatom.waves.spec import agents_for

    assert agents_for('3.2', resolve_policy('strict', 'feature-length', project='fixture', run='test')) == []
    assert agents_for('3.2', resolve_policy('balanced', 'feature-length', project='fixture', run='test'))



@pytest.mark.asyncio
@pytest.mark.parametrize('saved,current,expected', [
    ('strict', 'balanced', ('3.5',)),
    ('balanced', 'strict', OUTLINE_WAVES),
])
async def test_cold_resume_uses_intake_policy_despite_changed_onboarding(monkeypatch, tmp_path, saved, current, expected):
    from pipeline.storyatom import adapter
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.store.db import Store

    project = tmp_path / 'project'
    scratch = tmp_path / 'original' / 'test-project'
    scratch.mkdir(parents=True)
    with Store(scratch / 'store.db', 'test-project') as store:
        for wave in OUTLINE_WAVES:
            if wave == '3.2':
                continue
            sequence = store.begin_authoring_call(run='original', agent='agent_' + wave,
                wave=wave, scope='feature-length', target=None)
            store.finish_authoring_call(sequence, parsed=True, has_more=wave == '3.5')
    (scratch / 'status.json').write_text(json.dumps({'project_id': 'test-project',
        'creative_freedom': saved, 'scope': 'feature-length', 'expand_prompt': False}), encoding='utf-8')
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='policy-recovery-test')
    artifacts = {}
    for name in ('store.db', 'status.json'):
        artifacts[name] = await cloud.put(project_id='test-project', user_id=db.user,
            content=(scratch / name).read_bytes(), media_type='application/octet-stream', role='checkpoint')
        (scratch / name).unlink()
    scratch.rmdir()
    restored = project / 'story_atom' / 'test-project'
    (restored / 'source').mkdir(parents=True)
    (restored / 'source' / 'grid.json').write_text('{}', encoding='utf-8')
    original = {}
    for name, artifact in artifacts.items():
        _, original[name] = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact.artifact_id)
        (restored / name).write_bytes(original[name])
    config = {'projectId': 'test-project', 'projectScope': 'film', 'creativeFreedom': current, 'expandPrompt': True}
    monkeypatch.setattr(adapter, 'read_onboarding_config', lambda _: config)
    monkeypatch.setattr(adapter, 'select_intake_files', lambda *a, **k: [])
    monkeypatch.setattr(adapter, 'stage1_complete', lambda *a: False)
    calls = []
    class Engine:
        def run_waves(self, **kwargs):
            calls.append(kwargs)
            return adapter.StoryAtomRunResult(False, 2, kwargs['waves'], restored, 'test-project')
    adapter.run_stage1(project, Engine())
    assert calls[0]['waves'] == expected
    assert all((restored / name).read_bytes() == content for name, content in original.items())
    frontier = json.loads((restored / '.morpheuswire_execution_frontier.json').read_text())
    assert frontier['wavePlan'] == list(OUTLINE_WAVES)


@pytest.mark.parametrize('change', [
    {'creative_freedom': None}, {'creative_freedom': []}, {'scope': None},
    {'scope': 'comic'}, {'expand_prompt': 'false'}, {'project_id': 'another-project'},
])
def test_invalid_checkpoint_policy_stops_before_complete_shortcut_or_execution(tmp_path, monkeypatch, change):
    from pipeline.storyatom import adapter
    project = tmp_path / 'project'
    sandbox = project / 'story_atom' / 'test-project'
    (sandbox / 'source').mkdir(parents=True)
    (sandbox / 'source' / 'grid.json').write_text('{}', encoding='utf-8')
    status = {'project_id': 'test-project', 'creative_freedom': 'strict', 'scope': 'feature-length', 'expand_prompt': False, **change}
    (sandbox / 'status.json').write_text(json.dumps(status), encoding='utf-8')
    monkeypatch.setattr(adapter, 'read_onboarding_config', lambda _: {'projectId': 'test-project', 'projectScope': 'film'})
    with pytest.raises(adapter.StoryAtomStageError, match='CHECKPOINT_POLICY_REPAIR'):
        adapter.run_stage1(project, object())


@pytest.mark.parametrize('raw', [None, '{broken', '[]'])
def test_missing_or_unreadable_checkpoint_policy_fails_closed(tmp_path, raw):
    from pipeline.storyatom import adapter
    if raw is not None:
        (tmp_path / 'status.json').write_text(raw, encoding='utf-8')
    with pytest.raises(adapter.StoryAtomStageError, match='CHECKPOINT_POLICY_REPAIR'):
        adapter._checkpoint_stage1_config(tmp_path, {}, 'feature-length')


@pytest.mark.parametrize('expand,expected', [('absent', False), (True, True)])
def test_checkpoint_expansion_uses_vendor_historical_default_and_saved_opt_in(tmp_path, expand, expected):
    from pipeline.storyatom import adapter
    status = {'project_id': tmp_path.name, 'creative_freedom': 'balanced', 'scope': 'feature-length'}
    if expand != 'absent':
        status['expand_prompt'] = expand
    (tmp_path / 'status.json').write_text(json.dumps(status), encoding='utf-8')
    effective = adapter._checkpoint_stage1_config(tmp_path, {'expandPrompt': not expected}, 'feature-length')
    assert effective['expandPrompt'] is expected
    assert ('0.5' in adapter.stage1_waves_for_config('feature-length', effective)) is expected

def test_checkpoint_policy_failure_has_safe_recovery_without_legacy_flags(tmp_path):
    from pipeline.storyatom import adapter
    from workers.supabase_pipeline_worker import _classify_failure_cause
    from web.sidecar_pipeline_jobs import pipeline_execution_state_from_row
    with pytest.raises(adapter.StoryAtomStageError) as failure:
        adapter._checkpoint_stage1_config(tmp_path, {}, 'feature-length')
    reason = _classify_failure_cause([str(failure.value)], 2, [])
    assert reason == 'storyatom_checkpoint_policy'
    state = pipeline_execution_state_from_row({'job_key': 'atom_outline', 'status': 'error',
        'payload': {'failure_cause': reason}})
    assert state['failureOwner'] == 'story_atom'
    assert state['state'] == 'failed'
    assert state['requiresUserInput'] is False
    assert state['recoveryMode'] == 'system'
    assert state['retryable'] is False
    assert state['action'] == 'none'
    assert 'Restore the original cloud checkpoint settings' in state['displayMessage']
    assert 'existing work is preserved' in state['displayMessage']
