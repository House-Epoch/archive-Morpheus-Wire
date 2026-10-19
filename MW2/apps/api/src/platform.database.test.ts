import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

// Isolated embedded PostgreSQL fixtures; never loaded into the application database.
const db = new PGlite();
const userA='10000000-0000-4000-8000-000000000001', userB='10000000-0000-4000-8000-000000000002';
let accountA:string,accountB:string,projectA:string,projectB:string,entityA:string,resource:string,resourceRevision:string;
async function one(sql:string,params:unknown[]=[]) { return (await db.query<Record<string,any>>(sql,params)).rows[0]!; }
beforeAll(async()=>{
  await db.exec(`create role anon; create role authenticated; create schema auth;
    create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
    grant usage on schema auth to authenticated; grant execute on function auth.uid() to authenticated;`);
  for(const name of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919192133_platform_accounts_library_governance.sql'])
    await db.exec(await readFile(new URL(`../../../supabase/migrations/${name}`,import.meta.url),'utf8'));
  await db.query('insert into auth.users values($1),($2)',[userA,userB]);
  accountA=(await one("insert into accounts(user_id,display_name) values($1,'Unit A') returning id",[userA])).id;
  accountB=(await one("insert into accounts(user_id,display_name) values($1,'Unit B') returning id",[userB])).id;
  projectA=(await one("insert into projects(account_id,name) values($1,'Source unit project') returning id",[accountA])).id;
  projectB=(await one("insert into projects(account_id,name) values($1,'Target unit project') returning id",[accountA])).id;
  const op=(await one("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'test','library-unit-1',repeat('a',64),'succeeded',gen_random_uuid()) returning id",[accountA])).id;
  const run=(await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs) values($1,$2,$3,'[]') returning id",[accountA,projectA,op])).id;
  const entity=await one("insert into entities(account_id,project_id,entity_kind,tag,display_name,summary,appearance,psychology,voice,evidence,knowledge_run_id) values($1,$2,'cast','unit_cast','Unit cast','Source summary','Blue coat','Private story fact','Quiet','[]',$3) returning *",[accountA,projectA,run]);
  entityA=entity.id;
  const saved=await one("insert into library_resources(account_id,entity_kind,display_name,descriptive_fields,rights_note,source_project_id,source_entity_id,source_revision_id) values($1,'cast','Unit cast',$2,'Unit rights evidence',$3,$4,$5) returning *",[accountA,JSON.stringify({summary:entity.summary,appearance:entity.appearance,voice:entity.voice,aliases:[]}),projectA,entityA,entity.revision_id]);
  resource=saved.id;resourceRevision=saved.revision_id;
});
afterAll(async()=>{await db.close();});

describe('account platform SQL ownership and evidence',()=>{
  it('gives no implicit privileged roles or fake legal documents',async()=>{
    expect((await db.query('select * from account_roles')).rows).toEqual([]);
    expect((await db.query('select * from legal_documents')).rows).toEqual([]);
  });
  it('isolates library snapshots and denies direct privilege escalation',async()=>{
    await db.exec('set role authenticated');
    try{
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userB]);
      expect((await db.query('select * from library_resources')).rows).toEqual([]);
      await expect(db.query("insert into account_roles(account_id,role) values($1,'super_admin')",[accountB])).rejects.toThrow(/permission denied/);
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userA]);
      expect((await db.query('select * from library_resources')).rows).toHaveLength(1);
      await expect(db.query("update accounts set display_name='Bypass'")).rejects.toThrow(/permission denied/);
    }finally{await db.exec('reset role');}
  });
  it('copies local identity without source psychology, events or relationships',async()=>{
    const imported=await one("insert into entities(account_id,project_id,entity_kind,tag,display_name,appearance,evidence,library_resource_id,library_revision_id) select account_id,$2,entity_kind,'imported_unit','New local name',descriptive_fields->>'appearance','[]',id,revision_id from library_resources where id=$1 returning *",[resource,projectB]);
    expect(imported.id).not.toBe(entityA);
    expect(imported.knowledge_run_id).toBeNull();
    expect(imported.psychology).toBe('');
    expect(imported.summary).toBe('');
    await db.query("update entities set appearance='Green coat' where id=$1",[imported.id]);
    expect((await one('select appearance from entities where id=$1',[entityA])).appearance).toBe('Blue coat');
    expect((await one('select descriptive_fields from library_resources where id=$1',[resource])).descriptive_fields.appearance).toBe('Blue coat');
    expect((await db.query('select * from relationships where project_id=$1',[projectB])).rows).toEqual([]);
    await expect(db.query("update library_resources set display_name='Changed' where id=$1",[resource])).rejects.toThrow(/immutable/);
  });
  it('rejects invented library revisions and cross-account origins',async()=>{
    await expect(db.query("insert into entities(account_id,project_id,entity_kind,tag,display_name,evidence,library_resource_id,library_revision_id) values($1,$2,'cast','invalid','Invalid','[]',$3,gen_random_uuid())",[accountA,projectB,resource])).rejects.toThrow(/foreign key/);
    const otherProject=(await one("insert into projects(account_id,name) values($1,'Other owner') returning id",[accountB])).id;
    await expect(db.query("insert into entities(account_id,project_id,entity_kind,tag,display_name,evidence,library_resource_id,library_revision_id) values($1,$2,'cast','invalid','Invalid','[]',$3,$4)",[accountB,otherProject,resource,resourceRevision])).rejects.toThrow(/foreign key/);
  });
  it('requires an actual knowledge or library origin',async()=>{
    await expect(db.query("insert into entities(account_id,project_id,entity_kind,tag,display_name,evidence) values($1,$2,'cast','no_origin','Invalid','[]')",[accountA,projectB])).rejects.toThrow(/entity_origin_required/);
  });
  it('retains account library when source project is retired',async()=>{
    await db.query("update projects set status='deletion_requested' where id=$1",[projectA]);
    expect((await one('select count(*)::int as count from library_resources where id=$1',[resource])).count).toBe(1);
  });
  it('protects accepted legal versions and append-only withdrawal evidence',async()=>{
    const document=(await one("insert into legal_documents(kind,title,version,body,content_hash,required,status,effective_at) values('terms','Unit policy','unit-v1','Unit-only test body',repeat('a',64),true,'published',now()) returning id")).id;
    await db.query('insert into legal_acceptances(account_id,document_id,content_hash,actor_user_id,request_id) values($1,$2,repeat(\'a\',64),$3,gen_random_uuid())',[accountA,document,userA]);
    await expect(db.query("update legal_documents set body='Different body' where id=$1",[document])).rejects.toThrow(/immutable/);
    await expect(db.query('delete from legal_acceptances')).rejects.toThrow(/immutable/);
    await db.query("insert into consent_events(account_id,purpose,decision,actor_user_id,request_id) values($1,'training','withdrawn',$2,gen_random_uuid())",[accountA,userA]);
    await expect(db.query("update consent_events set decision='granted'")).rejects.toThrow(/immutable/);
    await db.exec('set role authenticated');
    try{
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userB]);
      expect((await db.query('select * from consent_events')).rows).toEqual([]);
      expect((await db.query('select * from legal_acceptances')).rows).toEqual([]);
    }finally{await db.exec('reset role');}
  });
});
