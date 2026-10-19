import test from 'node:test';
import assert from 'node:assert/strict';
import {createMediaFixture,literal} from './samo_media_fixture.js';
import {createMediaStorage} from '../src/samo/media_storage.js';
import {createMediaQueue,freezeMediaManifest} from '../src/samo/media_queue.js';
import {createMediaToolService} from '../src/samo/media_tools.js';

const manifest=(prompt='Authoritative source.',version=1)=>({estimate:{amount:2,unit:'credits'},items:[{
 item_key:'media_item_0001',node:'character_evan_mercer',slot:'identity',role:'identity',kind:'image',time_points:['time_point_0001'],rebase:false,
 base_versions:[{node:'character_evan_mercer',version}],depends_on:[],
 provider_request:{provider:'higgsfield',tool:'text2image',arguments:{prompt},contract_hash:'a'.repeat(64)}
}]});
test('approved background queue and held delivery use PostgreSQL with provider fixtures',{timeout:180000},async t=>{
 const fixture=await createMediaFixture();const {scope,query}=fixture;const storage=createMediaStorage({rpc:fixture.rpc});
 const identity=Object.freeze({owner_user_id:scope.owner_user_id,project_id:scope.project_id});
 const context={identity,project_id:scope.project_id,workspace_id:scope.workspace_id};
 let down=false,loseLinkReply=false,throwRequest=false;
 const calls=[],polls=new Map(),effects=new Map(),deliveries=[],scheduled=[];
 const storyAtom={
  async verifyScope(value){if(down)throw Object.assign(new Error('offline'),{code:'STORY_ATOM_UNAVAILABLE',status:503});return {owner_user_id:value.owner_user_id,project_id:value.project_id};},
  async readWorkspaceMediaContext(){return {project_id:scope.project_id,workspace_id:scope.workspace_id,time_points:[{id:'time_point_0001',source_text:'Verbatim fixture source.'}],genre:{name:'drama',description:'Fixture genre.'}};},
  async linkMedia(envelope){
   if(down)throw Object.assign(new Error('offline'),{status:503});
   deliveries.push(envelope);
   if(!effects.has(envelope.delivery_id))effects.set(envelope.delivery_id,envelope);
   if(loseLinkReply){loseLinkReply=false;throw Object.assign(new Error('reply lost'),{status:503});}
   return {accepted:true,delivery_id:envelope.delivery_id};
  },
  async raiseFlag(envelope){
   if(down)throw Object.assign(new Error('offline'),{status:503});
   if(!effects.has(envelope.delivery_id))effects.set(envelope.delivery_id,envelope);
   return {accepted:true,delivery_id:envelope.delivery_id};
  }
 };
 const provider={
  async request(value){calls.push(value);if(throwRequest)throw new Error('transport reply lost');return {external_id:'provider-'+value.job_id};},
  async poll(value){return polls.get(value.job_id)||{status:'running'};}
 };
 const objects={async persist(value){return {storage_key:value.storage_key,content_type:'image/png',byte_length:24,content_hash:'c'.repeat(64)};}};
 const queue=createMediaQueue({storage,storyAtom,provider,objects,schedule:callback=>scheduled.push(callback)});
 const approve=(run,name)=>queue.approve({...context,run_id:run.run_id,manifest_hash:run.manifest_hash,manifest_version:run.manifest_version,approval_id:'approval_widget_'+name});
 let first,newer;
 try{
  await t.test('prepare and chat/model calls cannot spend; APPROVE returns before background work',async()=>{
   const original=manifest();first=await queue.prepare({...context,manifest:original});
   original.items[0].provider_request.arguments.prompt='Changed after preparation';
   await queue.tick();assert.equal(calls.length,0);
   const service=createMediaToolService({storage});
   assert.deepEqual(service.tools.map(tool=>tool.name),['read_wave']);
   await assert.rejects(service.call('approve',{yes:true},identity),/UNKNOWN_MEDIA_TOOL/);
   await assert.rejects(approve({...first,manifest_hash:'b'.repeat(64)},'mismatch'),/APPROVAL_MANIFEST_MISMATCH/);
   assert.equal(calls.length,0);
   const approved=await approve(first,'first');
   assert.equal(approved.run_id,first.run_id);assert.equal(calls.length,0);assert.equal(scheduled.length,1);
   await Promise.all([queue.tick(),queue.tick()]);
   assert.equal(calls.length,1);
   assert.equal(calls[0].request.arguments.prompt,'Authoritative source.');
   assert.deepEqual(calls[0].request,first.manifest.items[0].provider_request);
   const visible=await service.call('read_wave',{project_id:scope.project_id,workspace_id:scope.workspace_id,run_id:first.run_id},identity);
   assert.equal(visible.structuredContent.jobs[0].state,'running');
   assert.equal(JSON.stringify(visible).includes('provider-'),false);
   assert.equal('estimate' in visible.structuredContent,false);
  });
  await t.test('outage blocks new starts but stores running output and flags after one minute',async()=>{
   newer=await queue.prepare({...context,manifest:manifest('New request.')});await approve(newer,'newer');
   down=true;polls.set(first.jobs[0].job_id,{status:'completed',output:{url:'https://provider.example/verified.png'}});
   await queue.tick();
   assert.equal(calls.length,1);
   const held=await queue.readRun({...context,run_id:first.run_id});
   assert.equal(held.jobs[0].state,'completed');assert.equal(held.media.length,1);assert.equal(held.held_links,1);assert.equal(held.reconnecting,true);
   assert.equal(effects.size,0);
   await query("update public.mw_media_service_state set unavailable_since=clock_timestamp()-interval '61 seconds'");
   await queue.tick();
   const flags=JSON.parse(await query("select jsonb_agg(payload) from public.mw_media_deliveries where kind='raise_flag'"));
   assert.equal(flags[0].kind,'story_atom_unavailable');
  });
  await t.test('lost link reply retries one idempotent receipt; queue resumes when Story Atom returns',async()=>{
   down=false;loseLinkReply=true;
   await queue.tick();assert.equal(calls.length,2);
   assert.equal((await queue.readRun({...context,run_id:first.run_id})).held_links,1);
   const firstDelivery=deliveries[0];
   assert.deepEqual(Object.keys(firstDelivery.payload).sort(),['node','media_id','role','workspace_id','time_point','rebase'].sort());
   assert.equal(firstDelivery.origin_request_version,1);assert.deepEqual(firstDelivery.base_versions,[{node:'character_evan_mercer',version:1}]);assert.equal(firstDelivery.stale,false);assert.equal(firstDelivery.request_order,first.jobs[0].request_order);
   await queue.tick();
   assert.equal((await queue.readRun({...context,run_id:first.run_id})).held_links,0);
   assert.equal(deliveries.filter(item=>item.delivery_id===firstDelivery.delivery_id).length,2);
   assert.equal([...effects.values()].filter(item=>item.delivery_id===firstDelivery.delivery_id).length,1);
   const before=deliveries.length;await queue.tick();assert.equal(deliveries.length,before);
  });
  await t.test('running output survives a base edit as stale; ambiguous paid dispatch never retries',async()=>{
   await query("begin; insert into public.sa_node_versions(project_id,node_id,version,fields,born_from_pending) values ('project_media_owner','character_evan_mercer',2,'{}',true); update public.sa_nodes set current_version=2 where project_id='project_media_owner' and id='character_evan_mercer'; commit;");
   polls.set(newer.jobs[0].job_id,{status:'completed',output:{url:'https://provider.example/new.png'}});
   await queue.tick();
   assert.equal((await queue.readRun({...context,run_id:newer.run_id})).media[0].stale,true);
   assert.equal(deliveries.find(delivery=>delivery.job_id===newer.jobs[0].job_id).stale,true);
   const ambiguous=await queue.prepare({...context,manifest:manifest('Ambiguous request.',2)});await approve(ambiguous,'ambiguous');
   throwRequest=true;await queue.tick();const count=calls.length;
   await queue.tick();await queue.tick();assert.equal(calls.length,count);
   assert.equal((await queue.readRun({...context,run_id:ambiguous.run_id})).jobs[0].state,'uncertain');
   assert.ok([...effects.values()].some(item=>item.payload.kind==='media_failure'));
   await assert.rejects(storage.flag({...scope,owner_user_id:'user_media_other',run_id:ambiguous.run_id,job_id:ambiguous.jobs[0].job_id,kind:'media_failure',node:'character_evan_mercer',message:'Invalid owner'}),/PROJECT_NOT_FOUND/);
  });
  await t.test('workspace deletion leaves core media; untrusted identities and manifest cycles refuse',async()=>{
   await query("update public.sa_workspaces set deleted_at=clock_timestamp() where project_id='project_media_owner'");
   const run=await queue.readRun({...context,run_id:first.run_id});assert.equal(run.media.length,1);
   await assert.rejects(queue.prepare({...context,manifest:manifest('Deleted scope.',2)}),/WORKSPACE_NOT_FOUND/);
   await assert.rejects(queue.readRun({...context,identity:{owner_user_id:'user_media_other'},run_id:first.run_id}),/PROJECT_NOT_FOUND/);
   const cyclic=manifest('',2);cyclic.items[0].depends_on=['media_item_0001'];
   assert.throws(()=>freezeMediaManifest(cyclic),/MEDIA_DEPENDENCY_CYCLE/);
   assert.throws(()=>freezeMediaManifest({...manifest(),approve:true}),/INVALID_MEDIA_MANIFEST/);
  });
 }finally{await queue.stop();await fixture.close();}
});
