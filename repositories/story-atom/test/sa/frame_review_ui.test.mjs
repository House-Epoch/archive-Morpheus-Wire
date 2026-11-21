import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {frameFlag} from '../../service/sa/media.mjs';
import {readTicket,issueTicket,payloadHash,TICKET_TTL_MS} from '../../service/sa/presses.mjs';

const SECRET='frame-review-test-secret';
const META='story_atom/frame_review',TICKET='story_atom/press_ticket';
const TPS=['time_point_0001','time_point_0002'];
const MID=n=>'media_'+String(n).repeat(32);
async function fixture({historicalKeep=false}={}){
  const store=createMemoryStore(),user=await createUser(store,{name:'Frame owner'}),other=await createUser(store,{name:'Other frame owner'});
  const project=await createProject(store,{owner_id:user.id,name:'Harbour Lantern'});
  for(const [i,id] of TPS.entries())await store.insert('sa_time_points',{project_id:project.id,id,order:i+1,text:'Scene '+(i+1),action:'Action '+(i+1),media:[],frame_review:{}});
  const workspace=await createWorkspace(store,{project_id:project.id,name:'Storyboard review',output:'film',time_points:[...TPS].reverse()});
  const catalog={media:[],links:[],previews:{}};
  for(const [i,id] of TPS.entries()){
    const media_id=MID(i+1),link={link_id:'link_'+String(i+1).repeat(32),node:id,time_point:id,role:'frame',slot:'storyboard_frame',workspace_id:workspace.id,media_id,at:'2020-01-01T00:00:00.000Z',stale:false};
    await store.update('sa_time_points',{project_id:project.id,id},{media:[link],frame_review:historicalKeep?{[workspace.id]:{value:'keep',at:'2020-01-01T00:00:00.000Z'}}:{}});
    catalog.media.push({media_id,status:'ready',mime_type:'image/png',variant:'clean',metadata:{}});
    catalog.links.push({...link,variant:'clean',is_current:true,is_stale:false});
    catalog.previews[media_id]='https://owned-storage.example/'+media_id+'.png?private_preview=secret';
  }
  const env={SERVICE_TOKEN:'service_frame_review_secret_0123456789',MW_INTERNAL_URL:'http://media.internal'};
  const token=(await issueToken(store,{user_id:user.id})).access_token;
  const headers={authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const forwards=[],reads=[],delivery={mode:'apply'};
  const morpheus={
    approve:()=>assert.fail('intent review must never approve paid work'),
    frameReview:async(owner,body)=>{
      assert.equal(owner,user.id);forwards.push(structuredClone(body));
      if(delivery.mode==='lose_before_apply')throw Error('MORPHEUS_UNAVAILABLE');
      if(delivery.mode!=='held')for(const d of body.decisions)await frameFlag(store,{project_id:body.project_id,workspace_id:body.workspace_id,time_point:d.time_point,value:d.value});
      if(delivery.mode==='lose_after_apply')throw Error('MORPHEUS_UNAVAILABLE');
      return {project_id:body.project_id,workspace_id:body.workspace_id,decisions:body.decisions.map(d=>({...d,delivered:delivery.mode!=='held',held:delivery.mode==='held'}))};
    },
  };
  const bridge=createSdkBridge({store,env,pressSecret:SECRET,morpheus,deps:{widgetHtml:'<html>frame review</html>',fetchImpl:async(url,init)=>{
    const body=JSON.parse(init.body||'{}');reads.push({url,body});
    if(url.endsWith('/internal/project_media'))return Response.json(catalog);
    if(url.endsWith('/internal/native_media'))return Response.json({contract:'morpheus.native-media/v1',tools:[]});
    assert.fail('unexpected remote call '+url);
  }}});
  const call=async(name,args={},h=headers)=>(await bridge(h,{id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
  const preview=()=>call('story_atom_frame_review',{project_id:project.id,workspace_id:workspace.id,time_points:TPS});
  const decisions=value=>workspace.time_points.map(time_point=>({time_point,value}));
  return {store,user,other,project,workspace,catalog,env,headers,bridge,morpheus,forwards,reads,delivery,call,preview,decisions};
}
const code=result=>result.structuredContent?.code;
const assertError=(result,expected)=>{assert.equal(result.isError,true);if(expected)assert.equal(code(result),expected);};
async function replaceFrame(x){
  const id=x.workspace.time_points[0],row=await x.store.get('sa_time_points',{project_id:x.project.id,id}),old=row.media.at(-1);
  const next={...old,link_id:'link_'+'9'.repeat(32),media_id:MID(9),at:new Date().toISOString()};
  await x.store.update('sa_time_points',{project_id:x.project.id,id},{media:[...row.media,next]});
  x.catalog.media.push({media_id:MID(9),status:'ready',mime_type:'image/png',variant:'clean',metadata:{}});
  x.catalog.links.push({...next,variant:'clean',is_current:true,is_stale:false});
  x.catalog.previews[MID(9)]='https://owned-storage.example/replacement.png?private_preview=secret';
}
test('SDK frame review exposes the actual resource and private clean previews in workspace order without effects',async()=>{
  const x=await fixture();
  const catalog=(await x.bridge(x.headers,{id:2,method:'tools/list'})).body.result.tools;
  const shown=catalog.find(t=>t.name==='story_atom_frame_review'),reader=catalog.find(t=>t.name==='get_frame_review_state');
  assert.match(shown._meta['openai/outputTemplate'],/^ui:\/\/morpheus-wire\/workspace-[a-f0-9]+\.html$/);
  assert.equal(shown._meta.ui.resourceUri,shown._meta['openai/outputTemplate']);
  assert.equal(shown._meta['openai/widgetAccessible'],true);
  assert.deepEqual(reader._meta.ui.visibility,['app']);assert.equal(reader._meta['openai/visibility'],'private');
  assert.equal(reader.annotations.readOnlyHint,true);
  assert.match(shown.description,/intent only/);
  assert.equal((await x.call('get_workflow_contract')).structuredContent.frame_review.mode,'intent_only');
  const out=await x.preview(),ticket=out._meta[TICKET],view=out._meta[META];
  assert.ok(ticket);assert.equal(view.project_name,'Harbour Lantern');assert.equal(view.workspace_name,'Storyboard review');
  assert.deepEqual(view.frames.map(f=>f.time_point),x.workspace.time_points);
  assert.equal(view.snapshot_matches,true);assert.equal(view.all_ready,true);assert.equal(view.submission_state,'not_submitted');
  assert.ok(view.frames.every(f=>f.ready&&f.url.startsWith('https://owned-storage.example/')));
  const visible=JSON.stringify([out.content,out.structuredContent]);
  assert.ok(!visible.includes(ticket));assert.ok(!visible.includes('private_preview'));
  assert.equal(x.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
});
test('preview and press reject duplicate time points; intent-only press rejects job IDs before reservation or forward',async()=>{
  const x=await fixture();
  assertError(await x.call('story_atom_frame_review',{project_id:x.project.id,workspace_id:x.workspace.id,time_points:[TPS[0],TPS[0]]}),'DUPLICATE_TIME_POINT');
  const jobPreview=await x.call('story_atom_frame_review',{project_id:x.project.id,workspace_id:x.workspace.id,time_points:TPS,decisions:[{time_point:TPS[0],value:'regenerate',job_id:'job_'+'a'.repeat(32)}]});
  assertError(jobPreview,'INVALID_FRAME_REVIEW');
  assert.equal((await x.store.get('sa_workspaces',{project_id:x.project.id,id:x.workspace.id})).press_drafts?.frame_regenerate,undefined);
  const out=await x.preview(),ticket=out._meta[TICKET],d=x.decisions('keep');
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:[d[0],d[0]]}}),'DUPLICATE_TIME_POINT');
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:[{...d[0],value:'regenerate',job_id:'job_'+'a'.repeat(32)},d[1]]}}),'INVALID_FRAME_REVIEW');
  assert.equal(x.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
});
test('private state and press retain owner, ticket and scopes checks',async()=>{
  const x=await fixture(),ticket=(await x.preview())._meta[TICKET],before=x.reads.length;
  const otherToken=(await issueToken(x.store,{user_id:x.other.id})).access_token;
  assertError(await x.call('get_frame_review_state',{ticket},{...x.headers,'x-storyatom-authorization':'Bearer '+otherToken}),'PRESS_NOT_FROM_WIDGET');
  assert.equal(x.reads.length,before,'wrong owner cannot obtain private media');
  const noMedia=(await issueToken(x.store,{user_id:x.user.id,scopes:['projects:read']})).access_token;
  assertError(await x.call('get_frame_review_state',{ticket},{...x.headers,'x-storyatom-authorization':'Bearer '+noMedia}),'FORBIDDEN_SCOPE');
  const noWrite=(await issueToken(x.store,{user_id:x.user.id,scopes:['projects:read','media:read']})).access_token;
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('keep')}},{...x.headers,'x-storyatom-authorization':'Bearer '+noWrite}),'FORBIDDEN_SCOPE');
  const t=readTicket(SECRET,ticket,x.user.id);
  const expired=issueTicket(SECRET,t,Date.now()-TICKET_TTL_MS-1000);
  assert.equal((await x.call('get_frame_review_state',{ticket:expired})).isError,undefined,'expired signed context remains readable for reconciliation');
  assertError(await x.call('story_atom_press',{ticket:expired,payload:{decisions:x.decisions('keep')}}),'PRESS_NOT_FROM_WIDGET');
  assertError(await x.call('get_frame_review_state',{ticket:ticket+'tampered'}),'PRESS_NOT_FROM_WIDGET');
  assert.equal(x.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
});
test('changed frame media, stale links, or workspace order invalidate the signed snapshot before effects',async()=>{
  for(const change of ['media','stale','order']){
    const x=await fixture(),ticket=(await x.preview())._meta[TICKET];
    if(change==='media')await replaceFrame(x);
    if(change==='stale'){
      const id=x.workspace.time_points[0],row=await x.store.get('sa_time_points',{project_id:x.project.id,id});
      await x.store.update('sa_time_points',{project_id:x.project.id,id},{media:row.media.map(l=>({...l,stale:true}))});
    }
    if(change==='order')await x.store.update('sa_workspaces',{project_id:x.project.id,id:x.workspace.id},{time_points:[...x.workspace.time_points].reverse()});
    const state=await x.call('get_frame_review_state',{ticket});
    assert.equal(state.structuredContent.snapshot_matches,false,change);
    assertError(await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('keep')}}),'FRAME_REVIEW_STALE');
    assert.equal(x.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
  }
});
test('native stale, tagged, internal and non-ready assets do not become reviewable clean previews',async()=>{
  for(const change of ['native-stale','tagged','internal','pending']){
    const x=await fixture();
    if(change==='native-stale')x.catalog.links[0].is_stale=true;
    if(change==='tagged')x.catalog.media[0].variant='tagged';
    if(change==='internal')x.catalog.media[0].metadata.internal=true;
    if(change==='pending')x.catalog.media[0].status='pending';
    const out=await x.preview(),ticket=out._meta[TICKET],view=out._meta[META];
    assert.equal(view.all_ready,false,change);
    const hidden=view.frames.find(f=>f.media_id===x.catalog.media[0].media_id);
    assert.equal(hidden.ready,false);assert.equal(hidden.url,undefined);
    assertError(await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('keep')}}),'FRAME_REVIEW_NOT_READY');
    assert.equal(x.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
  }
});
test('one intent confirmation forwards no jobs, stores canonical choices and never repeats the same review',async()=>{
  const x=await fixture(),ticket=(await x.preview())._meta[TICKET],d=x.decisions('keep');d[0].value='regenerate';
  const out=await x.call('story_atom_press',{ticket,payload:{decisions:d}});
  assert.equal(out.isError,undefined);assert.equal(x.forwards.length,1);
  assert.deepEqual(x.forwards[0].decisions,d);assert.ok(!JSON.stringify(x.forwards[0]).includes('job_id'));
  assert.match(x.forwards[0].press_id,/^press_[a-f0-9]{32}$/);
  const rows=await x.store.list('sa_presses');assert.equal(rows.length,1);assert.equal(rows[0].payload_hash,payloadHash({project_id:x.project.id,workspace_id:x.workspace.id,decisions:d}));
  const state=(await x.call('get_frame_review_state',{ticket})).structuredContent;
  assert.equal(state.submission_state,'confirmed');assert.deepEqual(state.decisions,d);
  await x.call('story_atom_press',{ticket,payload:{decisions:d}});
  assert.equal(x.forwards.length,1);assert.equal((await x.store.list('sa_presses')).length,1);
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('edit')}}),'FRAME_REVIEW_ALREADY_SUBMITTED');
  assert.equal(x.forwards.length,1);
});
test('lost native response reconciles newer canonical decisions without another forward',async()=>{
  const x=await fixture({historicalKeep:true}),ticket=(await x.preview())._meta[TICKET],d=x.decisions('keep');
  x.delivery.mode='lose_after_apply';
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:d}}),'MORPHEUS_UNAVAILABLE');
  assert.equal(x.forwards.length,1);
  const state=(await x.call('get_frame_review_state',{ticket})).structuredContent;
  assert.equal(state.submission_state,'confirmed','new canonical timestamps plus the bound payload recover a lost response');
  assert.deepEqual(state.decisions,d);
  await x.call('story_atom_press',{ticket,payload:{decisions:d}});
  assert.equal(x.forwards.length,1);
});
test('historical Keep or held delivery is not proof of current confirmation and never causes an automatic repeat',async()=>{
  for(const mode of ['lose_before_apply','held']){
    const x=await fixture({historicalKeep:true}),ticket=(await x.preview())._meta[TICKET],d=x.decisions('keep');
    assert.equal((await x.call('get_frame_review_state',{ticket})).structuredContent.submission_state,'not_submitted');
    x.delivery.mode=mode;
    await x.call('story_atom_press',{ticket,payload:{decisions:d}});
    const state=(await x.call('get_frame_review_state',{ticket})).structuredContent;
    assert.equal(state.submission_state,'unknown',mode);
    assert.deepEqual(state.decisions,[]);
    await x.call('story_atom_press',{ticket,payload:{decisions:d}});
    assert.equal(x.forwards.length,1);
  }
});
test('confirmation receipt is bound to stored owner and payload, and replacement media invalidates prior Keep',async()=>{
  for(const invalid of ['owner','hash']){
    const x=await fixture(),ticket=(await x.preview())._meta[TICKET],d=x.decisions('keep');
    await x.call('story_atom_press',{ticket,payload:{decisions:d}});
    const row=(await x.store.list('sa_presses'))[0];
    await x.store.update('sa_presses',{id:row.id},invalid==='owner'?{user_id:x.other.id}:{payload_hash:'f'.repeat(64)});
    assert.notEqual((await x.call('get_frame_review_state',{ticket})).structuredContent.submission_state,'confirmed',invalid);
    assertError(await x.call('story_atom_press',{ticket,payload:{decisions:d}}),'FRAME_REVIEW_ALREADY_SUBMITTED');
    assert.equal(x.forwards.length,1);
  }
  const x=await fixture(),ticket=(await x.preview())._meta[TICKET];
  await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('keep')}});
  await replaceFrame(x);
  const state=(await x.call('get_frame_review_state',{ticket})).structuredContent;
  assert.equal(state.snapshot_matches,false);assert.notEqual(state.submission_state,'confirmed');
  assertError(await x.call('story_atom_press',{ticket,payload:{decisions:x.decisions('keep')}}),'FRAME_REVIEW_STALE');
  assert.equal(x.forwards.length,1);
});

test('legacy frame paid-job tickets retain the existing handoff contract outside the new intent-only preview',async()=>{
  const x=await fixture(),job_id='job_'+'a'.repeat(32),d=[{time_point:TPS[0],value:'regenerate',job_id}];
  const ticket=issueTicket(SECRET,{user_id:x.user.id,project_id:x.project.id,workspace_id:x.workspace.id,action:'frame_regenerate'});
  assert.equal(readTicket(SECRET,ticket,x.user.id).frame_review,undefined);
  x.morpheus.frameReview=async(owner,body)=>{assert.equal(owner,x.user.id);x.forwards.push(body);return {decisions:[]};};
  const result=await x.call('story_atom_press',{ticket,payload:{decisions:d}});
  assert.equal(result.isError,undefined);assert.deepEqual(x.forwards[0].decisions,d);
  assert.equal((await x.store.list('sa_presses')).length,1);
});
