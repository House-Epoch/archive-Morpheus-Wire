import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import { afterAll,beforeAll,describe,expect,it } from 'vitest';
import { createMutationService,DomainError } from './core.js';
import { registerOperationControlRoutes } from './operation-controls.js';

// Isolated PostgreSQL/HTTP tests. These fixtures never enter MW2's real database.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql {
 const sql:any=(parts:string|TemplateStringsArray,...values:any[])=>{
  if(typeof parts==='string')return {identifier:`"${parts}"`};
  const params:any[]=[];let query=parts[0]??'';
  values.forEach((v,i)=>{if(v&&typeof v==='object'&&'identifier'in v)query+=v.identifier;else{params.push(v);query+=`$${params.length}`;}query+=parts[i+1]??'';});
  return client.query(query,params).then((r:any)=>r.rows);
 };
 sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;
}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()});
const user='40000000-0000-4000-8000-000000000001',other='40000000-0000-4000-8000-000000000002';
let accountId:string,otherAccount:string,projectId:string,revision:string;
async function one(query:string,params:unknown[]=[]) {return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
async function job(status='queued',hold=0.5) {
 const id=randomUUID(),lease=randomUUID();
 await embedded.query("insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values($1,$2,$3,'knowledge.analyze',$4,repeat('a',64),$5,gen_random_uuid(),$6)",[id,accountId,projectId,id,status,JSON.stringify({expected_project_revision_id:revision,max_cost_usd:hold})]);
 const queued=await one('insert into mw2_private.jobs(account_id,operation_id,kind,status,lease_token,lease_until) values($1,$2,\'knowledge.analyze\',$3,$4,now()+interval \'60 seconds\') returning id',[accountId,id,status,lease]);
 await embedded.query('insert into mw2_private.provider_reservations(account_id,operation_id,held_usd) values($1,$2,$3)',[accountId,id,hold]);
 await embedded.query('update mw2_private.provider_budgets set held_usd=held_usd+$1 where account_id=$2',[hold,accountId]);
 return {id,jobId:queued.id,lease};
}
async function control(id:string,action:string,status:string,actor=user) {
 return app.inject({method:'POST',url:`/api/operations/${id}/${action}`,headers:{'idempotency-key':randomUUID(),'x-unit-actor':actor},payload:{expected_status:status}});
}
beforeAll(async()=>{
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
 grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const name of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919190823_provider_reservation_recovery.sql','20260919192133_platform_accounts_library_governance.sql','20260919194935_operation_controls_notifications.sql','20260920210000_evening_notifications_purge.sql'])await embedded.exec(await readFile(new URL(`../../../supabase/migrations/${name}`,import.meta.url),'utf8'));
 await embedded.query('insert into auth.users values($1),($2)',[user,other]);
 accountId=(await one("insert into accounts(user_id,display_name) values($1,'Unit operator') returning id",[user])).id;
 otherAccount=(await one("insert into accounts(user_id,display_name) values($1,'Other unit operator') returning id",[other])).id;
 const project=await one("insert into projects(account_id,name) values($1,'Unit operation story') returning id,revision_id",[accountId]);projectId=project.id;revision=project.revision_id;
 await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,10,'Isolated test allowance')",[accountId]);
 app.setErrorHandler((error,_req,reply)=>reply.code(error instanceof DomainError?error.status:500).send({error:error instanceof DomainError?error.code:'unexpected_test_error'}));
 app.register(async secured=>registerOperationControlRoutes(secured,{db,actor:req=>String(req.headers['x-unit-actor']??user),account:async id=>({id:id===user?accountId:otherAccount,display_name:'Unit account',status:'active'}),mutate:createMutationService(db)}),{prefix:'/api'});
 await app.ready();
});
afterAll(async()=>{await app.close();await embedded.close();});
describe('durable operation controls and notification evidence',()=>{
 it('pauses and resumes undispatched work without releasing or expanding approval',async()=>{
  const op=await job();expect((await control(op.id,'pause','queued')).statusCode).toBe(200);
  expect((await one('select status from operations where id=$1',[op.id])).status).toBe('paused');
  expect((await one('select held_usd::text as held from mw2_private.provider_reservations where operation_id=$1',[op.id])).held).toBe('0.500000');
  expect((await control(op.id,'resume','paused')).statusCode).toBe(200);
  expect((await one('select status from operations where id=$1',[op.id])).status).toBe('queued');
  expect((await one('select count(*)::int as count from mw2_private.provider_calls where operation_id=$1',[op.id])).count).toBe(0);
 });
 it('rejects stale controls and cross-account cancellation',async()=>{
  const op=await job();expect((await control(op.id,'cancel','running')).statusCode).toBe(409);
  expect((await control(op.id,'cancel','queued',other)).statusCode).toBe(404);
  expect((await one('select status from operations where id=$1',[op.id])).status).toBe('queued');
 });
 it('cancels queued work and releases only its unused allowance',async()=>{
  const op=await job();expect((await control(op.id,'cancel','queued')).statusCode).toBe(200);
  expect((await one('select status from mw2_private.jobs where id=$1',[op.jobId])).status).toBe('cancelled');
  expect((await one('select held_usd::text as held from mw2_private.provider_reservations where operation_id=$1',[op.id])).held).toBe('0.000000');
  expect((await one('select count(*)::int as count from public.ledger_entries')).count).toBe(0);
 });
 it('fences cancelled publication while preserving uncertain provider holds',async()=>{
  const op=await job('running');
  const call=await one("insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status) values($1,$2,'unit','unit-adapter','unit-model',repeat('b',64),'dispatching') returning id",[accountId,op.id]);
  expect((await control(op.id,'pause','running')).statusCode).toBe(409);
  const cancelled=await control(op.id,'cancel','running');expect(cancelled.statusCode).toBe(200);expect(cancelled.json().provider_execution).toBe('may_still_be_running');
  expect((await one('select held_usd::text as held from mw2_private.provider_reservations where operation_id=$1',[op.id])).held).toBe('0.500000');
  expect((await one("select mw2_private.finish_job($1,$2,'{}') as finished",[op.jobId,op.lease])).finished).toBe(false);
  const request=await app.inject({method:'POST',url:`/api/operations/${op.id}/reconciliation`,headers:{'idempotency-key':randomUUID()},payload:{note:'Please reconcile the uncertain unit provider attempt.'}});
  expect(request.statusCode).toBe(200);expect(request.json().reconciliation.state).toBe('awaiting_provider_evidence');
  const before=(await one('select spent_usd::text as spent from mw2_private.provider_budgets where account_id=$1',[accountId])).spent;
  await embedded.query("update mw2_private.provider_calls set status='completed',estimated_cost_usd=0.125 where id=$1",[call.id]);
  expect((await one('select held_usd::text as held from mw2_private.provider_reservations where operation_id=$1',[op.id])).held).toBe('0.000000');
  expect((await one('select status from operations where id=$1',[op.id])).status).toBe('cancelled');
  expect((await one('select status from mw2_private.jobs where id=$1',[op.jobId])).status).toBe('cancelled');
  const after=(await one('select spent_usd::text as spent from mw2_private.provider_budgets where account_id=$1',[accountId])).spent;expect(Number(after)-Number(before)).toBeCloseTo(.125);
  await embedded.query("update mw2_private.provider_calls set estimated_cost_usd=0.125 where id=$1",[call.id]);
  expect((await one('select spent_usd::text as spent from mw2_private.provider_budgets where account_id=$1',[accountId])).spent).toBe(after);
  expect((await one('select status from provider_reconciliation_requests where operation_id=$1',[op.id])).status).toBe('recorded_evidence_reconciled');
 });
 it('records transition history and persistent read receipts without duplicates',async()=>{
  const op=await job();await control(op.id,'cancel','queued');
  const notifications=(await embedded.query<Record<string,any>>('select * from notifications where operation_id=$1',[op.id])).rows;expect(notifications).toHaveLength(1);
  await embedded.query("update operations set status='cancelled' where id=$1",[op.id]);expect((await one('select count(*)::int as count from notifications where operation_id=$1',[op.id])).count).toBe(1);
  const read=await app.inject({method:'POST',url:'/api/account/notifications/read',headers:{'idempotency-key':randomUUID()},payload:{notification_ids:[notifications[0]!.id]}});expect(read.statusCode).toBe(200);
  expect((await one('select read_at from notifications where id=$1',[notifications[0]!.id])).read_at).not.toBeNull();
  await expect(embedded.query('delete from operation_events where operation_id=$1',[op.id])).rejects.toThrow(/immutable/);
 });
 it('honors disabled attention notifications and protects other inboxes',async()=>{
  await embedded.query("update accounts set preferences=jsonb_set(preferences,'{notifications,operation_failed}','false') where id=$1",[accountId]);
  const op=await job();await control(op.id,'cancel','queued');expect((await one('select count(*)::int as count from notifications where operation_id=$1',[op.id])).count).toBe(0);
  const otherInbox=await app.inject({url:'/api/account/notifications',headers:{'x-unit-actor':other}});expect(otherInbox.json().notifications).toEqual([]);
  await embedded.exec('set role authenticated');try{await embedded.query("select set_config('request.jwt.claim.sub',$1,false)",[other]);expect((await embedded.query('select * from notifications')).rows).toEqual([]);await expect(embedded.query('update notifications set read_at=now()')).rejects.toThrow(/permission denied/);}finally{await embedded.exec('reset role');}
 });
 it('does not expose staff operation projections to members',async()=>{
  const response=await app.inject({url:'/api/admin/operations'});expect(response.statusCode).toBe(403);
 });
});
