import test from 'node:test';
import assert from 'node:assert/strict';
import {createMediaFixture,literal} from './samo_media_fixture.js';
import {createMediaStorage} from '../src/samo/media_storage.js';
const manifest=(label='fixture')=>({estimate:{amount:2,unit:'credits'},items:[{
 item_key:'media_item_0001',node:'character_evan_mercer',slot:'identity',role:'identity',kind:'image',time_points:['time_point_0001'],rebase:false,
 base_versions:[{node:'character_evan_mercer',version:1}],depends_on:[],
 provider_request:{provider:'higgsfield',tool:'text2image',arguments:{prompt:label},contract_hash:'a'.repeat(64)}
}]});
const approve=(storage,scope,run,suffix)=>storage.approve({...scope,run_id:run.run_id,manifest_hash:run.manifest_hash,manifest_version:run.manifest_version,approval_id:'approval_widget_'+suffix});
test('canonical media persistence uses real PostgreSQL transactions',{timeout:180000},async t=>{
 const fixture=await createMediaFixture();const {scope,query}=fixture;const storage=createMediaStorage({rpc:fixture.rpc});
 try{
  await t.test('no approval means no claim; exact manifest receipt is immutable',async()=>{
   const run=await storage.prepare({...scope,manifest:manifest()});const job=run.jobs[0];
   assert.equal(await storage.claim({...scope,job_id:job.job_id}),null);
   await assert.rejects(approve(storage,scope,{...run,manifest_hash:'b'.repeat(64)},'wrong'),/APPROVAL_MANIFEST_MISMATCH/);
   await approve(storage,scope,run,'first');
   await assert.rejects(query("update public.mw_media_runs set manifest='{}'::jsonb where run_id="+literal(run.run_id)),/IMMUTABLE_MEDIA_REQUEST/);
   const claims=await Promise.all(Array.from({length:4},()=>storage.claim({...scope,job_id:job.job_id})));
   assert.equal(claims.filter(Boolean).length,1);
  });
  await t.test('concurrent requests supersede only queued work and request order selects current',async()=>{
   const runs=await Promise.all(Array.from({length:6},(_,i)=>storage.prepare({...scope,manifest:manifest('request '+i)})));
   const ordered=runs.sort((a,b)=>a.jobs[0].request_order-b.jobs[0].request_order);
   const states=await Promise.all(ordered.map(run=>storage.readRun({...scope,run_id:run.run_id})));
   assert.deepEqual(states.map(run=>run.jobs[0].state),['superseded','superseded','superseded','superseded','superseded','awaiting_approval']);
   const old=ordered.at(-1);await approve(storage,scope,old,'older_running');
   const oldJob=await storage.claim({...scope,job_id:old.jobs[0].job_id});
   await storage.dispatched({...scope,job_id:oldJob.job_id,receipt:{external_id:'provider-old'}});
   const newer=await storage.prepare({...scope,manifest:manifest('newer')});await approve(storage,scope,newer,'newer_running');
   const newerJob=await storage.claim({...scope,job_id:newer.jobs[0].job_id});
   await storage.dispatched({...scope,job_id:newerJob.job_id,receipt:{external_id:'provider-new'}});
   for(const job of [newerJob,oldJob]){
    await storage.result({...scope,job_id:job.job_id,output:{url:'https://provider.example/output'}});
    await storage.complete({...scope,job_id:job.job_id,object:{storage_key:'object_'+job.job_id,content_type:'image/png',byte_length:24,content_hash:'c'.repeat(64)}});
   }
   const selected=await query("select current_media_id from public.mw_media_outputs where project_id='project_media_owner' and node='character_evan_mercer'");
   assert.equal(selected,'media_'+newerJob.job_id);
   const history=JSON.parse(await query("select jsonb_agg(job_id order by request_order) from public.mw_media_versions"));
   assert.deepEqual(history,[oldJob.job_id,newerJob.job_id]);
   await fixture.restart();
   assert.equal((await storage.readRun({...scope,run_id:old.run_id})).jobs[0].state,'completed');
  });
  await t.test('failed prerequisites terminate dependents; supersession stays unflagged',async()=>{
   const dependent=()=>{const value=manifest('Dependency');value.items.push({...structuredClone(value.items[0]),item_key:'media_item_0002',slot:'wardrobe',depends_on:['media_item_0001']});return value;};
   const failed=await storage.prepare({...scope,manifest:dependent()});await approve(storage,scope,failed,'dependency_failure');
   await storage.fail({...scope,job_id:failed.jobs.find(job=>job.item_key==='media_item_0001').job_id,code:'PROVIDER_GENERATION_FAILED'});
   const dependentJob=failed.jobs.find(job=>job.item_key==='media_item_0002');
   assert.equal(await storage.claim({...scope,job_id:dependentJob.job_id}),null);
   assert.equal((await storage.readRun({...scope,run_id:failed.run_id})).jobs.find(job=>job.job_id===dependentJob.job_id).state,'failed');
   const old=await storage.prepare({...scope,manifest:dependent()});await approve(storage,scope,old,'dependency_superseded');
   const count=await query("select count(*) from public.mw_media_deliveries where kind='raise_flag'");
   await storage.prepare({...scope,manifest:manifest('Newest prerequisite')});
   const oldDependent=old.jobs.find(job=>job.item_key==='media_item_0002');
   assert.equal(await storage.claim({...scope,job_id:oldDependent.job_id}),null);
   assert.equal((await storage.readRun({...scope,run_id:old.run_id})).jobs.find(job=>job.job_id===oldDependent.job_id).state,'superseded');
   assert.equal(await query("select count(*) from public.mw_media_deliveries where kind='raise_flag'"),count);
  });
  await t.test('late paid receipts are recoverable and distinct failure deliveries cannot starve',async()=>{
   const run=await storage.prepare({...scope,manifest:manifest('Recover receipt')});await approve(storage,scope,run,'late_receipt');
   const job=await storage.claim({...scope,job_id:run.jobs[0].job_id});
   await storage.fail({...scope,job_id:job.job_id,code:'PROVIDER_DISPATCH_RECONCILIATION_REQUIRED',uncertain:true});
   const recovered=await storage.dispatched({...scope,job_id:job.job_id,receipt:{external_id:'late-observed-receipt'}});
   assert.equal(recovered.state,'running');
   assert.ok((await storage.pending()).some(item=>item.job_id===job.job_id&&item.state==='running'));
   for(let index=0;index<55;index++)await storage.flag({...scope,run_id:run.run_id,job_id:job.job_id,kind:'media_failure',node:job.node,message:'Fixture failure',failure_key:'distinct_failure_'+String(index).padStart(4,'0')});
   const count=await query("select count(*) from public.mw_media_deliveries where job_id="+literal(job.job_id)+" and kind='raise_flag'");
   assert.equal(count,'56');
   await storage.flag({...scope,run_id:run.run_id,job_id:job.job_id,kind:'media_failure',node:job.node,message:'Fixture failure',failure_key:'distinct_failure_0000'});
   assert.equal(await query("select count(*) from public.mw_media_deliveries where job_id="+literal(job.job_id)+" and kind='raise_flag'"),'56');
   const first=await storage.claimDeliveries(50);const firstIds=new Set(first.map(value=>value.delivery_id));
   for(const delivery of first)await storage.finishDelivery({...scope,...delivery,delivered:false});
   const second=await storage.claimDeliveries(50);
   assert.ok(second.some(delivery=>!firstIds.has(delivery.delivery_id)));
  });
  await t.test('completed held links alone trigger the one-minute outage flag',async()=>{
   const other={owner_user_id:'user_media_other',project_id:'project_media_other',workspace_id:scope.workspace_id};
   const run=await storage.prepare({...other,manifest:manifest('Held only')});await approve(storage,other,run,'held_only');
   const job=await storage.claim({...other,job_id:run.jobs[0].job_id});
   await storage.dispatched({...other,job_id:job.job_id,receipt:{external_id:'held-only-provider'}});
   await storage.result({...other,job_id:job.job_id,output:{url:'https://provider.example/held.png'}});
   await storage.complete({...other,job_id:job.job_id,object:{storage_key:'object_'+job.job_id,content_type:'image/png',byte_length:20,content_hash:'e'.repeat(64)}});
   await query("update public.mw_media_service_state set unavailable_since=clock_timestamp()-interval '61 seconds'");
   await storage.availability(false);
   assert.equal(await query("select count(*) from public.mw_media_deliveries where run_id="+literal(run.run_id)+" and payload->>'kind'='story_atom_unavailable'"),'1');
  });
  await t.test('owner, project, workspace, canonical key and service-only boundaries',async()=>{
   const run=await storage.prepare({...scope,manifest:manifest('scope')});
   await assert.rejects(storage.readRun({...scope,owner_user_id:'user_media_other',run_id:run.run_id}),/PROJECT_NOT_FOUND/);
   await assert.rejects(storage.readRun({...scope,workspace_id:'workspace_other',run_id:run.run_id}),/MEDIA_RUN_NOT_FOUND/);
   await assert.rejects(storage.prepare({...scope,manifest:{...manifest(),items:[{...manifest().items[0],item_key:'clip:board_0001'}]}}),/INVALID_MEDIA_ITEM/);
   await assert.rejects(query('select * from public.mw_media_jobs','authenticated'),/permission denied/);
   await assert.rejects(query("select public.mw_media_pending()",'anon'),/permission denied/);
   assert.equal(await query("select count(*) from pg_tables where schemaname='public' and tablename in ('mwcp_projects','mwcp_execution_jobs','mwcp_waves')"),'0');
  });
 }finally{await fixture.close();}
});
