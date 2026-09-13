"""Offline policy proof: real pinned CLI/WaveRunner, Storage and agent doubles.

No model, provider transport, production Supabase, or full authoring success is
claimed. The semantic dispatch seam is stubbed; policy resolution, recovery
barriers, wave scheduling, status/report persistence and intake are real vendor.
"""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize('saved,current,expected', [
    ('strict', 'balanced', ('3.5',)),
    ('balanced', 'strict', ('1', '2', '2.2', '2.5', '2.7', '3', '3.2', '3.4', '3.5')),
])
async def test_hydrated_policy_reaches_real_vendor_recovery_scheduler(monkeypatch, tmp_path, saved, current, expected):
    vendor = Path(__file__).resolve().parents[1] / 'vendors/story_atom'
    monkeypatch.syspath_prepend(str(vendor))
    from storyatom import cli
    from storyatom.config import load_config
    from storyatom.sandbox.project import SandboxProject
    from storyatom.store.db import Store
    from storyatom.waves.runner import WaveRunner, AgentReport
    from pipeline.storyatom import adapter
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble

    assert Path(cli.__file__).resolve().is_relative_to(vendor.resolve())
    original_root = tmp_path / 'original'
    cfg = replace(load_config(), sandbox_root=original_root,
        prompts_dir=vendor / 'agent_prompts', workspace_root=vendor,
        creative_freedom=current, scope='feature-length',
        openai_api='offline-test', xai_api_key='offline-test', deepseek_api='offline-test',
        xai_base_url='https://example.invalid', deepseek_base_url='https://example.invalid')
    source = tmp_path / 'source.txt'
    source.write_text('Mara switches on the desk lamp.', encoding='utf-8')
    cli.cmd_intake(cfg, SimpleNamespace(files=[source], name='test-project',
        freedom=saved, scope='feature-length', frame_budget=0,
        project_id='test-project', expand_prompt=False))
    original = original_root / 'test-project'
    with Store(original / 'store.db', 'test-project') as store:
        for wave in adapter.STAGE1_WAVES:
            if wave == '3.2':
                continue
            seq = store.begin_authoring_call(run='saved-receipt', agent='fixture_' + wave,
                wave=wave, scope='feature-length', target=None)
            store.finish_authoring_call(seq, parsed=True, has_more=wave == '3.5')
        before = [dict(row) for row in store._conn.execute('SELECT * FROM authoring_calls')]

    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='vendor-test-project')
    refs = {}
    for path in original.rglob('*'):
        if path.is_file():
            refs[path.relative_to(original)] = await cloud.put(project_id='test-project', user_id=db.user,
                content=path.read_bytes(), media_type='application/octet-stream', role='checkpoint')
    assert original_root.resolve().is_relative_to(tmp_path.resolve())
    shutil.rmtree(original_root)  # Disposable test scratch only; cloud double now owns fixture bytes.
    project = tmp_path / 'replacement'
    restored = project / 'story_atom' / 'test-project'
    for relative, ref in refs.items():
        _, content = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=ref.artifact_id)
        destination = restored / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    cfg = replace(cfg, sandbox_root=restored.parent)
    seen = []
    events = []
    async def semantic_dispatch_double(self, spec, *, primer=None):
        seen.append((spec.name, self.policy.freedom.tier, self.policy.scope.name, self.resume_incomplete))
        return AgentReport(agent=spec.name, wave=spec.wave)
    monkeypatch.setattr(WaveRunner, 'run_agent', semantic_dispatch_double)
    # Guard against a future runner bypassing the explicitly mocked seam.
    import storyatom.llm.client as provider
    class NoTransport:
        def __init__(self, config, **kwargs):
            self.config = config
        def for_agent(self, spec):
            pytest.fail('Offline proof must never open a provider transport')
        def for_model(self, model):
            pytest.fail('Offline proof must never open a provider transport')
        async def aclose(self):
            pass
    monkeypatch.setattr(provider, 'ClientPool', NoTransport)
    monkeypatch.setattr(adapter, 'read_onboarding_config', lambda _: {
        'projectId': 'test-project', 'projectScope': 'film',
        'creativeFreedom': current, 'expandPrompt': True})
    monkeypatch.setattr(adapter, 'select_intake_files', lambda *a, **k: [])
    monkeypatch.setattr(adapter, 'stage1_complete', lambda *a: False)
    class VendorBoundaryEngine:
        def run_waves(self, **kwargs):
            assert kwargs['waves'] == expected
            report = asyncio.run(cli.run_waves(cfg, SandboxProject.open(cfg.sandbox_root, 'test-project'),
                waves=list(kwargs['waves']), gate_waves=('3.5',), resume_incomplete=True,
                on_event=events.append))
            assert [wave.wave for wave in report.waves] == list(expected)
            # Stop at the adapter boundary: mocked semantics cannot prove a package.
            return adapter.StoryAtomRunResult(False, 2, kwargs['waves'], restored, 'test-project')
    await asyncio.to_thread(adapter.run_stage1, project, VendorBoundaryEngine())
    assert seen and all(item[1:] == (saved, 'feature-length', True) for item in seen)
    dispatched = [item[0] for item in seen]
    assert ('dlgx_agent' in dispatched) is (saved == 'balanced')
    assert [event['wave'] for event in events if event['event'] == 'wave.start'] == list(expected)
    with Store(restored / 'store.db', 'test-project') as store:
        assert [dict(row) for row in store._conn.execute('SELECT * FROM authoring_calls')] == before
    status = json.loads((restored / 'status.json').read_text(encoding='utf-8'))
    assert status['creative_freedom'] == saved


def test_missing_policy_explains_safe_recovery(tmp_path):
    from pipeline.storyatom.adapter import _checkpoint_stage1_config, StoryAtomStageError
    from workers.supabase_pipeline_worker import _classify_failure_cause
    from web.sidecar_pipeline_jobs import pipeline_execution_state_from_row
    with pytest.raises(StoryAtomStageError, match='restore its cloud checkpoint') as failure:
        _checkpoint_stage1_config(tmp_path, {'creativeFreedom': 'balanced'}, 'feature-length')
    # Same exit code as pipeline.storyatom.cli for StoryAtomError; project rows
    # from older workers may omit the explicit recovery flags entirely.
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
