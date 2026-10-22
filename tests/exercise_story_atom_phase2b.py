"""Retain real local file receipts for every Phase 2b core operation.

The narrative is explicitly a disposable test fixture, never provider output.
Run from the repository root: python -m tests.exercise_story_atom_phase2b
or python tests/exercise_story_atom_phase2b.py.
"""
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from contracts.local_story_atom import LocalStoryAtom
from contracts.local_story_core import CORE, state_of


def main():
    evidence=Path('docs/local-rebuild/evidence/phase2b')
    root=Path('D:/Luna Portal/Tools/state/NK-Onyx')/('phase2b-test-project-'+uuid4().hex[:10])
    root.mkdir()
    service=LocalStoryAtom(root); receipts=[]

    def call(op,**args):
        nonlocal service
        service=LocalStoryAtom(root)
        result=service.call(op,args)
        canonical=service.store.graph_path.read_bytes()
        receipts.append({'operation':op,'arguments':args,'revision':result['revision'],
                         'graphSha256':hashlib.sha256(canonical).hexdigest(),
                         'result':{k:v for k,v in result.items() if k not in {'forms','next','content','text','flag_form','instructions'}}})
        return result

    start=call('story_atom_start',name='Phase2b disposable fixture',text='Mara holds a brass key.',expectedRevision=0)
    pid=start['project_id']; tp='time_point_0001'
    def write(op,**a): return call(op,project_id=pid,expectedRevision=service.store.read()['revision'],**a)
    job=start['next']
    while not job['done']:
        next_read=call('story_atom_next',project_id=pid)
        assert next_read['job']==job['job']
        forms={}
        if job['stage']=='extract': forms={'characters':[{'name':'Mara','time_points':[tp]}]}
        if job['stage']=='cleanup':
            forms={'time':[{'name':'Now','time_points':[tp]}], 'story_time':[{'name':'Now','time_points':[tp],'born_from':['time_now']}], 'events':[{'name':'Arrival','time_points':[tp],'born_from':['story_time_now']}], 'characters':[{'node':'character_mara','expected_version':1,'born_from':['event_arrival']}]}
        result=write('story_atom_submit',job=job['job'],leaseId=next_read['leaseId'],forms=forms)
        assert result['accepted'] and not result['rejected'] and not result['rejected_kinds']
        job=result['next']
    assert job['done']
    changed=write('story_atom_change',forms={'state':[{'of_node':'character_mara','differences':'Wet hair','time_points':[tp],'confidence':1}]})
    assert changed['written']==1
    for op,args in [('story_atom_run',{'run':start['run']}),('story_atom_find',{'project_id':pid,'query':'Mara'}),('story_atom_node',{'project_id':pid,'node':'character_mara'}),('story_atom_window',{'project_id':pid,'from':tp,'to':tp}),('story_atom_source',{'project_id':pid,'time_points':[tp]}),('story_atom_projects',{'action':'open','project_id':pid}),('story_atom_skill',{}),('get_skill',{'offset':0,'limit':120}),('list_projects',{}),('list_documents',{'project_id':pid}),('open_project',{'project_id':pid}),('get_project_state',{'project_id':pid})]:
        result=call(op,**args); assert result
    ws=write('story_atom_workspace',action='create',name='Film',output='film')
    changed=write('story_atom_change',forms={'characters':[{'node':'character_mara','expected_version':2,'description':'The base changes.'}]})
    assert changed['written']==1
    rebase=call('story_atom_rebase',project_id=pid,workspace_id=ws['id'])
    assert rebase['changed'][0]['node']=='character_mara'
    flags=call('story_atom_flags',project_id=pid); assert flags['open']
    added=write('story_atom_add_source',text='Mara leaves.'); assert added['next']['stage']=='extract'
    seen={r['operation'] for r in receipts}; assert seen==CORE,(CORE-seen)
    reopened=LocalStoryAtom(root); assert reopened.store.read()==service.store.read()
    exported=reopened.call('graph_export',{})
    (evidence/'local-project-export.json').write_text(json.dumps(exported,indent=2)+'\n')
    report={'fixture':'Disposable narrative test input; no provider or agent generation', 'projectPath':str(root),'projectId':pid,'sourceCommit':'7daa83ce17c476923e1b1dbf39bd0765e1af859b','operationCount':len(seen),'operations':sorted(seen),'receipts':receipts,'canonicalPath':str(reopened.store.graph_path),'revision':exported['revision']}
    (evidence/'operation-results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in {'receipts','operations'}}))


if __name__=='__main__': main()
