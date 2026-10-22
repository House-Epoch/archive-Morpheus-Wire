"""Scheduler fault injection uses labelled fixture agents, NOT live LLM evidence.

Native evaluators, manifests, OS locks, graph transactions and subprocess trees
are real. The separate retained live run supplies real cli-route/LLM proof.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from contracts.local_mcp_runtime import ContractError, ProjectStore
from contracts.local_story_atom import LocalStoryAtom
from pipeline.pregraph import Pregraph, evaluate, choose_models, run_lock

MODEL={'provider':'codex','model':'fixture-light','effort':'low','lowestEffort':'low','light':True,'costRank':0,'connected':True}


def test_manifest_retries_transient_windows_sharing_without_losing_prior(tmp_path, monkeypatch):
    from pipeline import pregraph
    target=tmp_path/'manifest.json'
    pregraph.atomic_json(target, {'revision':1})
    replace=os.replace
    calls=[]
    def busy_reader(source, destination):
        calls.append(1)
        if len(calls)<3:
            assert json.loads(target.read_text())=={'revision':1}
            error=PermissionError('test fixture: Windows sharing conflict')
            error.winerror=32
            raise error
        replace(source,destination)
    monkeypatch.setattr(pregraph.os,'replace',busy_reader)
    pregraph.atomic_json(target,{'revision':2})
    assert len(calls)==3
    assert json.loads(target.read_text())=={'revision':2}
    assert not list(tmp_path.glob('.pregraph-*'))


def test_missing_endpoint_rejection_names_exact_repair():
    point = {'id': 'T_0001', 'text': 'Fixture action.', 'answer': {
        'nodes': [{'id': 'location_room', 'type': 'location', 'label': 'Room', 'at': ['T_0001']},
                  {'id': 'action_moves', 'type': 'action', 'label': 'Moves', 'at': ['T_0001']}],
        'edges': [{'from': 'action_moves', 'to': 'character_off_screen', 'relation': 'done_by'}]}}
    with pytest.raises(ContractError, match='character_off_screen.*include a node'):
        evaluate('validate', [point])
    point['answer']['nodes'].append({'id': 'character_off_screen', 'type': 'character', 'label': 'Off screen', 'at': ['T_0001']})
    assert evaluate('validate', [point])['accepted']


def test_pinned_normalization_retains_facts_and_never_invents_other_endpoints():
    raw={'nodes':[{'id':'location_room','type':'location','label':'Room','at':['T_0001']},
                  {'id':'action_Lín_moves','type':'action','label':'Lín moves','at':['T_0001']}],
         'edges':[{'from':'action_Lín_moves','to':'character_off_screen','relation':'done_by'}]}
    normalized=evaluate('normalize',[{'id':'T_0001','answer':raw}])
    assert raw['nodes'][1]['id']=='action_Lín_moves'
    assert normalized['answer']['nodes'][1]['id']=='action_li_n_moves'
    assert normalized['answer']['nodes'][1]['label']=='Lín moves'
    assert len(normalized['changes'])==2
    assert evaluate('validate',[{'id':'T_0001','answer':normalized['answer']}])['accepted']
    raw['edges'][0]['to']='character_invented'
    bad=evaluate('normalize',[{'id':'T_0001','answer':raw}])
    assert not any(n['id']=='character_invented' for n in bad['answer']['nodes'])
    with pytest.raises(ContractError,match='unknown edge endpoint'):
        evaluate('validate',[{'id':'T_0001','answer':bad['answer']}])


def answer(point):
    return {'nodes':[{'id':'location_harbor','type':'location','label':'Harbor','at':[point]}], 'edges':[]}


@pytest.mark.parametrize('receipt',[
    {'processKilled':True,'exitCode':0,'model':'fixture-light','text':'not json'},
    {'processKilled':True,'exitCode':0,'model':'wrong-fixture-model','text':'{}'},
    {'processKilled':False,'exitCode':2,'model':'fixture-light','text':'failed fixture'},
])
def test_invalid_provider_result_retains_raw_receipt(tmp_path,monkeypatch,receipt):
    from pipeline import pregraph
    monkeypatch.setattr(pregraph.cli_route_client,'call',lambda *a,**kw:receipt)
    job=Pregraph(tmp_path,'raw-receipt-fixture')
    with pytest.raises(ContractError) as error:
        job._attempt(MODEL,'fixture prompt',30)
    assert error.value.receipt == receipt


class FixtureAgents(Pregraph):
    """Explicit fixture boundary; instruments actual concurrent scheduler calls."""
    active=0
    peak=0
    guard=threading.Lock()
    fail_points=set()

    def _attempt(self,model,prompt,timeout):
        import re
        with self.guard:
            self.active+=1
            self.peak=max(self.peak,self.active)
            self.started=getattr(self,'started',0)+1
            barrier=getattr(self,'first_wave_barrier',None)
            wait_for_wave=barrier is not None and self.started<=barrier.parties
        try:
            if wait_for_wave:
                barrier.wait(timeout=10)
            time.sleep(.03)
            if 'GRAPH CLEANUP' in prompt:
                result={k:[] for k in ('merges','inside','splits','speakers')}
            else:
                point=re.search(r'SOURCE:\n\[(T_\d+)\]',prompt).group(1)
                if point in self.fail_points:
                    raise RuntimeError('labelled forced fixture-agent failure')
                result=answer(point)
            return {'fixture':True},result
        finally:
            with self.guard:
                self.active-=1


def make(tmp_path,points=13,cap=3,cls=FixtureAgents):
    job=cls(tmp_path,'test-run')
    job.create(' '.join(['harbor']*(25*points)),connected=[MODEL],max_concurrent=cap)
    return job


def test_correction_cohort_requires_changed_code_and_preserves_attempts(tmp_path, monkeypatch):
    from pipeline import pregraph
    class RecordingFixture(FixtureAgents):
        prompts=[]
        def _attempt(self,model,prompt,timeout):
            self.prompts.append(prompt)
            return super()._attempt(model,prompt,timeout)
    job=make(tmp_path,points=2,cls=RecordingFixture)
    job.fail_points={'T_0002'}
    result=job.run()
    accepted=result['points'][0].copy()
    failed=result['points'][1]['attempts']
    assert len(failed)==4
    with pytest.raises(ContractError,match='implementation must change'):
        job.retry_failed('no implementation change')
    monkeypatch.setattr(pregraph,'implementation_hash',lambda:'changed-fixture-implementation')
    job.retry_failed('explicit offline fixture correction')
    job.fail_points=set()
    prior_prompt_count=len(job.prompts)
    repaired=job.run()
    assert repaired['status']=='SATISFIED'
    assert repaired['points'][0]==accepted
    assert repaired['corrections'][0]['priorAttempts'][0]['attempts']==failed
    assert len(repaired['points'][1]['attempts'])==1
    recovery_prompt=next(p for p in job.prompts[prior_prompt_count:] if 'SOURCE:' in p)
    assert failed[-1]['error'] in recovery_prompt
    assert 'All prior rejections' in recovery_prompt


def test_rolling_pool_cap_native_reads_single_write_and_idempotent_resume(tmp_path):
    job=make(tmp_path)
    # Hold the first real scheduler wave open until all three workers enter.
    # A 30ms sleep alone can underfill on a busy host; a broken pool still fails.
    job.first_wave_barrier=threading.Barrier(3)
    result=job.run()
    assert result['status']=='SATISFIED'
    assert job.peak==result['peakActive']==3
    assert all(0<=e['active']<=3 for e in result['events'])
    assert all(p['status']=='accepted' and len(p['attempts'])==1 for p in result['points'])
    store=ProjectStore(tmp_path)
    doc=store.read()
    assert doc['revision']==1 and len(doc['imports'])==1
    assert len(result['alignment']['attempts'])==1
    api=LocalStoryAtom(tmp_path)
    project=result['projectId']
    found=api.call('story_atom_find',{'project_id':project,'query':'Harbor'})
    assert found['total']==1
    window=api.call('story_atom_window',{'project_id':project,'from':'time_point_0001','to':'time_point_0013'})
    assert len(window['time_points'])==13
    assert all(t['location']=='location_harbor' for t in window['time_points'])
    assert job.run()==result
    assert store.read()==doc


def test_initial_plus_three_retries_then_flag_other_points_continue(tmp_path):
    job=make(tmp_path,4)
    job.fail_points={'T_0002'}
    result=job.run()
    failed=result['points'][1]
    assert result['status']=='FLAGGED' and failed['status']=='flagged'
    assert len(failed['attempts'])==4
    assert len({a['idempotencyKey'] for a in failed['attempts']})==1
    assert sum(p['status']=='accepted' for p in result['points'])==3
    assert ProjectStore(tmp_path).read()['revision']==0
    assert job.run()['points'][1]['attempts']==failed['attempts']


def test_workers_cannot_import_or_acquire_scheduler_lock(tmp_path):
    job=make(tmp_path,1)
    store=ProjectStore(tmp_path)
    with run_lock(job.folder/'owner.lock'):
        with pytest.raises((ContractError,OSError)):
            job.run()
    with pytest.raises(ContractError):
        store.import_graph({'contractVersion':'local-mcp/v1','projectId':'x','expectedRevision':0,'sourceRevision':0,
            'idempotencyKey':'worker-attempt','writer':{'kind':'worker','runId':'run','attemptId':'a','leaseId':'none'},'nodes':[],'edges':[]})
    assert store.read()['revision']==0


def test_resume_after_actual_commit_before_manifest_receipt(tmp_path,monkeypatch):
    job=make(tmp_path,2)
    original=ProjectStore.import_graph
    def crash(self,request):
        original(self,request)
        raise RuntimeError('injected crash after real canonical file commit')
    monkeypatch.setattr(ProjectStore,'import_graph',crash)
    with pytest.raises(RuntimeError,match='injected crash'):
        job.run()
    assert ProjectStore(tmp_path).read()['revision']==1
    before=job.read()
    monkeypatch.setattr(ProjectStore,'import_graph',original)
    after=job.run()
    assert after['status']=='SATISFIED'
    assert after['points']==before['points']
    assert len(after['alignment']['attempts'])==1
    assert ProjectStore(tmp_path).read()['revision']==1


def test_abort_preserves_completed_points_and_resume(tmp_path):
    class AbortAfterOne(FixtureAgents):
        def _attempt(self,*args):
            value=super()._attempt(*args)
            self.abort()
            return value
    job=make(tmp_path,4,cap=1,cls=AbortAfterOne)
    result=job.run()
    assert result['status']=='ABORTED'
    assert result['points'][0]['status']=='accepted'
    resumed=FixtureAgents(tmp_path,'test-run').run()
    assert resumed['status']=='SATISFIED'
    assert len(resumed['points'][0]['attempts'])==1


def test_invalid_temporal_ownership_rejected():
    a=answer('T_0001')
    a['nodes'].append({'id':'action_runs','type':'action','label':'runs','at':['T_0001']})
    a['edges']=[{'from':'action_runs','to':'location_harbor','relation':'spoken_by'}]
    with pytest.raises(ContractError,match='endpoint types'):
        evaluate('validate',[{'id':'T_0001','text':'runs','answer':a}])


def test_model_choice_respects_last_selection_and_rejects_disconnected():
    other={**MODEL,'model':'fixture-large','light':False,'costRank':5}
    assert choose_models([MODEL,other],other)==(MODEL,other)
    assert choose_models([MODEL])[1]==MODEL
    with pytest.raises(ContractError):
        choose_models([MODEL],{'provider':'codex','model':'missing'})


def test_merge_keeps_every_temporal_detail_state_and_position():
    points=[]
    for i,name,detail,position in [(1,'alex','black hair','behind the counter'),(2,'alex_smith','bleeding lip','at the door')]:
        tp=f'T_{i:04d}'
        a=answer(tp)
        a['nodes'].append({'id':'character_'+name,'type':'character','label':name,'at':[tp],'details':[detail]})
        a['edges'].append({'from':'character_'+name,'to':'location_harbor','relation':'positioned_at','position':position})
        points.append({'id':tp,'text':name,'answer':a})
    graph=evaluate('canonical',points,answer={'merges':[{'into':'character_alex_smith','members':['character_alex','character_alex_smith'],'evidence':['T_0001','T_0002'],'reason':'fixture explicit same person'}],'inside':[],'splits':[],'speakers':[]})
    character=next(n for n in graph['nodes'] if n['type']=='character')
    assert character['fields']['details']=={'T_0001':['black hair'],'T_0002':['bleeding lip']}
    positioned=[e for e in graph['edges'] if e['relation']=='positioned_at']
    assert {e['position'] for e in positioned}=={'behind the counter','at the door'}
    assert {tuple(e['evidence']) for e in positioned}=={('T_0001',),('T_0002',)}


def test_real_subprocess_pool_is_bounded(tmp_path):
    class ProcessFixture(FixtureAgents):
        def _attempt(self,*args):
            # This child is an explicitly labelled fixture, not a provider response.
            result=subprocess.run([sys.executable,'-c','import time; time.sleep(.1)'],check=True,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            assert result.returncode==0
            return super()._attempt(*args)
    job=make(tmp_path,points=21,cap=10,cls=ProcessFixture)
    result=job.run()
    assert result['peakActive']==10
    assert max(e['active'] for e in result['events'])==10
    assert result['status']=='SATISFIED'


def test_source_copy_matches_frozen_blob():
    import hashlib
    path=Path(__file__).parents[1]/'contracts/pregraph/schema_mode.mjs'
    assert hashlib.sha256(path.read_bytes()).hexdigest()=='5d24f2f6699c22b95f789757d09de44785ebb82cb4717f48ba2c7a6b0187ce37'


def test_positionless_evidence_survives_other_points_position():
    points=[]
    for i in (1,2):
        tp=f'T_{i:04d}'
        a=answer(tp)
        a['nodes'].append({'id':'character_mara','type':'character','label':'Mara','at':[tp]})
        a['edges'].append({'from':'character_mara','to':'location_harbor','relation':'positioned_at',**({'position':'at counter'} if i==1 else {})})
        points.append({'id':tp,'text':'Mara','answer':a})
    graph=evaluate('canonical',points,answer={k:[] for k in ('merges','inside','splits','speakers')})
    assert {t for e in graph['edges'] if e['relation']=='positioned_at' for t in e['evidence']}=={'T_0001','T_0002'}


def test_native_validation_failure_retries_three_times_then_flags(tmp_path,monkeypatch):
    import pipeline.pregraph as runtime
    job=make(tmp_path,1)
    def invalid_native(*args):
        raise ContractError('injected native semantic validation failure')
    monkeypatch.setattr(runtime,'native_snapshot',invalid_native)
    result=job.run()
    assert result['status']=='FLAGGED'
    assert len(result['alignment']['attempts'])==4
    assert all(a['status']=='failed' for a in result['alignment']['attempts'])
    assert ProjectStore(tmp_path).read()['revision']==0


@pytest.mark.skipif(os.name!='nt',reason='Windows Job Object proof')
def test_hard_owner_death_kills_real_descendant_process(tmp_path):
    """Real processes, no provider fixture: OS must kill the whole job on death."""
    pidfile=tmp_path/'descendant.pid'
    code="import subprocess,sys,time,pathlib; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(90)']);pathlib.Path(sys.argv[1]).write_text(str(p.pid));time.sleep(90)"
    owner_code="from pipeline.llm.process_tree import run_owned;import os,sys;run_owned([sys.executable,'-c',sys.argv[1],sys.argv[2]],input='',timeout=90,env=dict(os.environ))"
    owner=subprocess.Popen([sys.executable,'-c',owner_code,code,str(pidfile)],creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            if pidfile.exists():break
            time.sleep(.05)
        assert pidfile.exists()
        child=int(pidfile.read_text())
        owner.kill();owner.wait(timeout=5)
        import ctypes
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.OpenProcess.restype=ctypes.c_void_p
        k.CloseHandle.argtypes=[ctypes.c_void_p]
        k.GetExitCodeProcess.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
        for _ in range(100):
            handle=k.OpenProcess(0x1000,False,child)
            if not handle:break
            status=ctypes.c_ulong()
            k.GetExitCodeProcess(handle,ctypes.byref(status));k.CloseHandle(handle)
            if status.value!=259:break
            time.sleep(.05)
        else:pytest.fail('descendant outlived its owner')
    finally:
        if owner.poll() is None:owner.kill()
