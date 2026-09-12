"""Cloud checkpoint reconciliation keeps accepted Dialogue and paid receipts."""
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_speech_reconciliation_survives_two_cloud_restores_without_dialogue_repurchase(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.intake.grid import Grid
    from storyatom.intake.normalize import reflow
    from storyatom.policy import resolve_policy
    from storyatom.llm.client import LlmResult, RetryPolicy
    from storyatom.agents.roles import PromptSet
    from storyatom.package.speech_tags import assemble_speech_tags
    from storyatom.waves.runner import WaveRunner
    from storyatom.waves.receipt import accepted_semantic_artifact
    from storyatom.waves.spec import AGENTS
    from pipeline.production.artifacts import CloudArtifacts
    from tests.test_ms_cloud_artifacts import StorageDouble

    source = 'Wait here.\nThe porter said that the gate was shut.'
    grid = Grid(rows=reflow(source, 'source.txt'), files=['source.txt'])
    policy = resolve_policy('strict', 'feature-length', project='test-project', run='paid')
    # Resolve from the actual imported package, including installed-pin CI runs.
    import storyatom
    prompts = PromptSet(Path(storyatom.__file__).resolve().parents[1] / 'agent_prompts')
    payload = {'nodes':[
        {'cid':'dlg_0001','line':'Wait here.','speaker':'cast_porter','mode':'quoted','extent':[1,1]},
        {'cid':'dlg_0002','line':'The porter said that the gate was shut.','speaker':'cast_porter','mode':'indirect','extent':[2,2]},
    ],'edges':[],'coverage':{'last_row_examined':len(grid.rows),'source_last_row':len(grid.rows),'silent':[]}}
    purchases = []
    class Provider:
        async def chat_json(self, system, user, **kwargs):
            assert not purchases, 'Accepted Dialogue was repurchased'
            purchases.append(user)
            return LlmResult(content=json.dumps(payload), model='gpt-5.6-sol', finish_reason='stop',
                input_tokens=1000, output_tokens=100, provider='openai', usage_raw={})
    pool = SimpleNamespace(config=SimpleNamespace(max_concurrency=1, gate_waves=()),
        retry=RetryPolicy(attempts=1), for_model=lambda _:Provider())
    old = tmp_path/'old-worker'/'test-project'
    (old/'source').mkdir(parents=True)
    (old/'source/grid.json').write_text(json.dumps(grid.to_dict()), encoding='utf-8')
    with Store(old/'store.db','test-project') as store:
        store.write_node(cid='cast_porter',type='cast',wave='2',authored_by='cast_agent',run='historical',fields={'name':'Porter'})
        for cid,line in [('dlg_0001',' '.join('word'+str(i) for i in range(20))),('dlg_0002','The gate is shut.')]:
            store.write_node(cid=cid,type='dlg',wave='2.5',authored_by='dialogue_agent',run='historical',fields={'line':line,'speaker':'cast_porter','mode':'quoted'})
        assemble_speech_tags(store,run='historical')
        # The historical defect: accepted extraction replaced parents before old
        # mechanical children were reconciled. Keep that checkpoint for restore.
        runner=WaveRunner(store=store,grid=grid,policy=policy,client_pool=pool,prompts=prompts)
        result=await runner.run_agent(AGENTS['dialogue_agent'])
        assert not result.calls[0].blocking_problems
        assert len(store.nodes(prefix='spk_')) == 3
        accepted=accepted_semantic_artifact(store,AGENTS['dialogue_agent'],None)
        paid=store._conn.execute('select response_text from authoring_calls').fetchone()[0]

    db=StorageDouble()
    cloud=CloudArtifacts(db,namespace='speech-reconciliation')
    async def transfer_and_discard(origin, destination):
        assets={}
        for file in origin.rglob('*'):
            if file.is_file():
                record=await cloud.put(project_id='test-project',user_id=db.user,content=file.read_bytes(),
                    media_type='application/octet-stream',role='checkpoint')
                assets[str(file.relative_to(origin))]=record.artifact_id
        shutil.rmtree(origin)
        assert not origin.exists()
        for name,artifact in assets.items():
            _,content=await cloud.read(project_id='test-project',user_id=db.user,artifact_id=artifact)
            target=destination/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content)

    current=old
    for index in range(2):
        fresh=tmp_path/f'replacement-{index}'/'test-project'
        await transfer_and_discard(current,fresh)
        restored_grid=Grid.from_dict(json.loads((fresh/'source/grid.json').read_text()))
        with Store(fresh/'store.db','test-project') as store:
            runner=WaveRunner(store=store,grid=restored_grid,policy=policy,client_pool=pool,prompts=prompts)
            result=await runner.run_agent(AGENTS['dialogue_agent'])
            assert result.calls[0].usage['finish_reason']=='receipt_reuse'
            change=assemble_speech_tags(store,run=f'recovery-{index}')
            assert len(change['nodes_retired']) == (2 if index == 0 else 0)
            assert len(store.nodes(prefix='spk_')) == 1
            assert store.nodes(prefix='spk_')[0].fields['text']=='Wait here.'
            assert accepted_semantic_artifact(store,AGENTS['dialogue_agent'],None)==accepted
            assert store._conn.execute('select response_text from authoring_calls').fetchone()[0]==paid
            assert store._conn.execute('select count(*) from authoring_calls').fetchone()[0]==1
            assert store._conn.execute("select count(*) from nodes where cid='spk_dlg_0002_0001' and is_current=0").fetchone()[0]==1
        current=fresh
    assert len(purchases)==1
