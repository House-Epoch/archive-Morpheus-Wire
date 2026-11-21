import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
// Isolated embedded DB fixtures only. No live provider or application records.
const db=new PGlite();let account:string;
async function one(sql:string,params:unknown[]=[]){return (await db.query<Record<string,any>>(sql,params)).rows[0]!;}
beforeAll(async()=>{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const directory=new URL('../../../supabase/migrations/',import.meta.url);
 for(const name of (await readdir(directory)).filter(name=>name.endsWith('.sql')&&name<='20260919202917_humanoid_rigging_profiles.sql').sort())await db.exec(await readFile(new URL(name,directory),'utf8'));
 const user=randomUUID();await db.query('insert into auth.users values($1)',[user]);account=(await one("insert into accounts(user_id,display_name) values($1,'Isolated native budget fixture') returning id",[user])).id;
 await db.query("insert into mw2_private.native_provider_budgets(account_id,provider,authorized_credits,authorization_note) values($1,'meshy',300,'Embedded unit test only')",[account]);
});
afterAll(()=>db.close());
async function operation(kind='model.generate',credits=30){
 const op=(await one("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$3,$2,repeat('b',64),'queued',gen_random_uuid()) returning id",[account,randomUUID(),kind])).id;
 await db.query("update mw2_private.native_provider_budgets set held_credits=held_credits+$2 where account_id=$1",[account,credits]);await db.query("insert into mw2_private.native_provider_reservations(operation_id,account_id,provider,reserved_credits) values($1,$2,'meshy',$3)",[op,account,credits]);return op;
}
async function call(op:string,status:string,task:string|null){return (await one("insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,provider_response_id) values($1,$2,'meshy_model','meshy','meshy-7',repeat('c',64),$3,$4) returning id",[account,op,status,task])).id;}
describe('native spend reconciliation preserves uncertainty',()=>{
 it('refuses profile or asset publication without matching immutable rig source pins',async()=>{
  const args:string[]=Array.from({length:11},()=>randomUUID());args[2]=account;
  await expect(db.query("insert into rig_profiles(id,revision_id,account_id,project_id,rig_asset_id,rig_asset_revision_id,representation_id,representation_revision_id,artifact_id,artifact_revision_id,profile,review,actor_user_id) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'{}','{}',$11)",args)).rejects.toThrow('rig profile source pins mismatch');
  await expect(db.query("insert into rig_assets(id,revision_id,account_id,project_id,source_representation_id,source_representation_revision_id,representation_id,representation_revision_id,artifact_id,artifact_revision_id,skeleton,provider_task_id,operation_id) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'{}','isolated-task',$11)",args)).rejects.toThrow('rig asset source pins mismatch');
 });
 it('settles rigging separately from model generation and retains an unknown rig submission',async()=>{
  const op=await operation('model.rig',5);const call=await one("insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,provider_response_id) values($1,$2,'meshy_rig','meshy','meshy-rigging',repeat('a',64),'submission_unknown',null) returning id",[account,op]);
  await db.query("update operations set status='cancelled' where id=$1",[op]);expect((await one('select settled_credits from mw2_private.native_provider_reservations where operation_id=$1',[op])).settled_credits).toBe(null);
  const before=await one('select spent_credits,held_credits from mw2_private.native_provider_budgets where account_id=$1',[account]);await db.query("update mw2_private.provider_calls set status='completed',provider_response_id='isolated-rig-task',usage=jsonb_build_object('provider_credits',5) where id=$1",[call.id]);
  await db.query('select mw2_private.reconcile_native_provider_allowance($1)',[op]);const after=await one('select spent_credits,held_credits from mw2_private.native_provider_budgets where account_id=$1',[account]);expect(after.spent_credits-before.spent_credits).toBe(5);expect(after.held_credits-before.held_credits).toBe(-5);
 });
 it('releases undispatched cancelled allowance without creating spending',async()=>{
  const op=await operation();await db.query("update operations set status='cancelled' where id=$1",[op]);
  expect((await one('select settled_credits from mw2_private.native_provider_reservations where operation_id=$1',[op])).settled_credits).toBe(0);
 });
 it('holds unknown submissions and accepted pending tasks after cancellation',async()=>{
  for(const task of [null,'isolated-task-id']){
   const op=await operation();await call(op,'submission_unknown',task);await db.query("update operations set status='cancelled' where id=$1",[op]);
   expect((await one('select settled_credits from mw2_private.native_provider_reservations where operation_id=$1',[op])).settled_credits).toBe(null);
   expect((await one('select mw2_private.reconcile_native_provider_allowance($1) as result',[op])).result.state).toBe('awaiting_provider_evidence');
  }
 });
 it('settles actual native evidence once even after late repeated reconciliation',async()=>{
  const op=await operation(),id=await call(op,'dispatching','isolated-completed-task');await db.query("update operations set status='cancelled' where id=$1",[op]);
  const before=await one('select spent_credits,held_credits from mw2_private.native_provider_budgets where account_id=$1',[account]);
  await db.query("update mw2_private.provider_calls set status='completed',usage='{"+'"provider_credits":27'+"}' where id=$1",[id]);
  await db.query('select mw2_private.reconcile_native_provider_allowance($1)',[op]);await db.query('select mw2_private.reconcile_native_provider_allowance($1)',[op]);
  const after=await one('select spent_credits,held_credits from mw2_private.native_provider_budgets where account_id=$1',[account]);expect(after.spent_credits-before.spent_credits).toBe(27);expect(after.held_credits-before.held_credits).toBe(-30);
  expect((await one('select count(*)::int as n from ledger_entries')).n).toBe(0);
 });
 it('releases known rejected submissions but retains missing usage from accepted tasks',async()=>{
  const rejected=await operation(),id=await call(rejected,'dispatching',null);await db.query("update mw2_private.provider_calls set status='failed' where id=$1",[id]);expect((await one('select settled_credits from mw2_private.native_provider_reservations where operation_id=$1',[rejected])).settled_credits).toBe(0);
  const missing=await operation(),accepted=await call(missing,'dispatching','isolated-missing-usage');await db.query("update mw2_private.provider_calls set status='completed' where id=$1",[accepted]);expect((await one('select settled_credits from mw2_private.native_provider_reservations where operation_id=$1',[missing])).settled_credits).toBe(null);
 });
});
