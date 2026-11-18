import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import postgres from 'postgres';
import {createRuntimeDispatcher,createRuntimeClient,startHttpServer} from '../src/hosts/index.mjs';
import {createHookRegistry} from '../src/hooks/registry.mjs';
import {createHookDispatcher} from '../src/hooks/dispatcher.mjs';
import {withRuntimeTx,insertOutboxEventInTx,listPendingOutboxEvents,deliverPendingOutbox} from '../src/application/runs/index.mjs';

// Disposable loopback ports authorized for destructive lifecycle proofs: 57422 plus
// any listed in RUNTIME_LIFECYCLE_AUTHORIZED_PORTS by the operator who created them.
const AUTHORIZED_PORTS=new Set(['57422',...(process.env.RUNTIME_LIFECYCLE_AUTHORIZED_PORTS??'').split(',').map(s=>s.trim()).filter(Boolean)]);
const port=process.env.RUNTIME_LIFECYCLE_TEST_PORT;
if(port&&!AUTHORIZED_PORTS.has(port))throw new Error('Lifecycle proof only accepts an authorized isolated port');
const authorized=!!port&&AUTHORIZED_PORTS.has(port);
const command=(projectId,requestId)=>({contract:'runtime.command/1',contractVersion:'1.0.0',projectId,requestId,operation:'story.patchCard',payload:{fixture:'local-only write'}});

test('ordinary public writes deliver post-commit hooks once; reads never fabricate turn-ended',async()=>{
 const ownerAuthId=crypto.randomUUID(),projectId='memory_lifecycle';let writes=0,commits=0,deliveries=0,ended=0;
 const registry=createHookRegistry({compositionHandlers:{
  'morpheus.builtin.receipt_committed.record':async()=>{commits++;return {outcome:'continue'};},
  'morpheus.builtin.receipt_delivered.delivery':async()=>{deliveries++;return {outcome:'continue'};},
  'morpheus.builtin.turn_ended.advisory':async()=>{ended++;return {outcome:'observed'};},
 }});
 const dispatcher=createRuntimeDispatcher({hookRegistry:registry,domainHandlers:{'story.patchCard':async()=>{writes++;return {data:{saved:true}};}}});
 const auth={ownerAuthId,principalId:ownerAuthId,projectId};
 const results=await Promise.all([dispatcher.dispatch(command(projectId,'one'),auth),dispatcher.dispatch(command(projectId,'one'),auth)]);
 assert.deepEqual(results.map(x=>x.outcome).sort(),['applied','unchanged']);assert.equal(writes,1);assert.equal(commits,1);assert.equal(deliveries,1);
 const read=await dispatcher.dispatch({...command(projectId,'read'),operation:'runtime.capabilities',payload:{}},auth);assert.equal(read.outcome,'applied');assert.equal(ended,0);assert.equal(commits,1);
 const observation=await dispatcher.dispatch({...command(projectId,'no-session'),operation:'agent.reportEvent',payload:{runId:'missing',sessionId:'missing',kind:'turn_ended'}},auth);assert.equal(observation.outcome,'blocked');assert.equal(ended,0);
});

test('a telemetry observer fault cannot override required guard or committed receipt outcomes',async()=>{
 const registry=createHookRegistry();const dispatcher=createRuntimeDispatcher({hookRegistry:registry,onTelemetryEvent:async()=>{throw new Error('fixture telemetry sink unavailable');},domainHandlers:{'story.patchCard':async()=>({data:{saved:true}})}});
 const ownerAuthId=crypto.randomUUID(),projectId='telemetry_fixture';const result=await dispatcher.dispatch(command(projectId,'write'),{ownerAuthId,projectId});assert.equal(result.outcome,'applied',JSON.stringify(result));
 assert.ok(dispatcher.lifecycleDiagnostics.size>0);assert.equal([...dispatcher.lifecycleDiagnostics.values()][0].wireReport.code,'telemetry_observer_error');
});

test('durable public command recovery never repeats an owner write after required post-commit failure',{skip:!authorized},async()=>{
 const sql=postgres({host:'127.0.0.1',port:Number(port),database:'postgres',username:'postgres',password:'postgres',connect_timeout:3,max:4});
 const ownerAuthId=crypto.randomUUID(),projectId='lifecycle_'+crypto.randomUUID().replaceAll('-','');let fault=true,currentRevision=1,commitCalls=0,deliveredCalls=0;
 const registry=createHookRegistry({compositionHandlers:{
  'morpheus.builtin.receipt_committed.record':async()=>{commitCalls++;if(fault)throw new Error('fixture required record unavailable');return {outcome:'continue'};},
  'morpheus.builtin.receipt_delivered.delivery':async()=>{deliveredCalls++;return {outcome:'continue'};},
 }});
 const dispatcher=createRuntimeDispatcher({sql,hookRegistry:registry,masterKey:crypto.randomBytes(32)});
 const auth=()=>({ownerAuthId,principalId:ownerAuthId,projectId,currentAggregateRevision:currentRevision});
 const http=await startHttpServer({dispatcher,authenticateRequest:async()=>auth()});
 try{
  const client=createRuntimeClient({baseUrl:http.baseUrl,authContext:{ownerAuthId,projectId}});
  const input={provider:'higgsfield_api_key',authMode:'api_key',plaintextSecret:'local-fixture-never-provider-1234'};
  const options={requestId:'saved_command',expectedRevision:1};
  const first=await client.connections.set(input,options);assert.equal(first.outcome,'applied',JSON.stringify(first));assert.equal(commitCalls,1);assert.equal(deliveredCalls,0);
  const pending=await listPendingOutboxEvents(sql,{projectId,ownerAuthId});assert.equal(pending.length,1);assert.equal(pending[0].commitHookPending,true);
  const receiptId='lifecycle_diag_'+pending[0].eventId;
  const diagnostic=await client.hooks.readReceipt(receiptId,{requestId:'read_diag'});assert.equal(diagnostic.outcome,'applied');assert.equal(diagnostic.data.committedPreserved,true);assert.equal(diagnostic.data.report.contract,'runtime.failure_report/1');
  const [before]=await sql`SELECT connection_id,ciphertext_b64 FROM studio_private.user_connections WHERE owner_auth_id=${ownerAuthId}::uuid AND provider='higgsfield_api_key'`;
  fault=false;currentRevision=9;const replay=await client.connections.set(input,options);assert.equal(replay.outcome,'unchanged',JSON.stringify(replay));assert.equal(commitCalls,2);assert.equal(deliveredCalls,1);
  const [after]=await sql`SELECT connection_id,ciphertext_b64 FROM studio_private.user_connections WHERE owner_auth_id=${ownerAuthId}::uuid AND provider='higgsfield_api_key'`;
  assert.equal(after.connection_id,before.connection_id);assert.equal(after.ciphertext_b64,before.ciphertext_b64,'recovery must not reencrypt or rerun the owner write');assert.equal((await listPendingOutboxEvents(sql,{projectId,ownerAuthId})).length,0);
  const replayAgain=await client.connections.set(input,options);assert.equal(replayAgain.outcome,'unchanged');assert.equal(deliveredCalls,1);
 }finally{await http.close();await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id=${projectId}`;await sql`DELETE FROM studio_private.user_connections WHERE owner_auth_id=${ownerAuthId}::uuid`;await sql.end();}
});

test('required delivery retry after consumer acknowledgement never calls the consumer twice',{skip:!authorized},async()=>{
 const sql=postgres({host:'127.0.0.1',port:Number(port),database:'postgres',username:'postgres',password:'postgres',connect_timeout:3,max:2});
 const ownerAuthId=crypto.randomUUID(),projectId='lifecycle_ack_'+crypto.randomUUID().replaceAll('-','');let consumerEffects=0,hookEffects=0,fault=true;
 const hookDispatcher=createHookDispatcher({sql,registry:createHookRegistry({compositionHandlers:{'morpheus.builtin.receipt_delivered.delivery':async()=>{hookEffects++;if(fault)throw new Error('fixture post-ack hook unavailable');return {outcome:'continue'};}}})});
 try{
  const {event}=await withRuntimeTx(sql,ownerAuthId,tx=>insertOutboxEventInTx(tx,{projectId,ownerAuthId,aggregateId:'fixture',eventType:'fixture.saved',payload:{runId:'fixture'}}));
  const options={sql,hookDispatcher,projectId,ownerAuthId,consumerName:'lifecycle_fixture_'+projectId,deliverFn:async()=>{consumerEffects++;}};
  const failed=await deliverPendingOutbox(options);assert.equal(failed.pendingCount,1);assert.equal(failed.deferred[0].consumerAcknowledged,true);assert.equal(consumerEffects,1);assert.equal(hookEffects,3);
  const [pending]=await listPendingOutboxEvents(sql,{projectId,ownerAuthId});assert.ok(pending.deliveredAt);assert.equal(pending.deliveryHookPending,true);
  fault=false;const recovered=await deliverPendingOutbox({...options,maxAttempts:1});assert.equal(recovered.pendingCount,0);assert.equal(consumerEffects,1);assert.equal(hookEffects,4);
  const [row]=await sql`SELECT payload FROM runtime_private.hook_receipts WHERE receipt_id=${'outbox_'+event.eventId}`;assert.equal(row.payload.deliveryHookPending,false);
 }finally{await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE owner_auth_id=${ownerAuthId}::uuid`;await sql.end();}
});

test('only persisted observations of an owned actual session emit turn-ended; advisory failure preserves the run',{skip:!authorized},async()=>{
 const sql=postgres({host:'127.0.0.1',port:Number(port),database:'postgres',username:'postgres',password:'postgres',connect_timeout:3,max:2});
 const ownerAuthId=crypto.randomUUID(),projectId='lifecycle_turn_'+crypto.randomUUID().replaceAll('-','');let ended=0;
 const dispatcher=createRuntimeDispatcher({sql,masterKey:crypto.randomBytes(32),hookRegistry:createHookRegistry({compositionHandlers:{'morpheus.builtin.turn_ended.advisory':async()=>{ended++;throw new Error('fixture advisory unavailable');}}})});
 const client=createRuntimeClient({dispatcher,authContext:{ownerAuthId,principalId:ownerAuthId,projectId}});
 try{
  const started=await client.runs.start({objective:'local lifecycle fixture',mode:'offline',steps:[]},{requestId:'start'});assert.equal(started.outcome,'applied',JSON.stringify(started));const runId=started.data.run.runId;
  const sessionId='session_'+crypto.randomUUID();const attached=await client.agents.attachSession({runId,sessionId,agentName:'fixture_agent',provider:'external',hostGeneration:1},{requestId:'attach'});assert.equal(attached.outcome,'applied',JSON.stringify(attached));assert.equal(ended,0);
  const input={runId,sessionId,kind:'turn_ended',detail:{exitCode:0,hostGeneration:1}};
  const observation=await client.agents.reportEvent(input,{requestId:'actual_turn'});assert.equal(observation.outcome,'applied',JSON.stringify(observation));assert.equal(ended,1);
  const [run]=await sql`SELECT status FROM runtime_private.runs WHERE run_id=${runId}`;assert.equal(run.status,'running');
  const [event]=await sql`SELECT payload FROM runtime_private.hook_receipts WHERE project_id=${projectId} AND hook_name='runtime.outbox' AND payload->>'eventType'='agent.turn.ended'`;assert.equal(event.payload.payload.event.kind,'turn_ended');assert.equal(event.payload.turnEndHookPending,false);
  const replay=await client.agents.reportEvent(input,{requestId:'actual_turn'});assert.equal(replay.outcome,'unchanged');assert.equal(ended,1);
  const stale=await client.agents.reportEvent({...input,detail:{hostGeneration:0}},{requestId:'stale_host'});assert.equal(stale.outcome,'blocked');assert.equal(stale.error.code,'stale_session_generation');assert.equal(ended,1);
  const missing=await client.agents.reportEvent({...input,sessionId:'foreign_session'},{requestId:'foreign'});assert.equal(missing.outcome,'blocked');assert.equal(ended,1);
  const lost=await client.agents.reportEvent({...input,kind:'session_lost'},{requestId:'host_lost'});assert.equal(lost.outcome,'applied');assert.equal(ended,1,'session loss is not a fabricated completed turn');
 }finally{await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.agent_sessions WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.runs WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE owner_auth_id=${ownerAuthId}::uuid`;await sql.end();}
});

test('cancel required admission blocks effects while committed cleanup-hook faults never repeat host stops',{skip:!authorized},async()=>{
 const sql=postgres({host:'127.0.0.1',port:Number(port),database:'postgres',username:'postgres',password:'postgres',connect_timeout:3,max:2});
 const ownerAuthId=crypto.randomUUID(),projectId='lifecycle_cancel_'+crypto.randomUUID().replaceAll('-','');let preFault=true,postFault=true,stops=0,cleanups=0;
 const dispatcher=createRuntimeDispatcher({sql,masterKey:crypto.randomBytes(32),adapters:{hostStopFn:async()=>{stops++;return {state:'stopped'};},cleanupFn:async()=>{cleanups++;}},
  hookRegistry:createHookRegistry({compositionHandlers:{
   'morpheus.builtin.cancel_requested.record':async()=>{if(preFault)throw new Error('fixture required cancel record unavailable');return {outcome:'continue'};},
   'morpheus.builtin.session_detaching.cleanup':async()=>{if(postFault)throw new Error('fixture post-cleanup record unavailable');return {outcome:'continue'};},
  }})});
 const client=createRuntimeClient({dispatcher,authContext:{ownerAuthId,principalId:ownerAuthId,projectId}});
 try{
  const started=await client.runs.start({objective:'local cancellation lifecycle fixture',mode:'offline',steps:[]},{requestId:'start'});const runId=started.data.run.runId;
  const input={runId,ownedTempHandles:[{id:'owned_fixture_handle',kind:'temporary'}]};
  const blocked=await client.runs.requestCancel(input,{requestId:'cancel_preblocked'});assert.equal(blocked.outcome,'blocked');assert.equal(stops,0);assert.equal(cleanups,0);
  const [before]=await sql`SELECT status FROM runtime_private.runs WHERE run_id=${runId}`;assert.equal(before.status,'running');
  preFault=false;const cancelled=await client.runs.requestCancel(input,{requestId:'cancel_saved'});assert.equal(cancelled.outcome,'applied',JSON.stringify(cancelled));assert.equal(stops,1);assert.equal(cleanups,1);
  const pending=await listPendingOutboxEvents(sql,{projectId,ownerAuthId});assert.ok(pending.some(x=>x.eventType==='run.cancelReconciled'&&x.postHookPending));
  postFault=false;const replay=await client.runs.requestCancel(input,{requestId:'cancel_saved'});assert.equal(replay.outcome,'unchanged');assert.equal(stops,1);assert.equal(cleanups,1);
  assert.equal((await listPendingOutboxEvents(sql,{projectId,ownerAuthId})).length,0,'public receipt replay repairs related lifecycle work without repeating host effects');
 }finally{await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.checkpoints WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.runs WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id=${projectId}`;await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE owner_auth_id=${ownerAuthId}::uuid`;await sql.end();}
});
