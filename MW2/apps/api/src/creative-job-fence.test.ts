import { randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { PGlite } from '@electric-sql/pglite';
import type postgres from 'postgres';
import { beforeAll,afterAll,describe,it,expect } from 'vitest';
import { assertCreativeJobFence } from './creative-job-fence.js';
const db=new PGlite();const user=randomUUID();let accountId:string,projectId:string,operationId:string;let job:{id:string;account_id:string;operation_id:string;lease_token:string};
const sql=(async(strings:TemplateStringsArray,...values:unknown[])=>{let text=strings[0]!;for(let i=0;i<values.length;i++)text+=`$${i+1}${strings[i+1]}`;return (await db.query(text,values)).rows;}) as unknown as postgres.TransactionSql;
async function one(query:string,args:unknown[]=[]){return (await db.query<Record<string,any>>(query,args)).rows[0]!;}
beforeAll(async()=>{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const file of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919192133_platform_accounts_library_governance.sql','20260919193740_scoped_worker_claims.sql'])await db.exec(await readFile(new URL(`../../../supabase/migrations/${file}`,import.meta.url),'utf8'));
 await db.query('insert into auth.users values($1)',[user]);accountId=(await one("insert into accounts(user_id,display_name) values($1,'Unit worker owner') returning id",[user])).id;projectId=(await one("insert into projects(account_id,name) values($1,'Isolated worker unit') returning id",[accountId])).id;
 operationId=(await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'animatic.render','unit-render-fence',repeat('a',64),'queued',gen_random_uuid()) returning id",[accountId,projectId])).id;
 await db.query("insert into mw2_private.jobs(account_id,operation_id,kind) values($1,$2,'animatic.render')",[accountId,operationId]);
},20000);
afterAll(async()=>{await db.close();});
describe('real SQL worker scope, permission and publication fencing',()=>{
 it('keeps specialized workers from claiming unsupported jobs',async()=>{
  expect((await db.query("select * from mw2_private.claim_job(ARRAY['storyboard.export'])")).rows).toHaveLength(0);
  job=await one("select * from mw2_private.claim_job(ARRAY['animatic.render'])") as typeof job;
  await expect(assertCreativeJobFence(sql,job,'animatic.render')).resolves.toBeUndefined();
 });
 it('rejects superseded, paused, cancelled, failed and already-published intent even under a still-live lease',async()=>{
  for(const status of ['superseded','paused','cancelled','failed','succeeded']){await db.query('update operations set status=$1 where id=$2',[status,operationId]);await expect(assertCreativeJobFence(sql,job,'animatic.render')).rejects.toThrow('operation_lease_or_intent_lost');}
  await db.query("update operations set status='running' where id=$1",[operationId]);
  await db.query('update mw2_private.jobs set cancelled_at=now() where id=$1',[job.id]);await expect(assertCreativeJobFence(sql,job,'animatic.render')).rejects.toThrow('operation_lease_or_intent_lost');await db.query('update mw2_private.jobs set cancelled_at=null where id=$1',[job.id]);
  await expect(assertCreativeJobFence(sql,{...job,lease_token:randomUUID()},'animatic.render')).rejects.toThrow('operation_lease_or_intent_lost');
 });
 it('rechecks required legal acceptance and closed-account authority at execution time',async()=>{
  const policy=await one("insert into legal_documents(kind,title,version,body,content_hash,required,status,effective_at) values('terms','Unit policy','unit-v1','Isolated policy',repeat('b',64),true,'published',now()) returning id");
  await expect(assertCreativeJobFence(sql,job,'animatic.render')).rejects.toThrow('required_legal_acceptance');
  await db.query("insert into legal_acceptances(account_id,document_id,content_hash,actor_user_id,request_id) values($1,$2,repeat('b',64),$3,gen_random_uuid())",[accountId,policy.id,user]);
  await expect(assertCreativeJobFence(sql,job,'animatic.render')).resolves.toBeUndefined();
  await db.query("update accounts set status='closing' where id=$1",[accountId]);await expect(assertCreativeJobFence(sql,job,'animatic.render')).rejects.toThrow('account_unavailable');
 });
});
