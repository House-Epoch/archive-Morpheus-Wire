import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
const embedded=new PGlite();
async function one(query:string,params:unknown[]=[]){return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of (await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));
},40000);
afterAll(async()=>{await embedded.close();});
describe('notification preferences are enforced by the writer',()=>{
 it('skips completed notices when production_completed is false and delays during quiet hours',async()=>{
  const user=randomUUID();
  await embedded.query('insert into auth.users values($1)',[user]);
  const account=(await one("insert into accounts(user_id,display_name,preferences) values($1,'Notify unit',$2) returning id",[user,JSON.stringify({locale:'en',timezone:'UTC',notifications:{production_completed:false,operation_failed:true,product_updates:false,approvals_requested:true,change_propagation_done:true,budget_thresholds:true,email_enabled:false,quiet_hours:{enabled:true,start:'00:00',end:'23:59'},batching:'hourly'}})])).id;
  const op=randomUUID();
  await embedded.query("insert into operations(id,account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'video.generate_segment',$3,repeat('a',64),'queued',gen_random_uuid())",[op,account,op]);
  await embedded.query("insert into mw2_private.jobs(account_id,operation_id,kind,status) values($1,$2,'video.generate_segment','queued')",[account,op]);
  await embedded.query("update operations set status='succeeded' where id=$1",[op]);
  expect((await one('select count(*)::int as n from notifications where operation_id=$1',[op])).n).toBe(0);
  await embedded.query("update accounts set preferences=jsonb_set(preferences,'{notifications,production_completed}','true') where id=$1",[account]);
  const op2=randomUUID();
  await embedded.query("insert into operations(id,account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'video.generate_segment',$3,repeat('b',64),'queued',gen_random_uuid())",[op2,account,op2]);
  await embedded.query("insert into mw2_private.jobs(account_id,operation_id,kind,status) values($1,$2,'video.generate_segment','queued')",[account,op2]);
  await embedded.query("update operations set status='succeeded' where id=$1",[op2]);
  const row=await one('select deliver_at>created_at as delayed,kind,email_status from notifications where operation_id=$1',[op2]);
  expect(row.kind).toBe('operation_completed');
  expect(row.delayed).toBe(true);
  expect(row.email_status).toBe('not_applicable');
 });
 it('queues email copies only when email_enabled is on, including approval and budget kinds',async()=>{
  const user=randomUUID();
  await embedded.query('insert into auth.users values($1)',[user]);
  const account=(await one("insert into accounts(user_id,display_name,preferences) values($1,'Mail unit',$2) returning id",[user,JSON.stringify({locale:'en',timezone:'UTC',notifications:{production_completed:true,operation_failed:true,product_updates:false,approvals_requested:true,change_propagation_done:true,budget_thresholds:true,email_enabled:true,quiet_hours:{enabled:false,start:'22:00',end:'08:00'},batching:'immediate'}})])).id;
  await embedded.query("select mw2_private.enqueue_notification($1,'approval_requested','Approval requested','An Astra edit is waiting.',null,null,null,null)",[account]);
  await embedded.query("select mw2_private.enqueue_notification($1,'change_propagation','Change applied','Propagation finished.',null,null,null,null)",[account]);
  await embedded.query("select mw2_private.enqueue_notification($1,'budget_threshold','Budget threshold','Allowance reached 80%.',null,null,null,null)",[account]);
  const rows=(await embedded.query<Record<string,any>>("select kind,email_status from notifications where account_id=$1 order by kind",[account])).rows;
  expect(rows.map(r=>r.kind)).toEqual(['approval_requested','budget_threshold','change_propagation']);
  expect(rows.every(r=>r.email_status==='queued')).toBe(true);
 });
 it('publishes a scheduled What’s New post through the worker function',async()=>{
  const user=randomUUID();
  await embedded.query('insert into auth.users values($1)',[user]);
  await one("insert into accounts(user_id,display_name) values($1,'Publisher unit') returning id",[user]);
  const update=await one("insert into product_updates(title,body,audience,status,scheduled_at) values('Due now','Body','all','draft',now()-interval '1 minute') returning id");
  expect((await one('select mw2_private.publish_due_product_updates() as n')).n).toBeGreaterThanOrEqual(1);
  expect((await one('select status from product_updates where id=$1',[update.id])).status).toBe('published');
 });
});
