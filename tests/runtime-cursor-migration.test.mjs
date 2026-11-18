import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import postgres from 'postgres';
import {withRuntimeTx,insertOutboxEventInTx,listPendingOutboxEvents,applyInboxEvent,deliverPendingOutbox} from '../src/application/runs/index.mjs';
import {createHookDispatcher,createHookRegistry} from '../src/hooks/index.mjs';
import {upsertOutboxDeliveryCursor} from '../src/observability/trace-and-report.mjs';
// Disposable loopback ports authorized for destructive lifecycle proofs: 57422 plus
// any listed in RUNTIME_LIFECYCLE_AUTHORIZED_PORTS by the operator who created them.
const AUTHORIZED_PORTS=new Set(['57422',...(process.env.RUNTIME_LIFECYCLE_AUTHORIZED_PORTS??'').split(',').map(s=>s.trim()).filter(Boolean)]);
const requested=process.env.RUNTIME_LIFECYCLE_TEST_PORT;
if(requested&&!AUTHORIZED_PORTS.has(requested))throw new Error('Cursor migration proof only accepts an authorized disposable port');
const authorized=!!requested&&AUTHORIZED_PORTS.has(requested);
const configuration={host:'127.0.0.1',port:Number(requested||57422),database:'postgres',username:'postgres',password:'postgres',connect_timeout:3,max:2};

test('0008 preserves unknown legacy progress without seeding it into any owner/project cursor',{skip:!authorized},async()=>{
 const admin=postgres(configuration);let isolated;
 const name='runtime_cursor_proof_'+crypto.randomUUID().replaceAll('-','');
 assert.match(name,/^runtime_cursor_proof_[a-f0-9]{32}$/);
 const ownerA=crypto.randomUUID(),ownerB=crypto.randomUUID(),legacyEvent=crypto.randomUUID();
 try{
  await admin.unsafe('CREATE DATABASE "'+name+'"');isolated=postgres({...configuration,database:name});
  await isolated.unsafe(`CREATE SCHEMA runtime_private; CREATE TABLE runtime_private.outbox_delivery_cursors(consumer_name text NOT NULL,producer_domain text NOT NULL,owner_auth_id uuid NOT NULL,last_event_id uuid,last_delivered_at timestamptz,updated_at timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(consumer_name,producer_domain))`);
  await isolated`INSERT INTO runtime_private.outbox_delivery_cursors(consumer_name,producer_domain,owner_auth_id,last_event_id) VALUES('continuation','runtime',${ownerA}::uuid,${legacyEvent}::uuid)`;
  await assert.rejects(isolated`INSERT INTO runtime_private.outbox_delivery_cursors(consumer_name,producer_domain,owner_auth_id,last_event_id) VALUES('continuation','runtime',${ownerB}::uuid,${crypto.randomUUID()}::uuid)`,{code:'23505'});
  const migration=await fs.readFile(new URL('../migrations/0008_runtime_outbox_cursor_tenant.sql',import.meta.url),'utf8');
  await isolated.unsafe(migration);await isolated.unsafe(migration);
  const [legacy]=await isolated`SELECT * FROM runtime_private.outbox_delivery_cursors WHERE project_id='__legacy_unscoped__'`;
  assert.equal(legacy.owner_auth_id,ownerA);assert.equal(legacy.last_event_id,legacyEvent);
  const [empty]=await isolated`SELECT count(*)::integer AS count FROM runtime_private.outbox_delivery_cursors WHERE project_id IN ('p1','p2')`;assert.equal(empty.count,0,'legacy watermark must not be projected into either project');
  for(const [owner,project]of [[ownerA,'p1'],[ownerA,'p2'],[ownerB,'p1']])await isolated`INSERT INTO runtime_private.outbox_delivery_cursors(consumer_name,producer_domain,owner_auth_id,project_id,last_event_id) VALUES('continuation','runtime',${owner}::uuid,${project},${crypto.randomUUID()}::uuid)`;
  const [count]=await isolated`SELECT count(*)::integer AS count FROM runtime_private.outbox_delivery_cursors`;assert.equal(count.count,4);
  const [merged]=await isolated`SELECT count(*)::integer AS count FROM runtime_private.outbox_delivery_cursors WHERE consumer_name='continuation' AND producer_domain='runtime'`;assert.equal(merged.count,4,'legacy key rollback would merge distinct progress and is not safe');
 }finally{
  if(isolated)await isolated.end();
  if(!/^runtime_cursor_proof_[a-f0-9]{32}$/.test(name)||configuration.host!=='127.0.0.1'||!AUTHORIZED_PORTS.has(String(configuration.port)))throw new Error('unsafe migration proof cleanup');
  await admin.unsafe('DROP DATABASE IF EXISTS "'+name+'"');await admin.end();
 }
});

test('same-owner two-project and different-owner delivery remain isolated; cursors never filter pending events',{skip:!authorized},async()=>{
 const sql=postgres(configuration),ownerA=crypto.randomUUID(),ownerB=crypto.randomUUID(),prefix='cursor_scope_'+crypto.randomUUID().replaceAll('-','');
 const project1=prefix+'_one',project2=prefix+'_two',consumerName='shared_continuation';
 const contexts=[{ownerAuthId:ownerA,projectId:project1},{ownerAuthId:ownerA,projectId:project2},{ownerAuthId:ownerB,projectId:project1}];
 const hooks=createHookDispatcher({sql,registry:createHookRegistry()});
 try{
  const events=[];
  for(const ctx of contexts){
   const {event}=await withRuntimeTx(sql,ctx.ownerAuthId,tx=>insertOutboxEventInTx(tx,{...ctx,aggregateId:'fixture',eventType:'fixture.scope',payload:{runId:'fixture'}}));events.push(event);
   await upsertOutboxDeliveryCursor(sql,{...ctx,consumerName,producerDomain:'runtime',lastEventId:crypto.randomUUID()});
   assert.deepEqual((await listPendingOutboxEvents(sql,ctx)).map(x=>x.eventId),[event.eventId]);
  }
  const first=await deliverPendingOutbox({sql,hookDispatcher:hooks,consumerName,...contexts[0]});assert.equal(first.pendingCount,0);
  assert.equal((await listPendingOutboxEvents(sql,contexts[0])).length,0);
  assert.deepEqual((await listPendingOutboxEvents(sql,contexts[1])).map(x=>x.eventId),[events[1].eventId]);assert.deepEqual((await listPendingOutboxEvents(sql,contexts[2])).map(x=>x.eventId),[events[2].eventId]);
  const denied=await applyInboxEvent(sql,{...contexts[2],consumerName,producerDomain:'runtime',eventId:events[0].eventId,payloadDigest:events[0].payloadDigest,eventPayload:events[0].payload});assert.equal(denied.ok,false);assert.equal(denied.code,'cross_project_inbox_collision');
  for(const ctx of contexts.slice(1))assert.equal((await deliverPendingOutbox({sql,hookDispatcher:hooks,consumerName,...ctx})).pendingCount,0);
  const rows=await sql`SELECT owner_auth_id,project_id,last_event_id FROM runtime_private.outbox_delivery_cursors WHERE consumer_name=${consumerName} AND project_id IN (${project1},${project2})`;assert.equal(rows.length,3);
  for(const [index,ctx]of contexts.entries())assert.equal(rows.find(row=>row.owner_auth_id===ctx.ownerAuthId&&row.project_id===ctx.projectId).last_event_id,events[index].eventId);
 }finally{await sql`DELETE FROM runtime_private.hook_receipts WHERE project_id IN (${project1},${project2})`;await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE owner_auth_id IN (${ownerA}::uuid,${ownerB}::uuid)`;await sql.end();}
});
