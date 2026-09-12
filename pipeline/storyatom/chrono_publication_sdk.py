"""Credential-free, network-disabled publication of the reviewed saved response."""

SDK = r'''
import hashlib,json,sys
from pathlib import Path
def no_network(event,args):
    if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen'):
        raise RuntimeError('Provider dispatch is prohibited in preserved-response publication')
sys.addaudithook(no_network)
from storyatom.store.db import Store
from storyatom.store.chrono_publication import publish_for_runner,digest
from storyatom.intake.grid import Grid
from storyatom.policy import resolve_policy
from storyatom.agents.roles import default_prompts
from storyatom.waves.runner import WaveRunner
from storyatom.waves.receipt import work_receipt_hash,accepted_semantic_artifact
from storyatom.waves.spec import AGENTS
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.speech_emit import chrono_speech_problems
r=json.load(sys.stdin)
base=Path(r['sandbox_path'])
grid=Grid.from_dict(json.loads((base/'source/grid.json').read_text(encoding='utf-8')))
status=json.loads((base/'status.json').read_text(encoding='utf-8'))
assert status['creative_freedom']=='strict' and status['scope']=='feature-length'
assert status['frame_budget']==24 and not status['expand_prompt']
with Store(base/'store.db',base.name) as s:
    calls=[tuple(row) for row in s._conn.execute('select * from authoring_calls order by sequence')]
    assert len(calls)==74 and digest(calls)==r['history_sha256'], 'Paid history changed'
    call=dict(s._conn.execute('select * from authoring_calls where sequence=74').fetchone())
    assert call['run']=='01a09663-ba9c-7135-8fcc-907db32ab171'
    saved=(base/'agents/wave_3/chrono_agent/main.output.json').read_bytes()
    assert hashlib.sha256(saved).hexdigest()==r['response_sha256']
    assert saved==call['response_text'].encode(), 'Cloud response differs from recorded delivery'
    assert len(s.nodes(prefix='dlg_'))==613 and len(s.nodes(prefix='spk_'))==406
    assert grid.files==['the_orchid_and_the_florist.md'] and len(grid.rows)==1382
    assert all(s.node(n.fields['parent'],scope=None) is not None and max(s.node(n.fields['parent'],scope=None).fields['extent'])<=1382 for n in s.nodes(prefix='spk_'))
    policy=resolve_policy('strict','feature-length',project=s.project,run=call['run'],frame_budget=24,expand_prompt=False)
    runner=WaveRunner(store=s,grid=grid,policy=policy,client_pool=None,prompts=default_prompts())
    spec=AGENTS['chrono_agent']
    payload=runner._payload(spec,None,runner._ask(spec,None))
    receipt=work_receipt_hash(spec=spec,payload=payload,scope='feature-length',target=None)
    assert receipt==call['receipt_hash'], 'Current dependencies differ from saved semantic request'
    if r['mode']=='apply':
        proof=publish_for_runner(runner,sequence=74,response_sha256=r['response_sha256'],
            publication_id=r['publication_id'],authority_proof=r['authority_proof'])
        (base/'graph/project_graph.json').write_text(json.dumps(rehydrate_graph(s),ensure_ascii=False),encoding='utf-8')
    else:
        row=s._conn.execute('select proof from authoring_publications where project=? and sequence=74',(s.project,)).fetchone()
        assert row is not None, 'Publication receipt missing after restore'
        proof=json.loads(row['proof'])
        assert proof['publication_id']==r['publication_id'] and proof['authority']==r['authority_proof']
        assert proof['accepted_artifact']==accepted_semantic_artifact(s,spec,'feature-length')
        assert s.complete_authoring_receipt(agent='chrono_agent',scope='feature-length',target=None,receipt_hash=receipt)
        counts={}
        assert not chrono_speech_problems({'nodes':[n.fields for n in s.nodes(scope='feature-length',prefix='chr_')]},s,scope='feature-length',counts=counts)
        assert len(s.nodes(scope='feature-length',prefix='chr_'))==484 and counts['claimed']==406
    assert calls==[tuple(row) for row in s._conn.execute('select * from authoring_calls order by sequence')]
    assert proof['total_chr']==484 and proof['ownership']['claimed']==406
    assert sum(cid.startswith('chr_') for cid in proof['retired_nodes'])==83
    assert [cid for cid in proof['retired_nodes'] if cid.startswith('lane_')]==['lane_2']
    assert len(s.nodes(scope='feature-length',prefix='lane_'))==1
print(json.dumps(proof))
'''
