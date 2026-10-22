"""Real local files/transactions/compositors; provider boundary is explicitly a
test fixture. These tests never claim a paid Higgsfield execution occurred.
"""
from io import BytesIO
import json
import time
from pathlib import Path
import pytest
from PIL import Image
from contracts.local_story_atom import LocalStoryAtom
from contracts.local_media import LocalMedia, state_of, STATE
from contracts.local_mcp_runtime import ContractError, digest


class ProviderFixture:
    """Labeled offline provider boundary; no network or credentials."""
    def __init__(self): self.calls=[];self.price=1.5;self.fail=False
    def schema(self,model):return {'job_type':model,'type':'image','params':[{'name':'prompt','required':True,'type':'string'},{'name':'aspect_ratio','enum':['1:1','16:9']},{'name':'image_references','type':'array'}]}
    def estimate(self,payload):return {'credits':self.price,'unit':'Higgsfield credits','source':'higgsfield_cli_cost'}
    def profile(self):return {'email':'fixture@example.invalid','credits':100}
    def catalog(self):return [{'job_type':'nano_banana_2_1'}]
    def execute(self,payload):
        self.calls.append(payload)
        if self.fail:raise TimeoutError('fixture timeout after dispatch')
        return [{'id':'fixture-provider-job'}]
    def read(self,jid):return {'id':jid,'status':'completed','result_url':'https://cdn.higgsfield.ai/fixture.png'}
    def download(self,url):
        buf=BytesIO();Image.new('RGB',(96,64),'teal').save(buf,'PNG');return buf.getvalue()


@pytest.fixture
def media(tmp_path):
    root=tmp_path/'project';root.mkdir();service=LocalStoryAtom(root)
    service.store.grant_lease('seed','seed',0)
    service.call('graph_import',{'contractVersion':'local-mcp/v1','projectId':'project_test','expectedRevision':0,'sourceRevision':0,'idempotencyKey':'fixture-seed',
        'writer':{'kind':'coordinator','runId':'seed','attemptId':'seed','leaseId':'seed'},
        'nodes':[{'id':n,'type':'fixture','fields':{}} for n in ['node_one','node_two','workspace_test','time_point_0001']], 'edges':[]})
    return LocalMedia(service,ProviderFixture(),tmp_path/'host'/'approval.sqlite3')


def call(m,name,**args):
    return m.call(name,{'project_id':'project_test','expectedRevision':m.store.read()['revision'],**args})


def prepare(m,key='prepare-fixture'):
    return call(m,'prepare_provider_job',provider='higgsfield',tool='generate_image',route='frame_edit',prompt='Offline fixture prompt',
        workspace_id='workspace_test',arguments={'params':{'model':'nano_banana_2_1','aspect_ratio':'16:9'}},
        association={'node':'node_one','role':'frame'},idempotency_key=key)


def upload(m):
    path=m.root/'input.png';Image.new('RGB',(120,80),'orange').save(path)
    r=call(m,'reserve_media_upload',filename='input.png',mime_type='image/png',size=path.stat().st_size,idempotency_key='reserve-fixture')
    return call(m,'finalize_media_upload',media_id=r['media_id'],source_path='input.png',idempotency_key='finalize-fixture')



def confirm_fixture(media, job):
    """Explicit test-only simulation of the UI host's one-time capability."""
    import secrets, hashlib
    nonce=secrets.token_hex(32)
    with media._authority() as db:
        db.execute('INSERT INTO card_capabilities(hash,root,job,manifest,version,expires) VALUES(?,?,?,?,?,?)',
            (hashlib.sha256(nonce.encode()).hexdigest(),str(media.root),job['job_id'],job['manifest_hash'],job['version'],time.time()+30))
    return media.confirm_card(job['job_id'],job['manifest_hash'],job['version'],nonce)


def test_host_confirmation_requires_ui_capability(media):
    j=prepare(media)
    with pytest.raises(ContractError,match='capability required'):
        media.confirm_card(j['job_id'],j['manifest_hash'],j['version'])
    with pytest.raises(ContractError,match='capability invalid'):
        media.confirm_card(j['job_id'],j['manifest_hash'],j['version'],'0'*64)
    assert call(media,'read_provider_job',job_id=j['job_id'])['state']=='prepared'
    assert not media.provider.calls

def test_no_confirmation_means_zero_provider_calls(media):
    j=prepare(media)
    with pytest.raises(ContractError,match='person must confirm'):
        call(media,'execute_provider_job',job_id=j['job_id'],expected_version=j['version'])
    assert media.provider.calls==[]


@pytest.mark.parametrize('change',['payload','price','graph'])
def test_changed_payload_price_or_graph_invalidates_approval(media,change):
    j=prepare(media);approved=confirm_fixture(media,j)
    if change=='price':media.provider.price=2
    else:
        doc=media.store.read()
        if change=='payload':next(n for n in doc['nodes'] if n['id']==STATE)['fields']['jobs'][j['job_id']]['spec']['arguments']['params']['prompt']='changed'
        else:doc['nodes'][0]['fields']['changed']='yes'
        media.store._write(doc)
    with pytest.raises(ContractError,match='changed|invalidates'):
        call(media,'execute_provider_job',job_id=j['job_id'],expected_version=approved['version'])
    assert media.provider.calls==[]


def test_graph_record_cannot_forge_host_consent(media):
    j=prepare(media);doc=media.store.read();state=next(n for n in doc['nodes'] if n['id']==STATE)['fields']
    job=state['jobs'][j['job_id']];job.update(state='approved',confirmation={'source':'in_app_card','manifest_hash':j['manifest_hash']})
    media.store._write(doc)
    with pytest.raises(ContractError,match='trusted host approval'):
        call(media,'execute_provider_job',job_id=j['job_id'],expected_version=j['version'])
    assert not media.provider.calls


def test_execute_collect_and_reopen_real_artifacts(media):
    j=prepare(media);a=confirm_fixture(media,j)
    out=call(media,'execute_provider_job',job_id=j['job_id'],expected_version=a['version'])
    assert out['state']=='response_received' and len(media.provider.calls)==1
    done=call(media,'collect_provider_job',job_id=j['job_id'])
    assert done['state']=='completed'
    reopened=LocalStoryAtom(media.root)
    listed=reopened.call('list_node_media',{'project_id':'project_test','node':'node_one'})
    asset=listed['media'][0]
    assert (media.root/asset['clean_path']).read_bytes()==media.provider.download('fixture')
    for key in ['display_path','tagged_path']:
        with Image.open(media.root/asset[key]) as im:im.verify()
    assert asset['media_id'] in done['media_ids']
    assert any(e['from']=='node_one' and e['to']==asset['media_id'] for e in reopened.store.read()['edges'])
    with pytest.raises(ContractError):call(media,'execute_provider_job',job_id=j['job_id'],expected_version=done['version'])
    assert len(media.provider.calls)==1


def test_ambiguous_dispatch_never_resubmits(media):
    j=prepare(media);a=confirm_fixture(media,j);media.provider.fail=True
    out=call(media,'execute_provider_job',job_id=j['job_id'],expected_version=a['version'])
    assert out['state']=='reconciliation_required'
    recovered=call(media,'recover_provider_job',job_id=j['job_id'])
    assert recovered['state']=='reconciliation_required'
    with pytest.raises(ContractError):call(media,'execute_provider_job',job_id=j['job_id'],expected_version=recovered['version'])
    assert len(media.provider.calls)==1


def test_upload_multilink_history_selection_and_delivery(media):
    a=upload(media)
    result=call(media,'link_node_media',media_id=a['media_id'],targets=[{'node':'node_one'},{'node':'node_two'}],role='reference',idempotency_key='multi-link-fixture')
    assert len(result['links'])==2
    selected=call(media,'select_media',media_id=a['media_id'],expected_selection_revision=0,idempotency_key='select-fixture')
    assert selected['revision']>=1
    with pytest.raises(ContractError,match='selection'):
        call(media,'select_media',media_id=a['media_id'],expected_selection_revision=0,idempotency_key='stale-selection')
    delivery=call(media,'get_media_delivery',media_id=a['media_id'])
    assert delivery['media'][0]['delivery_path'].endswith('clean.png')
    link=result['links'][0]['link_id']
    call(media,'unlink_node_media',link_id=link,idempotency_key='retire-fixture')
    assert not call(media,'list_node_media',node='node_one')['links']
    assert call(media,'list_node_media',node='node_one',history=True)['links'][0]['retired']


def test_real_director_board_and_layout(media):
    a=upload(media)
    board=call(media,'compose_director_board',workspace_id='workspace_test',node='node_one',frames=[{'time_point':'time_point_0001','media_id':a['media_id'],'verbatim':'Fixture source words','dialogue':[]}])
    m=state_of(media.store.read())['media'][board['media_id']]
    with Image.open(media.root/m['clean_path']) as image:assert image.size==(5040,2160)
    layout=call(media,'compose_board_sheets',workspace_id='workspace_test',node='node_one',layout='single',time_points=[{'time_point':'time_point_0001','action':'Turn toward the door','cast':[],'props':[]}])
    assert layout['sheets']['layout'] in state_of(media.store.read())['media']
    planned=call(media,'plan_boards',workspace_id='workspace_test',time_points=[{'time_point':'time_point_0001','location':'node_one'},{'time_point':'time_point_0002','location':'node_two'}])
    assert len(planned['boards'])==2


def test_upload_mime_and_path_escape_rejected(media):
    p=media.root/'wrong.txt';p.write_text('not an image')
    r=call(media,'reserve_media_upload',filename='a.png',mime_type='image/png',size=p.stat().st_size,idempotency_key='wrong-mime-fixture')
    with pytest.raises(ContractError):call(media,'finalize_media_upload',media_id=r['media_id'],source_path='../outside.png',idempotency_key='escape-fixture')
    with pytest.raises(ContractError):call(media,'finalize_media_upload',media_id=r['media_id'],source_path='wrong.txt',idempotency_key='invalid-mime-fixture')


def test_agent_confirmation_refused(media):
    with pytest.raises(ContractError,match='only the person'):
        call(media,'story_atom_approval',workspace_id='workspace_test',wave_id='wave_'+'0'*32,action='confirm',person_quote='yes',in_reply_to_presented_estimate=True)
    with pytest.raises(ContractError,match='agent press'):
        media.call('story_atom_press',{'ticket':'forged','expectedRevision':media.store.read()['revision']})


def test_confirmation_survives_interrupted_graph_write(media,monkeypatch):
    j=prepare(media);commit=media._commit
    def crash(*args):raise OSError('fixture interrupted graph write')
    monkeypatch.setattr(media,'_commit',crash)
    with pytest.raises(OSError):confirm_fixture(media,j)
    monkeypatch.setattr(media,'_commit',commit)
    assert confirm_fixture(media,j)['state']=='approved'


def test_gif_is_not_mislabeled_as_video(media):
    p=media.root/'input.gif';Image.new('RGB',(40,30),'blue').save(p,'GIF')
    r=call(media,'reserve_media_upload',filename='input.gif',mime_type='video/mp4',size=p.stat().st_size,idempotency_key='gif-reservation')
    with pytest.raises(ContractError,match='unsupported image MIME'):
        call(media,'finalize_media_upload',media_id=r['media_id'],source_path='input.gif',idempotency_key='gif-finalize')


def test_unlink_replay_preserves_history_and_requires_revision(media):
    asset=upload(media)
    linked=call(media,'link_node_media',media_id=asset['media_id'],node='node_one',role='reference',idempotency_key='unlink-link-fixture')
    args={'project_id':'project_test','link_id':linked['links'][0]['link_id'],'idempotency_key':'unlink-once-fixture'}
    with pytest.raises(ContractError,match='expectedRevision'):media.call('unlink_node_media',args)
    args['expectedRevision']=media.store.read()['revision']
    media.call('unlink_node_media',args)
    assert media.call('unlink_node_media',args)['replayed']
    with pytest.raises(ContractError,match='already retired'):
        call(media,'unlink_node_media',link_id=args['link_id'],idempotency_key='unlink-twice-fixture')


def test_real_video_audio_assembly_and_dissection(media):
    video=media.root/'clip.mp4'
    media._ffmpeg(['-f','lavfi','-i','color=c=blue:s=160x90:r=24','-t','0.5','-c:v','libx264','-pix_fmt','yuv420p',str(video)])
    r=call(media,'reserve_media_upload',filename='clip.mp4',mime_type='video/mp4',size=video.stat().st_size,idempotency_key='video-reserve')
    clip=call(media,'finalize_media_upload',media_id=r['media_id'],source_path='clip.mp4',idempotency_key='video-finalize')
    audio=media.root/'tone.wav';media._ffmpeg(['-f','lavfi','-i','sine=frequency=440:duration=0.5',str(audio)])
    r=call(media,'reserve_media_upload',filename='tone.wav',mime_type='audio/wav',size=audio.stat().st_size,idempotency_key='audio-reserve')
    track=call(media,'finalize_media_upload',media_id=r['media_id'],source_path='tone.wav',idempotency_key='audio-finalize')
    call(media,'set_master_audio',workspace_id='workspace_test',media_id=track['media_id'],duration_sec=0.5,idempotency_key='master-audio')
    call(media,'set_clip_audio',workspace_id='workspace_test',muted=[clip['media_id']],idempotency_key='muted-clip')
    out=call(media,'assemble_workspace',workspace_id='workspace_test',clips=[clip['media_id']],voiceovers=[{'media_id':track['media_id'],'at_seconds':0}],idempotency_key='assembly-fixture')
    asset=state_of(media.store.read())['media'][out['media_id']]
    info=media._probe(media.root/asset['clean_path'])
    assert {s['codec_type'] for s in info['streams']}=={'video','audio'}
    assert 0.45<float(info['format']['duration'])<0.7


def test_native_core_receives_media_and_remains_mutable(tmp_path):
    service=LocalStoryAtom(tmp_path)
    created=service.call('story_atom_start',{'name':'Native media fixture','text':'Mara enters the room.','expectedRevision':0})
    pid=created['project_id']
    def native(op,**args):return service.call(op,{'project_id':pid,'expectedRevision':service.store.read()['revision'],**args})
    native('story_atom_change',forms={'characters':[{'name':'Mara','time_points':['time_point_0001']}]})
    workspace=native('story_atom_workspace',action='create',name='Film',output='film')
    m=LocalMedia(service,ProviderFixture(),tmp_path.parent/(tmp_path.name+'-authority.sqlite3'))
    path=tmp_path/'plate.png';Image.new('RGB',(100,60),'red').save(path)
    def op(name,**args):return m.call(name,{'project_id':pid,'expectedRevision':service.store.read()['revision'],**args})
    r=op('reserve_media_upload',filename='plate.png',mime_type='image/png',size=path.stat().st_size,idempotency_key='native-reserve')
    asset=op('finalize_media_upload',media_id=r['media_id'],source_path='plate.png',idempotency_key='native-finalize')
    op('link_node_media',node='character_mara',media_id=asset['media_id'],role='reference',slot='cast_turnaround',idempotency_key='native-link')
    from contracts.local_story_core import state_of as native_state
    character=next(n for n in native_state(service.store.read())['tables']['sa_nodes'] if n['id']=='character_mara')
    assert character['media'][0]['media_id']==asset['media_id']
    changed=native('story_atom_change',forms={'characters':[{'node':'character_mara','expected_version':character['version'],'description':'A calm traveler'}]})
    assert changed['written']==1
    assert service.call('list_node_media',{'project_id':pid,'node':'character_mara'})['media'][0]['media_id']==asset['media_id']

    op('link_node_media',node='character_mara',media_id=asset['media_id'],role='reference',slot='cast_turnaround',idempotency_key='native-replace')
    link=op('list_node_media',node='character_mara')['links'][0]
    op('unlink_node_media',link_id=link['link_id'],idempotency_key='native-unlink')
    assert op('list_node_media',node='character_mara')['links']==[]
    character=next(n for n in native_state(service.store.read())['tables']['sa_nodes'] if n['id']=='character_mara')
    assert all(link['superseded'] for link in character['media'])


def test_live_catalog_adapter_and_pinned_doctrine_offline_boundary(media):
    assert media.call('get_profile',{})['credits']==100
    assert media.call('list_media_providers',{})['providers'][0]['provider']=='higgsfield'
    tools=media.call('list_provider_tools',{'provider':'higgsfield','limit':1})
    assert tools['tools'][0]['name']=='generate_image' and tools['next_offset']==1
    schema=media.call('get_provider_tool_schema',{'provider':'higgsfield','tool':'generate_image','model':'nano_banana_2_1'})
    assert json.loads(schema['content'])['params'][0]['name']=='prompt'
    contract=media.call('get_workflow_contract',{})
    assert contract['provider']=='higgsfield' and contract['approval_options']['agent_confirmation'] is False
    catalog=json.loads(Path('contracts/morpheus_core/doctrine.json').read_text(encoding='utf-8'))
    policy=media.call('get_agent_policy',{'offset':5,'length':50})
    assert policy['content']==catalog['policy'][5:55]
    listed=media.call('list_workflow_instructions',{'limit':1})
    entry=catalog['files'][0]
    assert listed['files'][0]['path']==entry['path'] and listed['next_offset']==1
    read=media.call('read_workflow_instruction',{'path':entry['path'],'offset':3,'length':75})
    assert read['content']==entry['text'][3:78]
    stage=media.call('get_stage_doctrine',{'stage':catalog['stages'][0]['id'],'limit':1})
    assert stage['files'] and stage['files'][0]['text']
    skill=catalog['skills'][0]
    read=media.service.call('get_skill',{'skill':skill['name'],'offset':4,'limit':81})
    assert read['content']==skill['text'][4:85]


def test_style_reference_transfer_wave_and_bound_approval_presentation(media):
    source=upload(media)
    style=call(media,'import_style_reference',workspace_id='workspace_test',source_path='input.png',selected_by_person=True,idempotency_key='style-import')
    styled=call(media,'prepare_style_transfer',workspace_id='workspace_test',style_ref=style['media']['media_id'],references=[{'node':'node_one','media_id':source['media_id']}],idempotency_key='style-transfer')
    job=styled['jobs'][0]
    assert job['spec']['route']=='style_transfer' and len(job['spec']['inputs'])==2 and job['state']=='prepared'
    estimate=call(media,'estimate_wave',workspace_id='workspace_test',wave='references')
    assert estimate['estimate_credits']==1.5 and estimate['items'][0]['job_id']==job['job_id']
    assert not call(media,'estimate_wave',workspace_id='workspace_test',wave='references',exclude=['node_one:*'])['items']
    wave=call(media,'request_wave_approval',workspace_id='workspace_test',wave='references',idempotency_key='wave-request')
    assert wave['state']=='pending_approval'
    approve=call(media,'story_atom_approve',workspace_id='workspace_test',wave_id=wave['wave_id'],manifest_hash=wave['manifest_hash'],expected_version=wave['version'])
    assert not approve['paid_approved'] and approve['cards'][0]['job_id']==job['job_id']
    presented=call(media,'story_atom_approval',workspace_id='workspace_test',wave_id=wave['wave_id'],action='present')
    assert presented['confirmation_channel']=='in_app_card_only'
    status=call(media,'get_approval_state',workspace_id='workspace_test',job_id=job['job_id'])
    assert status['cards'][0]['state']=='prepared'
    confirm_fixture(media,job)
    assert call(media,'read_wave',wave_id=wave['wave_id'])['state']=='approved'
    assert not media.provider.calls
    cancelled=call(media,'cancel_provider_job',job_id=job['job_id'],expected_version=2)
    assert cancelled['state']=='cancelled'
    assert call(media,'read_wave',wave_id=wave['wave_id'])['state']=='attention_required'
    updates=call(media,'get_execution_updates',after_seq=0,limit=2)
    assert updates['has_more'] and updates['next_seq']==2 and len(updates['events'])==2


def test_frame_review_ticket_flags_rebase_and_media_batch(media):
    asset=upload(media)
    linked=call(media,'run_link_media',links=[{'node':'node_one','media_id':asset['media_id'],'role':'reference'},{'node':'node_two','media_id':asset['media_id'],'role':'reference'}],idempotency_key='batch-links')
    assert len(linked['results'])==2
    assert len(call(media,'list_media')['media'])==1
    preview=call(media,'refresh_media_preview',media_ids=[asset['media_id']])['media'][0]
    with Image.open(media.root/preview['preview_path']) as image:assert image.format=='WEBP'
    flags=call(media,'frame_flag',workspace_id='workspace_test',decisions=[{'time_point':'time_point_0001','value':'keep'}])
    assert flags['decisions'][0]['value']=='keep'
    review=call(media,'story_atom_frame_review',workspace_id='workspace_test',time_points=['time_point_0001'])
    state=media.call('get_frame_review_state',{'ticket':review['ticket']})
    assert state['workspace_id']=='workspace_test' and state['decisions'][0]['value']=='keep'
    with pytest.raises(ContractError,match='unknown frame'):
        media.call('get_frame_review_state',{'ticket':'unknown'})
    flag=call(media,'raise_flag',node='node_one',kind='other',message='Offline review finding')
    assert flag['status']=='open'
    choices=call(media,'rebase_choices',workspace_id='workspace_test',rebase=[{'node':'node_one','choice':'keep_old'}],idempotency_key='rebase-preview')
    assert choices['would_restore']==['node_one'] and choices['restored']==[] and not choices['paid_approved']


def test_collected_turnaround_uses_pinned_real_crop_algorithm(media):
    def image_result(url):
        buf=BytesIO();Image.new('RGB',(2048,1152),'navy').save(buf,'PNG');return buf.getvalue()
    media.provider.download=image_result
    job=call(media,'prepare_provider_job',provider='higgsfield',tool='generate_image',route='cast_turnaround',prompt='Offline turnaround',
        workspace_id='workspace_test',arguments={'params':{'model':'seedream_5_flash'}},association={'node':'node_one','role':'reference'},
        dissect={'kind':'turnaround'},idempotency_key='turnaround-prepare')
    approved=confirm_fixture(media,job)
    call(media,'execute_provider_job',job_id=job['job_id'],expected_version=approved['version'])
    done=call(media,'collect_provider_job',job_id=job['job_id'])
    assert done['state']=='completed' and done['dissection']
    state=state_of(media.store.read());assert len(state['media'])==6
    for asset in state['media'].values():
        with Image.open(media.root/asset['clean_path']) as image:assert image.width>0 and image.height>0


def test_imported_prepared_payload_cannot_upload_unbound_file(media,tmp_path):
    job=prepare(media);doc=media.store.read()
    changed=next(n for n in doc['nodes'] if n['id']==STATE)['fields']['jobs'][job['job_id']]
    changed['spec']['arguments']['params']['image_references']=[str(tmp_path/'outside-project.png')]
    changed['manifest_hash']=digest(changed['spec']);media.store._write(doc)
    with pytest.raises(ContractError,match='unbound provider media'):
        confirm_fixture(media,changed)
    assert not media.provider.calls


def test_real_host_subprocess_boundary_and_single_use_card(media,tmp_path):
    import os,subprocess,sys
    job=prepare(media)
    env={**os.environ,'LOCALAPPDATA':str(tmp_path/'host-process-state')}
    request={'action':'confirm','projectDir':str(media.root),'job_id':job['job_id'],'manifest_hash':job['manifest_hash'],'expected_version':job['version']}
    denied=subprocess.run([sys.executable,'-m','contracts.local_media_host'],input=json.dumps(request),capture_output=True,text=True,env=env)
    assert denied.returncode!=0 and 'capability required' in denied.stderr
    # Real Node card handler and Python authority store, offline account fixture
    # only at the Python provider-read boundary; no external execution involved.
    script=tmp_path/'host-test.cjs'
    module=Path('apps/morpheus-studio/electron/media-approval.cjs').resolve()
    script.write_text("""
const {spawnSync}=require('node:child_process');
const {createMediaApproval}=require(process.argv[2]);
const root=process.argv[3], python=process.argv[4];
const engine=async(args,options)=>{
  // Test-only boundary: schema reads are the labeled offline fixture.
  const code='from tests.test_morpheus_phase4 import ProviderFixture; from contracts.local_media import LocalMedia; LocalMedia.provider=property(lambda self:ProviderFixture()); from contracts.local_media_host import main; main()';
  const p=spawnSync(python,['-c',code],{input:options.input,encoding:'utf8',windowsHide:true});
  if(p.status!==0)throw Error(p.stderr);return JSON.parse(p.stdout);
};
(async()=>{
  const handler=createMediaApproval({engine,verifiedPath:async()=>({path:root})});
  const card=(await handler.list({projectDir:root})).cards[0];
  let wrong=false,replay=false;
  try{await handler.confirm({projectDir:root,...card,expected_version:card.version,challenge:'0'.repeat(64)});}catch{wrong=true;}
  const approved=await handler.confirm({projectDir:root,...card,expected_version:card.version});
  try{await handler.confirm({projectDir:root,...card,expected_version:card.version});}catch{replay=true;}
  process.stdout.write(JSON.stringify({wrong,replay,state:approved.state}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1});
""",encoding='utf-8')
    result=subprocess.run(['node',str(script),str(module),str(media.root),sys.executable],capture_output=True,text=True,env=env)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)=={'wrong':True,'replay':True,'state':'approved'}
    assert not media.provider.calls


def test_native_sibling_jobs_survive_media_collection(tmp_path):
    service=LocalStoryAtom(tmp_path)
    created=service.call('story_atom_start',{'name':'Native wave fixture','text':'Mara looks toward the door.','expectedRevision':0});pid=created['project_id']
    def core(op,**args):return service.call(op,{'project_id':pid,'expectedRevision':service.store.read()['revision'],**args})
    core('story_atom_change',forms={'characters':[{'name':'Mara','time_points':['time_point_0001']}]})
    workspace=core('story_atom_workspace',action='create',name='Film',output='film')['id']
    media=LocalMedia(service,ProviderFixture(),tmp_path/'authority.sqlite3')
    def op(name,**args):return media.call(name,{'project_id':pid,'expectedRevision':service.store.read()['revision'],**args})
    jobs=[op('prepare_provider_job',provider='higgsfield',tool='generate_image',route='cast_turnaround',prompt='Offline native reference',workspace_id=workspace,
        arguments={'params':{'model':'seedream_5_flash'}},association={'node':'character_mara','role':'reference','slot':slot},idempotency_key='native-wave-'+slot) for slot in ['cast_turnaround','identity_variant']]
    approved=[confirm_fixture(media,j) for j in jobs]
    for job in approved:
        op('execute_provider_job',job_id=job['job_id'],expected_version=job['version'])
        assert op('collect_provider_job',job_id=job['job_id'])['state']=='completed'
    assert len(media.provider.calls)==2
    assert all(p['model']=='seedream_5_0_flash' for p in media.provider.calls)


def test_late_running_result_is_history_and_never_replaces_newer(media):
    old=prepare(media,'old-request');a=confirm_fixture(media,old)
    call(media,'execute_provider_job',job_id=old['job_id'],expected_version=a['version'])
    new=prepare(media,'new-request');a=confirm_fixture(media,new)
    call(media,'execute_provider_job',job_id=new['job_id'],expected_version=a['version'])
    latest=call(media,'collect_provider_job',job_id=new['job_id'])
    late=call(media,'collect_provider_job',job_id=old['job_id'])
    assert late['history_only'] and not latest['history_only']
    current=call(media,'list_node_media',node='node_one')['links']
    assert len(current)==1 and current[0]['media_id']==latest['media_ids'][0]
    assert len(call(media,'list_node_media',node='node_one',history=True)['links'])==2


def test_collect_without_link_skips_crops_and_failed_crop_keeps_parent(media):
    def prep(key):
        return call(media,'prepare_provider_job',provider='higgsfield',tool='generate_image',route='cast_turnaround',prompt='Offline turnaround',workspace_id='workspace_test',
            arguments={'params':{'model':'seedream_5_flash'}},association={'node':'node_one','role':'reference'},dissect={'kind':'turnaround'},idempotency_key=key)
    first=prep('without-link');a=confirm_fixture(media,first);call(media,'execute_provider_job',job_id=first['job_id'],expected_version=a['version'])
    result=call(media,'collect_provider_job',job_id=first['job_id'],link=False)
    assert result['state']=='completed' and not result.get('dissection') and not state_of(media.store.read())['links']
    second=prep('bad-ratio');a=confirm_fixture(media,second);call(media,'execute_provider_job',job_id=second['job_id'],expected_version=a['version'])
    result=call(media,'collect_provider_job',job_id=second['job_id'])
    assert result['state']=='completed' and 'error' in result['dissection'][0]
    state=state_of(media.store.read())
    assert all(mid in state['media'] for mid in result['media_ids'])
    assert any(f['kind']=='dissect_failed' for f in state['flags'].values())


def test_provider_failure_and_local_dialogue_outcomes_are_durable(media,monkeypatch):
    job=prepare(media);a=confirm_fixture(media,job);call(media,'execute_provider_job',job_id=job['job_id'],expected_version=a['version'])
    media.provider.read=lambda jid:{'id':jid,'status':'failed'}
    failed=call(media,'collect_provider_job',job_id=job['job_id'])
    assert failed['state']=='failed' and any(f['kind']=='provider_failure' for f in state_of(media.store.read())['flags'].values())
    # Dialogue comparison uses the pinned real word matcher. Only ASR transcript
    # production is an offline fixture; no speech-recognition success is claimed.
    import contracts.local_transcription as transcription
    asset=upload(media);media.doc=media.store.read();media.state=state_of(media.doc)
    sample={'spec':{'dialogue':[{'time_point':'time_point_0001','lines':['Hello traveler']} ]}}
    monkeypatch.setattr(transcription,'transcribe',lambda path:'Hello traveler')
    assert media._check_dialogue(sample,asset)['outcome']=='complete'
    monkeypatch.setattr(transcription,'transcribe',lambda path:'Hello')
    assert media._check_dialogue(sample,asset)['extension_requires_new_approval']
    def unavailable(path):raise RuntimeError('test fixture unavailable')
    monkeypatch.setattr(transcription,'transcribe',unavailable)
    assert media._check_dialogue(sample,asset)['outcome']=='unavailable'
    assert any(f['kind']=='dialogue_check_unavailable' for f in media.state['flags'].values())


def test_local_rebase_card_restores_previous_media_after_confirmation(media):
    asset=upload(media)
    old=call(media,'link_node_media',node='node_one',media_id=asset['media_id'],role='reference',workspace_id='workspace_test',idempotency_key='old-reference')
    newer=call(media,'import_style_reference',workspace_id='workspace_test',source_path='input.png',selected_by_person=True,idempotency_key='new-reference')['media']
    call(media,'link_node_media',node='node_one',media_id=newer['media_id'],role='reference',workspace_id='workspace_test',rebase=True,idempotency_key='rebase-reference')
    preview=call(media,'rebase_choices',workspace_id='workspace_test',rebase=[{'node':'node_one','choice':'keep_old'}],idempotency_key='restore-preview')
    assert call(media,'list_node_media',node='node_one')['links'][0]['media_id']==newer['media_id']
    job=preview['card'];assert job['spec']['estimate']['credits']==0
    applied=confirm_fixture(media,job)
    assert applied['state']=='completed' and applied['result']['restored'][0]['media_id']==asset['media_id']
    assert call(media,'list_node_media',node='node_one')['links'][0]['media_id']==asset['media_id']
    assert not media.provider.calls


def test_legacy_cli_boolean_cannot_authorize_paid_media(media):
    import subprocess,sys
    result=subprocess.run([sys.executable,'-m','cli.morpheus_cli','run',str(media.root),'--stage','frames','--authorize-media'],capture_output=True,text=True)
    assert result.returncode==3 and 'cannot authorize spending' in result.stderr
    assert not media.provider.calls


def test_jobs_keep_workspace_scopes_separate(media):
    jobs=[]
    for workspace in ['workspace_test','node_two']:
        job=call(media,'prepare_provider_job',provider='higgsfield',tool='generate_image',route='frame_edit',prompt='Offline scoped frame',workspace_id=workspace,
            arguments={'params':{'model':'nano_banana_2_1'}},association={'node':'node_one','role':'frame'},idempotency_key='scope-'+workspace)
        assert job['spec']['association']['workspace_id']==workspace
        jobs.append(confirm_fixture(media,job))
    for job in jobs:
        call(media,'execute_provider_job',job_id=job['job_id'],expected_version=job['version'])
        assert not call(media,'collect_provider_job',job_id=job['job_id'])['history_only']
    links=call(media,'list_node_media',node='node_one')['links']
    assert {l['workspace_id'] for l in links}=={'workspace_test','node_two'}
