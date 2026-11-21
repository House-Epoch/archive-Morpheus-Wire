import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
// Embedded PostgreSQL only. No live records or provider calls are created.
const db=new PGlite();
const user='00000000-0000-4000-8000-000000000001';
const stranger='00000000-0000-4000-8000-000000000002';
let account:string,project:string,run:string,entity:string,entityRevision:string,event:string,eventRevision:string,legacyLine:string,legacyRevision:string;
async function one(sql:string,params:unknown[]=[]){return (await db.query<Record<string,any>>(sql,params)).rows[0]!;}
async function migration(name:string){await db.exec(await readFile(new URL(`../../../supabase/migrations/${name}`,import.meta.url),'utf8'));}
beforeAll(async()=>{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
 grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const name of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919190823_provider_reservation_recovery.sql'])await migration(name);
 await db.query('insert into auth.users values($1),($2)',[user,stranger]);
 account=(await one("insert into accounts(user_id,display_name) values($1,'Unit account') returning id",[user])).id;
 project=(await one("insert into projects(account_id,name) values($1,'Unit story') returning id",[account])).id;
 const op=(await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'knowledge.analyze','canon-unit',repeat('a',64),'succeeded',gen_random_uuid()) returning id",[account,project])).id;
 run=(await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs,status) values($1,$2,$3,'[]','completed') returning id",[account,project,op])).id;
 const e=await one("insert into entities(account_id,project_id,entity_kind,tag,display_name,evidence,knowledge_run_id) values($1,$2,'cast','speaker','Unseen voice','[]',$3) returning *",[account,project,run]);entity=e.id;entityRevision=e.revision_id;
 const ev=await one("insert into events(account_id,project_id,title,description,time_description,time_certainty,knowledge_run_id,evidence) values($1,$2,'Speech','','','unknown',$3,'[]') returning *",[account,project,run]);event=ev.id;eventRevision=ev.revision_id;
 const line=await one("insert into dialogues(account_id,project_id,speaker_kind,speaker_entity_id,event_id,candidate,text,language,evidence,knowledge_run_id) values($1,$2,'cast',$3,$4,false,'Wait.','en','[]',$5) returning *",[account,project,entity,event,run]);legacyLine=line.id;legacyRevision=line.revision_id;
 await migration('20260919191333_canon_review_controls.sql');
});
afterAll(async()=>{await db.close();});
describe('canon review database invariants',()=>{
 it('preserves earlier dialogue and requires review when old certainty and binding pins were absent',async()=>{
  const e=await one('select identity_status from entities where id=$1',[entity]);expect(e.identity_status).toBe('unreviewed');
  const line=await one('select * from dialogues where id=$1',[legacyLine]);expect(line.candidate).toBe(true);expect(line.revision_id).not.toBe(legacyRevision);
  const revisions=(await db.query<{content:{candidate:boolean}}> ('select content from mw2_private.canon_revisions where record_id=$1 order by created_at,revision_id',[legacyLine])).rows;
  expect(revisions).toHaveLength(2);expect(revisions.some(r=>r.content.candidate===false)).toBe(true);expect(revisions.some(r=>r.content.candidate===true)).toBe(true);
 });
 it('rejects canonical cast speech until the referenced identity is established',async()=>{
  await expect(db.query('update dialogues set candidate=false,speaker_revision_id=$1,event_revision_id=$2 where id=$3',[entityRevision,eventRevision,legacyLine])).rejects.toThrow(/speaker identity must be established/);
 });
 it('pins both identity and event, rejecting stale or missing revision identities',async()=>{
  await db.query("update entities set identity_status='established' where id=$1",[entity]);
  await expect(db.query('update dialogues set candidate=false,speaker_revision_id=$1 where id=$2',[entityRevision,legacyLine])).rejects.toThrow(/pinned event/);
  await expect(db.query('update dialogues set candidate=false,speaker_revision_id=$1,event_revision_id=$2 where id=$3',[user,eventRevision,legacyLine])).rejects.toThrow(/pinned established identity/);
  await db.query('update dialogues set candidate=false,speaker_revision_id=$1,event_revision_id=$2 where id=$3',[entityRevision,eventRevision,legacyLine]);
  expect((await one('select candidate from dialogues where id=$1',[legacyLine])).candidate).toBe(false);
 });
 it('rejects non-cast entities as speakers even for candidates',async()=>{
  const prop=(await one("insert into entities(account_id,project_id,entity_kind,tag,display_name,evidence,knowledge_run_id) values($1,$2,'prop','lamp','Lamp','[]',$3) returning id",[account,project,run])).id;
  await expect(db.query('update dialogues set candidate=true,speaker_entity_id=$1 where id=$2',[prop,legacyLine])).rejects.toThrow(/same-project cast/);
 });
 it('keeps unresolved anonymous speech as a candidate with no invented cast binding',async()=>{
  await db.query("update dialogues set speaker_kind='unknown',speaker_entity_id=null,speaker_revision_id=null,candidate=true where id=$1",[legacyLine]);
  await expect(db.query('update dialogues set candidate=false where id=$1',[legacyLine])).rejects.toThrow(/check constraint/);
 });
 it('keeps history immutable and restricts reads to the owning account',async()=>{
  const review=await one("insert into canon_reviews(account_id,project_id,record_type,record_id,previous_revision_id,revision_id,actor_user_id,reason,changes) values($1,$2,'Dialogue',$3,$4,gen_random_uuid(),$5,'Speaker remains unidentified','{}') returning id",[account,project,legacyLine,legacyRevision,user]);
  await expect(db.query('delete from canon_reviews where id=$1',[review.id])).rejects.toThrow(/immutable/);
  await db.exec('set role authenticated');
  try{
   await db.query("select set_config('request.jwt.claim.sub',$1,false)",[user]);expect((await db.query('select id from canon_reviews')).rows).toHaveLength(1);
   await db.query("select set_config('request.jwt.claim.sub',$1,false)",[stranger]);expect((await db.query('select id from canon_reviews')).rows).toHaveLength(0);
   await expect(db.query('update canon_reviews set reason=reason')).rejects.toThrow(/permission denied/);
  }finally{await db.exec('reset role');}
 });
});

