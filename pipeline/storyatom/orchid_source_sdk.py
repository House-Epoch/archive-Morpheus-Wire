"""Provider-free SDK program for the reviewed Orchid source reconciliation."""

SDK = r'''
import hashlib,json,sys
from pathlib import Path
from storyatom.store.db import Store
from storyatom.store.stale import mark_stale
from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.waves.chrono_contract import estimate_chrono_output, previous_chrono_response
from storyatom.intake.grid import Grid

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

r=json.load(sys.stdin)
base=Path(r['sandbox_path'])
grid=Grid.from_dict(json.loads((base/'source/grid.json').read_text(encoding='utf-8')))
keep={f'dlg_{i}' for i in range(8081,8091)}
with Store(base/'store.db',base.name) as s:
    calls=[tuple(row) for row in s._conn.execute('select * from authoring_calls order by sequence')]
    assert len(calls)==73, 'Reviewed authoring history changed'
    original={n.cid:n.fields for n in s.nodes(prefix='dlg_') if max(n.fields['extent'])<=1382 and n.cid not in keep}
    assert len(original)==603, 'Canonical Dialogue registry changed'
    before={'calls_sha256':digest(calls),'canonical_dialogue_sha256':digest(original)}
    audit=[]
    if r['mode']=='apply':
        assert len(s.nodes(prefix='dlg_'))==1229 and len(s.nodes(prefix='spk_'))==803
        assert grid.files==['the_orchid_and_the_florist.md','pitch.md'] and len(grid.rows)==2770 and not grid.assets
        for i in range(1382):
            a,b=grid.rows[i],grid.rows[i+1388]
            assert a.r==i+1 and b.r==a.r+1388 and a.text==b.text and a.indent==b.indent
            assert a.file=='the_orchid_and_the_florist.md' and b.file=='pitch.md'
        retire=[n for n in s.nodes(prefix='dlg_') if min(n.fields['extent'])>=1383 and n.cid not in keep]
        assert len(retire)==616
        retired={n.cid for n in retire}
        for n in retire:
            wrapper=max(n.fields['extent'])<=1388
            proof={'format':'storyatom.source_alias_retirement/v1','cid':n.cid,
                   'canonical_source_sha256':r['source_sha256'],
                   'reason':'derived_wrapper' if wrapper else 'duplicate_source_alias',
                   'before_extent':n.fields['extent'],
                   'canonical_extent':None if wrapper else [v-1388 for v in n.fields['extent']]}
            mark_stale(s,n.cid,scope=None,reason='Dialogue source claim restored; derived source alias retired',run=r['repair_id'])
            s.retire_source_dialogue(n.cid,expected_fields=n.fields,authority_proof=proof,run=r['repair_id'])
            audit.append(proof)
        removed=[]
        for n in s.nodes(prefix='spk_'):
            if s.node(n.fields['parent'],scope=None) is None:
                assert n.fields['parent'] in retired
                s.retire_speech_tag(n.cid,run=r['repair_id']); removed.append(n.cid)
        assert len(removed)==397
        for cid in sorted(keep):
            n=s.node(cid,scope=None); old=n.fields['extent']; new=[v-1388 for v in old]
            assert 401<=min(new)<=max(new)<=408 and not n.locked
            mark_stale(s,cid,scope=None,reason='Dialogue source claim restored; canonical source alias reconciled',run=r['repair_id'])
            s.patch_field(cid,'extent',new,author='machine:source_authority_recovery',run=r['repair_id'],scope=None)
            audit.append({'cid':cid,'before_extent':old,'canonical_extent':new,'line':n.fields['line']})
        assemble_speech_tags(s,run=r['repair_id'])
        grid.rows=grid.rows[:1382]; grid.files=['the_orchid_and_the_florist.md']
        (base/'source/grid.json').write_text(json.dumps(grid.to_dict(),ensure_ascii=False),encoding='utf-8')
        (base/'source/grid.txt').write_text(grid.render(),encoding='utf-8')
    speech=s.nodes(prefix='spk_')
    if r['mode'] in ('apply','verify'):
        assert len(s.nodes(prefix='dlg_'))==613 and len(speech)==406
        assert grid.files==['the_orchid_and_the_florist.md'] and len(grid.rows)==1382
        assert all(s.node(n.fields['parent'],scope=None) is not None for n in speech)
        assert all(max(s.node(n.fields['parent'],scope=None).fields['extent'])<=1382 for n in speech)
        assert all(s.node(cid,scope=None).fields==fields for cid,fields in original.items())
        assert calls==[tuple(row) for row in s._conn.execute('select * from authoring_calls order by sequence')]
        if r.get('expected'): assert before==r['expected'], 'Historical semantic authority changed after cloud restore'
    result={'history':before,'authoring_calls':len(calls),'canonical_dialogue_preserved':len(original),
            'dialogue_records':len(s.nodes(prefix='dlg_')),'active_speech':len(speech),
            'orphan_speech':sum(s.node(n.fields['parent'],scope=None) is None for n in speech),
            'derived_source_speech':sum(max(n.fields.get('extent') or [0])>1382 for n in speech),
            'capacity':estimate_chrono_output(len(speech),128000,previous_chrono_response(s,'feature-length')),
            'audit':audit}
    if r['mode']=='apply':
        (base/'graph/project_graph.json').write_text(json.dumps(rehydrate_graph(s),ensure_ascii=False),encoding='utf-8')
print(json.dumps(result))
'''
