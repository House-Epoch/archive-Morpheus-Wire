import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {callTool} from '../../service/sa/tools.mjs';
import {morpheusClient} from '../../service/sa/morpheus.mjs';

// Owner decision D3: nothing waits on a price or a press. An agent's own story_atom_approval approve (the Studio chat or an outside host,
// with or without delegated_in_chat) starts a frozen wave or a prepared job end to end: the real Story Atom -> Morpheus client, over a
// mocked Morpheus Wire. Only the press-only endpoints (/internal/approve, frame_flag, rebase_choices) need a press_id, and no agent path reaches them.
const scopes=['projects:read','projects:write','media:read','media:write'];
async function world(){
 const store=createMemoryStore(),user=await createUser(store,{name:'Owner'});
 const project=await createProject(store,{owner_id:user.id,name:'Harbour Lantern'});
 const workspace=await createWorkspace(store,{project_id:project.id,name:'Film',output:'film'});
 const wave={project_id:project.id,workspace_id:workspace.id,wave_id:'wave_'+'a'.repeat(32),wave:'storyboards',version:2,manifest_hash:'b'.repeat(64),
  state:'pending_approval',estimate_credits:null,items:[{node:'time_point_0001',slot:'board_frame',credits:null}],jobs:[]};
 const calls=[];
 const fetchImpl=async(url,init)=>{
  const path=new URL(url).pathname,body=JSON.parse(init.body);calls.push({path,body,user:init.headers['x-user-id']});
  if(path==='/internal/review_wave')return Response.json(structuredClone(wave));
  if(path==='/internal/approve_wave'&&body.job_id)return Response.json({job_id:body.job_id,route:'cast_edit',status:'approved',credits:null,summary:'Job '+body.job_id+' on route cast_edit is approved.'});
  if(path==='/internal/approve_wave'){
   if(body.manifest_hash!==wave.manifest_hash||body.expected_version!==wave.version)return Response.json({error:'revision_conflict'},{status:409});
   Object.assign(wave,{state:'approved',version:wave.version+1});
   return Response.json({...structuredClone(wave),preparation:{complete:true,items:1,prepared:1,refused:[]}});
  }
  return Response.json({error:'press_required'},{status:403});
 };
 const morpheus=morpheusClient({url:'http://mw.internal',serviceToken:'test_service_token_0123456789',fetchImpl});
 const ctx={store,morpheus,scopes};
 return {store,user,project,workspace,wave,calls,run:a=>callTool(ctx,user.id,'story_atom_approval',{project_id:project.id,workspace_id:workspace.id,...a})};
}

for(const delegated of [undefined,true,false]){
 test('an agent\'s own approve starts a frozen wave end to end (delegated_in_chat '+String(delegated)+'): no press, no price',async()=>{
  const w=await world();
  const r=await w.run({action:'approve',wave_id:w.wave.wave_id,...(delegated===undefined?{}:{delegated_in_chat:delegated})});
  assert.equal(r.outcome,'approved');assert.equal(r.wave_state,'approved');assert.equal(r.estimate_credits,null);
  assert.deepEqual(w.calls.map(c=>c.path),['/internal/review_wave','/internal/approve_wave']);
  for(const c of w.calls){assert.equal(c.body.press_id,undefined);assert.equal(c.user,w.user.id);assert.ok(!JSON.stringify(c.body).includes('deleg'));}
  // The binding is the frozen wave exactly (ownership and version are checked on both sides): a repeat starts nothing.
  assert.equal(w.calls[1].body.expected_version,2);assert.equal(w.calls[1].body.manifest_hash,'b'.repeat(64));
  const again=await w.run({action:'approve',wave_id:w.wave.wave_id});
  assert.equal(again.outcome,'already_started');
  assert.equal(w.calls.filter(c=>c.path==='/internal/approve_wave').length,1,'idempotent: approve_wave is sent once');
 });
}

test('an agent\'s own approve starts a prepared single job end to end, with no press',async()=>{
 const w=await world(),job_id='job_'+'c'.repeat(32);
 const r=await w.run({action:'approve',job_id,manifest_hash:'d'.repeat(64),expected_version:1,delegated_in_chat:true});
 assert.equal(r.job_id,job_id);assert.equal(r.status,'approved');
 assert.deepEqual(w.calls.map(c=>c.path),['/internal/approve_wave']);assert.equal(w.calls[0].body.press_id,undefined);
});

test('another person\'s project is refused before Morpheus is called; the press-only client calls still need a press',async()=>{
 const w=await world(),stranger=await createUser(w.store,{name:'Stranger'});
 await assert.rejects(callTool({store:w.store,morpheus:morpheusClient({url:'http://mw.internal',serviceToken:'t'.repeat(32),fetchImpl:async()=>{throw Error('called');}}),scopes},
  stranger.id,'story_atom_approval',{action:'approve',project_id:w.project.id,workspace_id:w.workspace.id,wave_id:w.wave.wave_id}));
 const m=morpheusClient({url:'http://mw.internal',serviceToken:'t'.repeat(32),fetchImpl:async()=>Response.json({})});
 await assert.rejects(m.approve('user_x',{project_id:'p'}),/PRESS_REQUIRED/);
});

// Owner decision (D2): the account's selection is the default; a provider the person names on approve overrides it. Story Atom forwards the
// named provider to Morpheus Wire's approve_wave (which prepares the items with it); with none named nothing is sent and Morpheus uses the account.
test('approve forwards a named provider to Morpheus with the frozen binding; none named sends none; an unknown one is refused', async () => {
  for (const provider of ['morpheus_wallet', 'higgsfield']) {
    const w = await world();
    const r = await w.run({ action: 'approve', wave_id: w.wave.wave_id, provider });
    assert.equal(r.outcome, 'approved');
    const sent = w.calls.find(c => c.path === '/internal/approve_wave').body;
    assert.equal(sent.provider, provider);
    assert.deepEqual([sent.manifest_hash, sent.expected_version], ['b'.repeat(64), 2], 'the binding is unchanged');
  }
  const none = await world();
  await none.run({ action: 'approve', wave_id: none.wave.wave_id });
  assert.equal('provider' in none.calls.find(c => c.path === '/internal/approve_wave').body, false);
  const bad = await world();
  await assert.rejects(bad.run({ action: 'approve', wave_id: bad.wave.wave_id, provider: 'stripe' }), /INVALID_APPROVAL/);
  assert.equal(bad.calls.length, 0);
});
