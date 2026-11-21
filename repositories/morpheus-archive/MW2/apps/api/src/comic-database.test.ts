import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {resolveComicOverlays,blankComicLayout} from './comic-data.js';
import {generateComicPage,type ComicSnapshot} from './comic-provider.js';
const db=new PGlite(),user=randomUUID(),otherUser=randomUUID();let a:string,other:string,project:string,production:string,page:any,edition:any;
async function one(text:string,args:unknown[]=[]){return (await db.query<Record<string,any>>(text,args)).rows[0]!;}
const sql=(async(strings:TemplateStringsArray,...values:unknown[])=>{let text=strings[0]!;for(let i=0;i<values.length;i++)text+=`$${i+1}${strings[i+1]}`;return (await db.query(text,values)).rows;}) as unknown as postgres.TransactionSql;
beforeAll(async()=>{
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const migrations=new URL('../../../supabase/migrations/',import.meta.url);for(const file of (await readdir(migrations)).filter(f=>f.endsWith('.sql')).sort())await db.exec(await readFile(new URL(file,migrations),'utf8'));
 await db.query('insert into auth.users values($1),($2)',[user,otherUser]);a=(await one("insert into accounts(user_id,display_name) values($1,'Unit comic owner') returning id",[user])).id;other=(await one("insert into accounts(user_id,display_name) values($1,'Unit other') returning id",[otherUser])).id;project=(await one("insert into projects(account_id,name) values($1,'Isolated unit comic') returning id",[a])).id;production=(await one("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Unit comic','comic') returning id",[a,project])).id;
 const plan=await one("insert into comic_page_plans(account_id,project_id,production_id,storyboard_revision_id,style_revision_id,input,input_manifest,prompt,request_hash,pricing_evidence,actor_user_id) values($1,$2,$3,gen_random_uuid(),gen_random_uuid(),'{}','[]','Unit contract',repeat('a',64),'{}',$4) returning id",[a,project,production,user]);
 const op=await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'comic.page','unit-only-art-record',repeat('a',64),'succeeded',gen_random_uuid()) returning id",[a,project]);
 const artifactId=randomUUID(),artifactRevision=randomUUID();await db.query("insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,provenance) values($1,$2,$3,$4,$5,'unit_only','image/png',$6,repeat('b',64),10,1152,1536,'{}')",[artifactId,artifactRevision,a,project,production,`accounts/${a}/artifacts/${artifactId}/revisions/${artifactRevision}/isolated-unit-only.png`]);
 page=await one('insert into comic_pages(id,revision_id,account_id,project_id,production_id,plan_id,artifact_id,artifact_revision_id,validation,operation_id) values(gen_random_uuid(),gen_random_uuid(),$1,$2,$3,$4,$5,$6,$7,$8) returning *',[a,project,production,plan.id,artifactId,artifactRevision,'{}',op.id]);
 edition=await one('insert into comic_editions(account_id,project_id,production_id,state) values($1,$2,$3,$4) returning *',[a,project,production,JSON.stringify({pages:[]})]);
},30000);
afterAll(async()=>{await db.close();});
describe('comic tenant boundaries, revision immutability and canonical authority (embedded DB only)',()=>{
 it('keeps immutable page art and overlay revisions, denies cross-production and stale edition writes',async()=>{
  const revision=randomUUID();await db.query('insert into comic_layouts(revision_id,account_id,production_id,page_id,page_revision_id,state,actor_user_id) values($1,$2,$3,$4,$5,$6,$7)',[revision,a,production,page.id,page.revision_id,JSON.stringify(blankComicLayout()),user]);
  await expect(db.query("update comic_layouts set state='{}' where revision_id=$1",[revision])).rejects.toThrow(/immutable/);await expect(db.query('delete from comic_pages where id=$1',[page.id])).rejects.toThrow(/immutable/);
  await expect(db.query('insert into comic_layouts(revision_id,account_id,production_id,page_id,page_revision_id,state,actor_user_id) values(gen_random_uuid(),$1,$2,$3,$4,$5,$6)',[other,production,page.id,page.revision_id,'{}',otherUser])).rejects.toThrow(/foreign key/);
  expect((await db.query('update comic_editions set revision_id=gen_random_uuid() where id=$1 and revision_id=$2 returning id',[edition.id,randomUUID()])).rows).toHaveLength(0);
 });
 it('reads only owner comic data and denies direct authenticated writes',async()=>{await db.exec('set role authenticated');try{await db.query("select set_config('request.jwt.claim.sub',$1,false)",[otherUser]);expect((await db.query('select * from comic_pages')).rows).toHaveLength(0);await db.query("select set_config('request.jwt.claim.sub',$1,false)",[user]);expect((await db.query('select * from comic_pages')).rows).toHaveLength(1);await expect(db.query("update comic_editions set state='{}'")).rejects.toThrow(/permission denied/);}finally{await db.exec('reset role');}});
 it('resolves exact archived Dialogue revisions and never substitutes candidate text',async()=>{
  const dialogue=randomUUID(),revision=randomUUID(),candidateRevision=randomUUID();await db.query("insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values($1,$2,$3,'Dialogue',$4,$5),($6,$2,$3,'Dialogue',$4,$7)",[revision,a,project,dialogue,JSON.stringify({text:'The exact earlier line.',candidate:false}),candidateRevision,JSON.stringify({text:'Unconfirmed guess.',candidate:true})]);
  const overlay={id:randomUUID(),origin:{kind:'dialogue',dialogue_id:dialogue,dialogue_revision_id:revision},bounds:{x:0.1,y:0.1,width:0.5,height:0.2},tail:null,style:'speech',font_size:0.02,fill:'#ffffff',ink:'#000000',reading_order:0,z_index:0},state={...blankComicLayout(),overlays:[overlay]};expect((await resolveComicOverlays(sql,a,project,state))[0]?.resolved_text).toBe('The exact earlier line.');await expect(resolveComicOverlays(sql,a,project,{...state,overlays:[{...overlay,origin:{...overlay.origin,dialogue_revision_id:candidateRevision}}]})).rejects.toThrow('comic_canonical_dialogue_revision_unavailable');await expect(resolveComicOverlays(sql,other,project,state)).rejects.toThrow('comic_canonical_dialogue_revision_unavailable');
 });
 it('never resubmits a paid request after dispatch was journaled with an unknown outcome',async()=>{
  await db.query("insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status) values($1,$2,'comic_page','openai','gpt-image-2',repeat('a',64),'dispatching')",[a,page.operation_id]);
  const ctx={db:sql as unknown as postgres.Sql,accountId:a,operationId:page.operation_id,snapshot:{request_hash:'a'.repeat(64)} as ComicSnapshot,fence:async()=>{throw new Error('A recovered dispatch must never reach another dispatch fence');}};
  await expect(generateComicPage(ctx)).rejects.toThrow('submission_unknown');await db.query("update mw2_private.provider_calls set status='submission_unknown' where operation_id=$1",[page.operation_id]);await expect(generateComicPage(ctx)).rejects.toThrow('submission_unknown');
  await expect(generateComicPage({...ctx,snapshot:{request_hash:'b'.repeat(64)} as ComicSnapshot})).rejects.toThrow('comic_checkpoint_changed');
 });
});
