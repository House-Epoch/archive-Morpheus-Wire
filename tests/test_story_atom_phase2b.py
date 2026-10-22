"""Real local-project exercises; all narrative/media inputs here are test fixtures.

No provider data or agent output is simulated. Forms execute the pinned engine
and reopen its real canonical project file after each operation.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from contracts.local_mcp_runtime import ContractError
from contracts.local_story_atom import LocalStoryAtom
from contracts.local_story_core import CORE, state_of, schema_for

TP = 'time_point_0001'


class Project:
    def __init__(self, root, words=30):
        self.root = root
        self.service = LocalStoryAtom(root)
        self.start = self.service.call('story_atom_start', {
            'name':'Parity fixture', 'text':' '.join(['Mara holds a key.'] * words), 'expectedRevision':0})
        self.id = self.start['project_id']

    def call(self, operation, **args):
        self.service = LocalStoryAtom(self.root)
        return self.service.call(operation, {'project_id':self.id, **args})

    def write(self, operation, **args):
        return self.call(operation, expectedRevision=self.service.store.read()['revision'], **args)

    def change(self, **forms):
        return self.write('story_atom_change', forms=forms)

    def next(self):
        return self.call('story_atom_next')

    def submit(self, job, forms):
        return self.call('story_atom_submit', job=job['job'], leaseId=job['leaseId'], expectedRevision=job['revision'], forms=forms)

    def tables(self):
        return state_of(LocalStoryAtom(self.root).store.read())['tables']


def test_stage_loop_source_windows_and_restart_continuations(tmp_path):
    p = Project(tmp_path, words=7)  # 28 words => two exact 25-word windows.
    assert p.start['done'] is False and p.start['graph_done'] is False
    assert p.start['ingestion']['done'] is True
    run = p.service.call('story_atom_run', {'run':p.start['run']})
    assert run['result']['time_points'] == 2 and run['completion_scope'] == 'ingestion'
    j = p.start['next']
    assert j['leaseId'] and j['revision'] == p.start['revision']
    seen = []
    while not j['done']:
        seen.append(j['stage'])
        again = p.next()
        assert again['job'] == j['job'] and again['leaseId'] == j['leaseId']
        assert again['revision'] == j['revision']
        forms = {'characters':[{'name':'Mara','time_points':[TP]}]} if len(seen) == 1 else {}
        if j['stage']=='cleanup':
            forms={'time':[{'name':'Now','time_points':[TP]}], 'story_time':[{'name':'Now','time_points':[TP],'born_from':['time_now']}], 'events':[{'name':'Arrival','time_points':[TP],'born_from':['story_time_now']}], 'characters':[{'node':'character_mara','expected_version':1,'born_from':['event_arrival']}]}
        reply = p.submit(j, forms)
        assert reply['accepted'] and not reply['rejected']
        j = reply['next']
    assert seen == ['extract','extract','cleanup','l5_pass','living_stage']
    assert j['graph_done'] and j['stage'] == 'satisfied'
    assert p.call('story_atom_node', node='character_mara')['node']['version'] == 2
    assert p.call('story_atom_find', query='Mara', kind='characters', level=4)['total'] == 1
    source = p.call('story_atom_source', time_points=['time_point_0002', TP])['source']
    assert [len(s['text'].split()) for s in source] == [25,3]
    window = p.call('story_atom_window', **{'from':TP, 'to':'time_point_0002'})
    assert len(window['time_points']) == 2 and 'character_mara' in {n['node'] for n in window['nodes']}
    add = p.write('story_atom_add_source', text='Another moment.')
    assert add['next']['stage'] == 'extract' and add['next']['leaseId']
    j = add['next']; extension = []
    while not j['done']:
        extension.append(j['stage']); j=p.submit(j,{})['next']
    assert extension == ['extract','cleanup','l5_pass','rehydrate']
    assert len(p.tables()['sa_sources']) == 2


def test_semantic_batch_cas_idempotency_removal_and_deferred_reread(tmp_path):
    p=Project(tmp_path,1)
    assert p.change(characters=[{'name':'Mara','time_points':[TP]}], props=[{'name':'Key','time_points':[TP]}])['written']==2
    fact={'node':'prop_key','expected_version':1,'relation':'held_by','target':'character_mara','time_points':[TP]}
    r=p.change(semantic_relation=[fact,fact]); assert r['written']==2 and not r['rejected']
    n=p.call('story_atom_node',node='prop_key'); assert n['node']['version']==2 and len(n['semantic_relations'])==1
    p.change(semantic_relation=[{**fact,'expected_version':2}])
    assert p.call('story_atom_node',node='prop_key')['node']['version']==2
    stale=p.change(semantic_relation=[fact]); assert stale['rejected'][0]['problems'][0]['kind']=='write_conflict'
    mixed=p.change(props=[{'node':'prop_key','expected_version':2,'description':'A small key'}],semantic_relation=[{**fact,'expected_version':3}])
    assert mixed['written']==1 and mixed['rejected'][0]['problems'][0]['code']=='semantic_source_update_requires_reread'
    assert mixed['next_action']['read_before_write'][0]['arguments']['node']=='prop_key'
    p.change(semantic_relation=[{**fact,'expected_version':3,'operation':'remove'}])
    n=p.call('story_atom_node',node='prop_key'); assert n['semantic_relations']==[] and n['versions']==4


@pytest.mark.parametrize('bad', [
    {'relation':'invented'}, {'target':'character_absent'}, {'time_points':['time_point_9999']},
    {'position':'left'}, {'expected_version':0}, {'unexpected':'field'},
])
def test_semantic_rejections_are_durable_flags(tmp_path,bad):
    p=Project(tmp_path,1); p.change(characters=[{'name':'Mara','time_points':[TP]}],props=[{'name':'Key','time_points':[TP]}])
    r=p.change(semantic_relation=[{'node':'prop_key','expected_version':1,'relation':'held_by','target':'character_mara','time_points':[TP],**bad}])
    assert r['written']==0 and r['rejected']
    assert p.call('story_atom_node',node='prop_key')['node']['version']==1
    assert any('invalid_form'==f['kind'] for f in p.call('story_atom_flags')['open'])


def test_retirement_blocks_incoming_references_preserves_history_and_reserves_id(tmp_path):
    p=Project(tmp_path,1); p.change(characters=[{'name':'Mara','time_points':[TP]}],props=[{'name':'Key','time_points':[TP],'owner':'character_mara'}])
    retire={'node':'character_mara','expected_version':1,'reason':'Mistaken identity','time_points':[TP]}
    assert p.change(node_retire=[retire])['rejected']
    p.change(props=[{'node':'prop_key','expected_version':1,'owner':None}])
    p.change(time_point=[{'time_point':TP,'cast':['character_mara']}])
    assert p.change(node_retire=[retire])['rejected']
    p.change(time_point=[{'time_point':TP,'cast':[]}])
    assert p.change(node_retire=[retire])['written']==1
    assert p.call('story_atom_find',kind='characters')['total']==0
    n=p.call('story_atom_node',node='character_mara')
    assert n['node']['retired'] and n['versions']==2
    p.change(characters=[{'name':'Mara','time_points':[TP]}])
    assert p.call('story_atom_find',kind='characters')['nodes'][0]['node']=='character_mara_2'


def test_states_stale_propagation_workspace_and_rebase_preview(tmp_path):
    p=Project(tmp_path,7); p.change(characters=[{'name':'Mara','time_points':[TP]}])
    r=p.change(state=[{'of_node':'character_mara','differences':'Wet hair','time_points':[TP],'confidence':0.8}])
    assert r['written']==1
    state='state_character_mara_1'
    assert p.call('story_atom_node',node=state)['born_from'][0]['node']=='character_mara'
    assert p.change(state=[{'of_node':state,'differences':'Invalid nested state','time_points':[TP]}])['rejected']
    form=p.call('story_atom_workspace',action='form')
    assert form['fields']['time_points']['options']==[TP,'time_point_0002']
    w=p.write('story_atom_workspace',action='create',name='Film',output='film')
    wid=w['id']
    p.write('story_atom_workspace',action='reorder',workspace_id=wid,time_points=['time_point_0002',TP])
    p.write('story_atom_workspace',action='select',workspace_id=wid)
    p.change(media_style=[{'name':'Ink','time_points':[TP]}])
    p.write('story_atom_workspace',action='style',workspace_id=wid,media_style='media_style_ink')
    p.change(characters=[{'node':'character_mara','expected_version':1,'description':'Changed base'}])
    assert p.call('story_atom_node',node=state)['node']['stale']
    preview=p.call('story_atom_rebase',workspace_id=wid)
    assert preview['changed'][0]['node']=='character_mara' and preview['changed'][0]['version']==2
    p.write('story_atom_rebase',workspace_id=wid,rebase=[{'node':'character_mara','choice':'keep_old'}])
    w=p.call('story_atom_workspace',action='read',workspace_id=wid)
    assert w['time_points']==['time_point_0002',TP] and w['press_drafts']['rebase']['choices'][0]['choice']=='keep_old'
    assert p.call('story_atom_node',node='character_mara')['node']['version']==2  # Draft never executes paid rebase.
    assert p.call('story_atom_window',**{'from':TP,'to':'time_point_0002'})['time_points'][0]['time_point']==TP
    p.write('story_atom_workspace',action='delete',workspace_id=wid)
    assert p.call('story_atom_workspace',action='list')['workspaces']==[]
    assert p.call('story_atom_node',node=state)['node']['stale']


def test_dag_pending_resolution_cycle_timepoint_and_living_gate(tmp_path):
    p=Project(tmp_path,1)
    p.change(characters=[{'name':'Mara','time_points':[TP],'born_from':['event_arrival']}])
    assert p.call('story_atom_node',node='character_mara')['born_from'][0]['status']=='pending'
    assert p.change(time=[{'name':'Now','time_points':[TP]}],story_time=[{'name':'Now','time_points':[TP],'born_from':['time_now']}],events=[{'name':'Arrival','time_points':[TP],'born_from':['story_time_now']}])['written']==3
    assert p.call('story_atom_node',node='character_mara')['born_from'][0]['status']=='resolved'
    assert p.change(characters=[{'node':'character_mara','expected_version':1,'born_from':['character_mara']}])['rejected']
    assert p.change(characters=[{'node':'character_mara','expected_version':1,'born_from':[TP]}])['rejected']
    assert p.change(props=[{'name':'No source'}])['rejected']
    # Clear parent with explicit [] replaces the canonical edge set.
    p.change(characters=[{'node':'character_mara','expected_version':1,'born_from':[]}])
    assert p.call('story_atom_node',node='character_mara')['born_from']==[]
    j=p.next()
    while j.get('job'):
        j=p.submit(j,{})['next']
    assert j['stage']=='repair' and not j['done']
    assert any(x['kind']=='missing_born_from' for x in j['validation']['problems'])
    p.change(characters=[{'node':'character_mara','expected_version':2,'born_from':['event_arrival']}])
    assert p.next()['done']


def test_local_project_create_list_open_empty_source_and_scope(tmp_path):
    s=LocalStoryAtom(tmp_path)
    created=s.call('story_atom_projects',{'action':'create','name':'Empty','expectedRevision':0})
    pid=created['project_id']
    assert s.call('story_atom_projects',{'action':'list'})['projects'][0]['project_id']==pid
    assert s.call('story_atom_projects',{'action':'open','project_id':pid})['nodes']==0
    assert s.call('story_atom_next',{'project_id':pid})['stage']=='waiting_for_source'
    with pytest.raises(ContractError,match='project ID'):
        s.call('story_atom_find',{'project_id':'project_other'})
    assert 'STORY ATOM' in s.call('story_atom_skill',{})['content'].upper()


def test_revision_job_lease_and_external_writer_rejection(tmp_path):
    p=Project(tmp_path,1); j=p.start['next']; before=p.service.store.read()
    for args, error in [({'leaseId':'wrong'},'lease'),({'expectedRevision':0},'stale graph revision')]:
        with pytest.raises(ContractError,match=error):
            p.call('story_atom_submit',job=j['job'],forms={},**{'leaseId':j['leaseId'],'expectedRevision':j['revision'],**args})
        assert p.service.store.read()==before
    with pytest.raises(ContractError,match='expectedRevision'):
        p.call('story_atom_change',forms={})
    p.change(characters=[{'name':'Mara','time_points':[TP]}])
    with pytest.raises(ContractError,match='stale workflow'):
        p.write('story_atom_submit',job=j['job'],leaseId=j['leaseId'],forms={})
    j=p.next(); assert j['leaseId']!=p.start['next']['leaseId']
    p.service.store.grant_lease('external','other',j['revision'])
    with pytest.raises(ContractError,match='single-writer'):
        p.submit(j,{})
    p.service.store.release_lease('external')
    assert p.submit(j,{})['accepted']


def test_two_process_writers_first_revision_wins(tmp_path):
    p=Project(tmp_path,1); revision=p.service.store.read()['revision']
    script='import json,sys; from pathlib import Path; from contracts.local_story_atom import LocalStoryAtom; s=LocalStoryAtom(Path(sys.argv[1])); print(json.dumps(s.call("story_atom_change",json.loads(sys.argv[2]))))'
    def write(name):
        args={'project_id':p.id,'expectedRevision':revision,'forms':{'characters':[{'name':name,'time_points':[TP]}]}}
        return subprocess.run([sys.executable,'-c',script,str(tmp_path),json.dumps(args)],capture_output=True,text=True)
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(write,['Mara','Ivo']))
    assert sorted(r.returncode for r in results)==[0,1]
    assert 'stale graph revision' in next(r.stderr for r in results if r.returncode)
    assert p.call('story_atom_find',kind='characters')['total']==1


def test_native_bulk_export_import_reopen(tmp_path):
    left=tmp_path/'left'; right=tmp_path/'right'; left.mkdir(); right.mkdir()
    p=Project(left,1); p.change(characters=[{'name':'Mara','time_points':[TP]}])
    graph=p.service.call('graph_export',{})
    s=LocalStoryAtom(right); s.store.grant_lease('bulk-lease','bulk-run',0)
    s.call('graph_import',{'contractVersion':'local-mcp/v1','projectId':p.id,'expectedRevision':0,'sourceRevision':0,'idempotencyKey':'native-bulk-001','writer':{'kind':'coordinator','runId':'bulk-run','attemptId':'a','leaseId':'bulk-lease'},'nodes':graph['nodes'],'edges':graph['edges']})
    s=LocalStoryAtom(right)
    assert state_of(s.store.read())==state_of(graph)
    assert s.call('story_atom_node',{'project_id':p.id,'node':'character_mara'})['node']['version']==1
    j=s.call('story_atom_next',{'project_id':p.id})
    assert s.call('story_atom_submit',{'project_id':p.id,'job':j['job'],'leaseId':j['leaseId'],'expectedRevision':j['revision'],'forms':{}})['accepted']


def test_flags_resolve_and_reject_invalid_stage_without_faking_acceptance(tmp_path):
    p=Project(tmp_path,1)
    r=p.submit(p.start['next'],{'state':[],'characters':[{'name':'Mara','time_points':[TP]}]})
    assert r['accepted'] and r['written']==1 and r['rejected_kinds'][0]['kind']=='state'
    raised=p.write('story_atom_flags',entries=[{'kind':'missing_time_point_link','message':'Test fixture concern','node':'character_mara'}])
    flag=next(f['flag'] for f in raised['open'] if f['message']=='Test fixture concern')
    answer=p.write('story_atom_flags',entries=[{'flag':flag,'status':'resolved'}])
    assert flag not in {f['flag'] for f in answer['open']}


@pytest.mark.parametrize('suffix',['txt','md','docx','pdf'])
def test_project_local_documents_preserve_text_and_provenance(tmp_path,suffix):
    text='Mara holds the brass key.'; path=tmp_path/('fixture.'+suffix)
    if suffix=='docx':
        from docx import Document
        doc=Document(); doc.add_paragraph(text); doc.save(path)
    elif suffix=='pdf':
        from reportlab.pdfgen.canvas import Canvas
        c=Canvas(str(path)); c.drawString(50,700,text); c.save()
    else: path.write_text(text,encoding='utf-8')
    s=LocalStoryAtom(tmp_path); r=s.call('story_atom_start',{'source_path':path.name,'expectedRevision':0})
    source=state_of(s.store.read())['tables']['sa_sources'][0]
    assert source['text'].strip()==text and source['file_name']==path.name and source['format']==suffix
    assert source['sha256']==hashlib.sha256(text.encode()).hexdigest()
    assert r['next']['source'].endswith(text)


def test_source_escape_rejected_and_failed_ingest_not_complete(tmp_path):
    s=LocalStoryAtom(tmp_path)
    with pytest.raises(ContractError,match='escapes'):
        s.call('story_atom_start',{'source_path':'../outside.txt','expectedRevision':0})
    assert s.store.read()['revision']==0
    r=s.call('story_atom_start',{'text':'   ','expectedRevision':0})
    assert not r['graph_done'] and r['ingestion']['status']=='failed'
    n=s.call('story_atom_next',{'project_id':r['project_id']})
    assert n['stage']=='ingest_failed' and n['error']=='EMPTY_SOURCE'


def test_docx_tables_nested_and_merged_cells_preserve_source_order(tmp_path):
    from docx import Document
    d=Document(); d.add_paragraph('Mara enters.')
    table=d.add_table(rows=1,cols=2); cell=table.cell(0,0).merge(table.cell(0,1))
    cell.text='Ivo holds the key.'
    nested=cell.add_table(rows=1,cols=1); nested.cell(0,0).text='The key is brass.'
    d.add_paragraph('Mara exits.'); d.save(tmp_path/'fixture.docx')
    s=LocalStoryAtom(tmp_path); r=s.call('story_atom_start',{'source_path':'fixture.docx','expectedRevision':0})
    source=state_of(s.store.read())['tables']['sa_sources'][0]['text']
    assert source.split()==['Mara','enters.','Ivo','holds','the','key.','The','key','is','brass.','Mara','exits.']
    assert r['ingestion']['result']['word_count']==12


def test_pinned_bytes_and_advertised_native_schemas(tmp_path):
    base=Path('contracts/story_atom_core'); manifest=json.loads((base/'SOURCE.json').read_text())
    for path, digest in manifest['files'].items():
        assert hashlib.sha256((base/path).read_bytes()).hexdigest()==digest
    s=LocalStoryAtom(tmp_path); tools={t['name']:t['inputSchema'] for t in s.list_tools()}
    frozen = set(s._schema_snapshot()['tools'])
    assert len(frozen) == 70
    assert set(tools) == frozen | {'timeline_read', 'timeline_save', 'timeline_render'}
    for name in CORE:
        assert tools[name]==schema_for(name,s._schema_snapshot())
    assert {'project_id','forms'} <= set(tools['story_atom_change']['required'])


def test_sdk_core_aliases_use_canonical_tables_and_skill_pagination(tmp_path):
    p=Project(tmp_path,1); before=p.service.store.read()['revision']
    for op in ['open_project','get_project_state']:
        state=p.call(op)
        assert state['time_points']==1 and state['workflow']['stage']=='extract' and state['nodes']==0
    docs=p.call('list_documents')['documents']
    assert docs[0]['id']=='source_0001' and docs[0]['word_count']==4
    assert p.service.call('list_projects',{'offset':0,'limit':1})['projects'][0]['project_id']==p.id
    assert p.service.call('list_projects',{'offset':1})['projects']==[]
    full=p.service.call('story_atom_skill',{})['content']
    page=p.service.call('get_skill',{'offset':10,'limit':30})
    assert page['text']==full[10:40] and page['total']==len(full)
    assert p.service.store.read()['revision']==before


KINDS=json.loads(Path('contracts/story_atom_core/config/level_dag.json').read_text())['kinds']


@pytest.mark.parametrize('kind',list(KINDS))
def test_every_pinned_level_form_writes_and_reads_real_local_node(tmp_path,kind):
    p=Project(tmp_path,1)
    result=p.change(**{kind:[{'name':'Fixture','time_points':[TP],'confidence':0.7}]})
    assert result['written']==1 and result['rejected']==[]
    hits=p.call('story_atom_find',kind=kind)
    node=p.call('story_atom_node',node=hits['nodes'][0]['node'])
    assert node['node']['kind']==kind and node['node']['version']==1
    assert node['source'][0]['text']=='Mara holds a key.'


def test_31_point_cleanup_windows_are_exact_and_options_not_truncated(tmp_path):
    p=Project(tmp_path,words=188)  # 752 words = 31 points
    j=p.start['next']; stages=[]; windows=[]
    while not j['done']:
        stages.append(j['stage'])
        if j['stage']=='cleanup':
            windows.append(j['time_points'])
        j=p.submit(j,{})['next']
    assert stages.count('extract')==31
    assert stages[-5:]==['cleanup','l5_pass','cleanup','l5_pass','living_stage']
    assert windows==['time_point_0001..time_point_0030','time_point_0031..time_point_0031']


def test_native_core_preserves_auxiliary_media_and_index_recovery(tmp_path):
    p=Project(tmp_path,1); p.change(characters=[{'name':'Mara','time_points':[TP]}])
    from PIL import Image
    Image.new('RGB',(32,24),'blue').save(tmp_path/'fixture.png')
    reserved=p.write('reserve_media_upload',filename='fixture.png',mime_type='image/png',size=(tmp_path/'fixture.png').stat().st_size,idempotency_key='aux-reserve-fixture')
    asset=p.write('finalize_media_upload',media_id=reserved['media_id'],source_path='fixture.png',idempotency_key='aux-finalize-fixture')
    p.write('link_node_media',node='character_mara',media_id=asset['media_id'],role='reference',idempotency_key='aux-link-fixture')
    p.change(characters=[{'node':'character_mara','expected_version':1,'description':'Updated'}])
    graph=p.service.store.read(); assert any(n['id']==asset['media_id'] for n in graph['nodes'])
    assert any(e['to']==asset['media_id'] for e in graph['edges'])
    with p.service.store._connect() as db: db.execute('DELETE FROM graph_index')
    s=LocalStoryAtom(tmp_path)
    with s.store._connect() as db:
        assert db.execute('SELECT revision,node_count FROM graph_index').fetchone()==(graph['revision'],len(graph['nodes']))


def test_atomic_failed_submit_preserves_canonical_job_and_retry(tmp_path,monkeypatch):
    p=Project(tmp_path,1); j=p.start['next']; before=p.service.store.read()
    # Inject filesystem failure, not a successful operation or provider result.
    def fail(*args): raise OSError('test fixture: atomic replace failed')
    with monkeypatch.context() as m:
        m.setattr('contracts.local_mcp_runtime.os.replace',fail)
        with pytest.raises(OSError,match='atomic replace failed'):
            p.submit(j,{'characters':[{'name':'Mara','time_points':[TP]}]})
    assert p.service.store.read()==before
    assert p.submit(j,{'characters':[{'name':'Mara','time_points':[TP]}]})['written']==1
