import asyncio
import json
import subprocess
import sys

import pytest

from core.vendor_pins import vendors_root
from pipeline.storyatom.identity_repair import checkpoint_sdk


@pytest.fixture
def source_checkpoint(tmp_path):
    (tmp_path/'story').mkdir()
    path = tmp_path / 'story' / 'store.db'
    script = r'''
import json,sys
from pathlib import Path
from storyatom.store.db import Store
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
root=Path(sys.argv[1]).parent
(root/'source').mkdir()
grid=Grid(rows=reflow('"Wait," Mara said. "I will return."','story.md'),files=['story.md'])
(root/'source/grid.json').write_text(json.dumps(grid.to_dict()),encoding='utf-8')
with Store(Path(sys.argv[1]),'story') as s:
 s.write_node(cid='dlg_0001',type='dlg',wave='2.5',authored_by='dialogue_agent',run='paid',fields={'speaker':'cast_mara','mode':'quoted','line':'Wait. I will return.','extent':[1,1]})
 s.write_node(cid='spk_dlg_0001_0001',type='speech_tag',wave='2.5',authored_by='speech_tags',run='paid',fields={'parent':'dlg_0001','text':'Wait. I will return.','chunk_index':1,'chunk_count':1})
 s.write_node(cid='chr_0001',type='chr',wave='3',scope='feature-length',authored_by='chrono_agent',run='paid',fields={'dialogue':['spk_dlg_0001_0001']})
 s.write_edge(from_cid='chr_0001',to_cid='spk_dlg_0001_0001',type='delivers',authored_by='chrono_agent',run='paid')
 c=s.begin_authoring_call(run='paid',agent='dialogue_agent',wave='2.5',scope=None,target='source_1')
 s.finish_authoring_call(c,parsed=True,has_more=False)
'''
    subprocess.run([sys.executable, '-c', script, str(path)], cwd=vendors_root()/'story_atom', check=True)
    return path


def call(path, review=None, **kwargs):
    review = review or dict(cid='dlg_0001', scope=None, version=1,
        before_line='Wait. I will return.', before_extent=[1, 1],
        line='Wait, I will return.', extent=['(r0001c02-r0001c06)', '(r0001c21-r0001c34)'],
        evidence='Restore the two exact quoted segments, excluding the narrator attribution.')
    return asyncio.run(checkpoint_sdk(path, 'story', missing='dialogue_source',
        correct='dialogue_source', label='Mara', dialogue_reviews=[review], **kwargs))


def test_exact_source_recovery_preserves_history_and_invalidates_dependents(source_checkpoint):
    before = call(source_checkpoint)
    after = call(source_checkpoint, apply=True, proposal=before['proposal'], repair_id='reviewed-source')
    nodes = {n['cid']: n for n in after['graph']['nodes']}
    assert nodes['dlg_0001']['fields']['line'] == 'Wait, I will return.'
    assert nodes['dlg_0001']['fields']['speaker'] == 'cast_mara'
    assert nodes['chr_0001']['stale']
    assert nodes['chr_0001']['stale_reason'].startswith('Dialogue source claim restored;')
    assert not nodes['spk_dlg_0001_0001']['stale']
    assert nodes['spk_dlg_0001_0001']['fields']['text'] == 'Wait, I will return.'
    assert before['proposal']['dependency_edges'] == [dict(from_cid='spk_dlg_0001_0001', to_cid='dlg_0001', type='cites')]
    assert after['graph']['unfinished_authoring_calls'] == before['graph']['unfinished_authoring_calls']
    assert all(p['author'] in {'machine:dialogue_source_recovery', 'speech_tags'} for p in after['audit'])


@pytest.mark.parametrize('field,value', [('version', 2), ('line', 'Something invented.')])
def test_invalid_or_changed_source_review_cannot_write(source_checkpoint, field, value):
    before = call(source_checkpoint)
    review = dict(before['proposal']['changes'][0]['review'])
    review[field] = value
    with pytest.raises(ValueError):
        call(source_checkpoint, review, apply=True, proposal=before['proposal'])
    assert call(source_checkpoint)['graph'] == before['graph']


def test_changed_proposal_cannot_apply(source_checkpoint):
    before = call(source_checkpoint)
    proposal = json.loads(json.dumps(before['proposal']))
    proposal['source_grid_digest'] = 'changed'
    with pytest.raises(ValueError, match='Reviewed checkpoint changed'):
        call(source_checkpoint, apply=True, proposal=proposal)
    assert call(source_checkpoint)['graph'] == before['graph']


def test_recovery_frontier_keeps_completed_source_prefix_out_of_plan(source_checkpoint, tmp_path):
    import shutil
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.storyatom.authoring_checkpoint import source_repair_frontier
    from tests.test_ms_cloud_artifacts import StorageDouble
    before = call(source_checkpoint)
    call(source_checkpoint, apply=True, proposal=before['proposal'], repair_id='source-repair')
    replacement = tmp_path/'replacement-worker'/'story'
    db = StorageDouble()
    cloud = CloudArtifacts(db, namespace='source-repair-frontier')
    async def restore_after_discard():
        saved = {}
        origin = source_checkpoint.parent.resolve()
        for file in origin.rglob('*'):
            if file.is_file():
                asset = await cloud.put(project_id='test-project', user_id=db.user,
                    content=file.read_bytes(), media_type='application/octet-stream', role='checkpoint')
                saved[str(file.relative_to(origin))] = asset.artifact_id
        assert origin.is_relative_to(tmp_path.resolve())
        shutil.rmtree(origin)
        assert not origin.exists()
        for name, artifact_id in saved.items():
            _, content = await cloud.read(project_id='test-project', user_id=db.user, artifact_id=artifact_id)
            target = replacement / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    asyncio.run(restore_after_discard())
    assert source_repair_frontier(replacement, ('1','2','2.5','3','3.2'), 'feature-length') == ('3','3.2')
    assert source_repair_frontier(replacement, ('1','2','2.5','3','3.2'), 'comic') is None


def test_only_completed_outline_with_audited_invalidation_is_retryable(source_checkpoint, monkeypatch):
    from types import SimpleNamespace
    from pipeline.storyatom import adapter, graph_handle
    from web.routes.workers import _completed_outline_has_source_repair
    monkeypatch.setattr(adapter, 'read_onboarding_config', lambda _: {})
    monkeypatch.setattr(adapter, 'project_scope', lambda *_: 'feature-length')
    before = call(source_checkpoint)
    graph = SimpleNamespace(ready=True, graph=before['graph'])
    monkeypatch.setattr(graph_handle, 'open_story_atom_graph', lambda _: graph)
    job = {'job_key':'atom_outline', 'status':'complete'}
    assert not _completed_outline_has_source_repair(source_checkpoint.parent, job)
    graph.graph = call(source_checkpoint, apply=True, proposal=before['proposal'], repair_id='source-repair')['graph']
    assert _completed_outline_has_source_repair(source_checkpoint.parent, job)
    assert not _completed_outline_has_source_repair(source_checkpoint.parent, dict(job, job_key='frame_generation'))
    assert not _completed_outline_has_source_repair(source_checkpoint.parent, dict(job, status='running'))
    graph.graph['unfinished_authoring_calls'] = [{'scope':None, 'wave':'2.5', 'status':'incomplete'}]
    assert not _completed_outline_has_source_repair(source_checkpoint.parent, job)
