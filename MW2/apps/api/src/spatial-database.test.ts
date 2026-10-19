import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { beforeAll,afterAll,describe,it,expect } from 'vitest';
import { emptyScene } from '@morpheus-wire/spatial';
const db=new PGlite();const userA=randomUUID(),userB=randomUUID();let accountA:string,accountB:string,projectA:string,productionA:string;
async function first(sql:string,args:unknown[]=[]){return (await db.query<Record<string,any>>(sql,args)).rows[0]!;}
beforeAll(async()=>{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const file of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919192233_spatial_staging.sql'])await db.exec(await readFile(new URL(`../../../supabase/migrations/${file}`,import.meta.url),'utf8'));
 await db.query('insert into auth.users values($1),($2)',[userA,userB]);accountA=(await first("insert into accounts(user_id,display_name) values($1,'Unit A') returning id",[userA])).id;accountB=(await first("insert into accounts(user_id,display_name) values($1,'Unit B') returning id",[userB])).id;
 projectA=(await first("insert into projects(account_id,name) values($1,'Unit project') returning id",[accountA])).id;productionA=(await first("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Unit production','video') returning id",[accountA,projectA])).id;
},20000);
afterAll(async()=>{await db.close();});
describe('staging persistence and tenant isolation (embedded database only)',()=>{
 it('stores a spatial revision, rejects an alien tenant and rejects stale writes',async()=>{
  await expect(db.query('insert into staging_scenes(account_id,project_id,production_id,state) values($1,$2,$3,$4)',[accountB,projectA,productionA,JSON.stringify(emptyScene())])).rejects.toThrow(/foreign key/);
  const scene=await first('insert into staging_scenes(account_id,project_id,production_id,state) values($1,$2,$3,$4) returning *',[accountA,projectA,productionA,JSON.stringify(emptyScene())]);
  const stale=await db.query('update staging_scenes set revision_id=gen_random_uuid() where id=$1 and revision_id=$2 returning id',[scene.id,randomUUID()]);expect(stale.rows).toHaveLength(0);
  expect(scene.state.evaluator_version).toBe('msr-1.0.0');
 });
 it('fences direct client writes and all cross-account reads',async()=>{
  await db.exec('set role authenticated');try{
   await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userB]);expect((await db.query('select * from staging_scenes')).rows).toHaveLength(0);
   await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userA]);expect((await db.query('select * from staging_scenes')).rows).toHaveLength(1);
   await expect(db.query("update staging_scenes set state='{}'")).rejects.toThrow(/permission denied/);
  }finally{await db.exec('reset role');}
 });
 it('preserves saved moments and scene history against in-place changes',async()=>{
  const scene=await first('select * from staging_scenes');
  await db.query("insert into mw2_private.staging_revisions(revision_id,account_id,project_id,production_id,record_type,record_id,content) values($1,$2,$3,$4,'Scene',$5,$6)",[scene.revision_id,accountA,projectA,productionA,scene.id,JSON.stringify(scene.state)]);
  await expect(db.query("update mw2_private.staging_revisions set content='{}'")).rejects.toThrow(/immutable/);
  const moment=await first("insert into moments(revision_id,id,account_id,project_id,production_id,name,scene_revision_id,scene_state,capture_storage_path,capture_hash,capture_width,capture_height) values($1,$2,$3,$4,$5,'Unit capture',$6,$7,'unit-only.png',repeat('a',64),1280,720) returning id",[randomUUID(),randomUUID(),accountA,projectA,productionA,scene.revision_id,JSON.stringify(scene.state)]);
  await expect(db.query('delete from moments where id=$1',[moment.id])).rejects.toThrow(/immutable/);
 });
});
