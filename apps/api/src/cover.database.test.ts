import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {emptyDossier} from '@morpheus-wire/contracts';
import {createMutationService,DomainError} from './core.js';
import {registerCoverRoutes,coverPrompt,COVER_SIZE} from './cover.js';
import {bibleScopeSnapshot} from './bible.js';
import {knowledgeHash} from './knowledge-v3-plan.js';
// Isolated embedded PostgreSQL. No storage, no provider dispatch, no application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();let owner:string;const originalKey=process.env.OPENAI_API_KEY,originalUrl=process.env.SUPABASE_URL,originalSecret=process.env.SUPABASE_SECRET_KEY;
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{process.env.OPENAI_API_KEY='unused-embedded-no-provider-dispatch';process.env.SUPABASE_URL='https://embedded.invalid';process.env.SUPABASE_SECRET_KEY='embedded-no-storage';await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));await embedded.query('insert into auth.users values($1)',[user]);owner=(await one("insert into accounts(user_id,display_name) values($1,'Embedded cover owner') returning id",[user])).id;await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,100,'Embedded test only')",[owner]);app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));registerCoverRoutes(app,{db,actor:()=>user,account:async()=>({id:owner,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{for(const [k,v] of [['OPENAI_API_KEY',originalKey],['SUPABASE_URL',originalUrl],['SUPABASE_SECRET_KEY',originalSecret]] as const){if(v===undefined)delete process.env[k];else process.env[k]=v;}await app.close();await embedded.close();});
async function fixture(){
 const project=await one("insert into projects(account_id,name,description) values($1,'Embedded cover story','A keeper returns to a glass orchard.') returning *",[owner]);
 const run=await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs) values($1,$2,$3,'[]') returning id",[owner,project.id,(await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'knowledge.analyze',$3,repeat('a',64),'succeeded',$4) returning id",[owner,project.id,randomUUID(),randomUUID()])).id]);
 const dossier=emptyDossier('cast');if(dossier.kind==='cast')dossier.core_identity={...dossier.core_identity,gender:'woman',physical_baseline:'slight build, dark hair'};
 const cast=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'cast','established','mara','Mara','A keeper.','[]',$3,$4) returning *",[owner,project.id,JSON.stringify(dossier),run.id]);
 const location=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'location','established','orchard','Glass orchard','A greenhouse of orange trees.','[]',$3,$4) returning *",[owner,project.id,JSON.stringify(emptyDossier('location')),run.id]);
 return {project,cast,location};
}
const req=(method:'GET'|'POST',url:string,payload?:object)=>app.inject({method,url,headers:{'idempotency-key':randomUUID()},...(payload?{payload}:{})});
/** An approval of the exact current scope, as the real approve route would record it. */
async function approve(projectId:string){const snapshot=await bibleScopeSnapshot(db,owner,projectId);return one("insert into bible_approvals(account_id,project_id,snapshot,snapshot_hash,acknowledged_open_items,actor_user_id) values($1,$2,$3,$4,0,$5) returning id",[owner,projectId,JSON.stringify(snapshot),knowledgeHash(snapshot),user]);}
describe('story covers: Bible-gated generation request and current-cover projection',()=>{
 it('reports blockers until the style and approval exist, then assembles the prompt from typed slots',async()=>{
  const f=await fixture();
  let state=(await req('GET',`/projects/${f.project.id}/cover`)).json();
  expect(state.cover).toBeNull();expect(state.plan.blocker).toBe('project_style_required');expect(state.capability.size).toBe(COVER_SIZE);
  await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{}','Painterly animated feature.')",[owner,f.project.id]);
  state=(await req('GET',`/projects/${f.project.id}/cover`)).json();expect(state.plan.blocker).toBe('bible_approval_required');
  await embedded.query("insert into bible_approvals(account_id,project_id,snapshot,snapshot_hash,acknowledged_open_items,actor_user_id) values($1,$2,'{}',repeat('b',64),0,$3)",[owner,f.project.id,user]);
  state=(await req('GET',`/projects/${f.project.id}/cover`)).json();expect(state.plan.blocker).toBe('bible_approval_stale');
  await approve(f.project.id);
  const built=await coverPrompt(db,owner,f.project.id);
  expect(built.prompt.startsWith('Painterly animated feature.')).toBe(true);
  expect(built.prompt).toContain('Mara: woman; slight build, dark hair');
  expect(built.prompt).toContain('Glass orchard: A greenhouse of orange trees.');
  expect(built.prompt).toContain('No lettering');
  state=(await req('GET',`/projects/${f.project.id}/cover`)).json();expect(state.plan.blocker).toBeNull();expect(state.plan.estimate.reserve_recommended_usd).toBeGreaterThan(0);
 });
 it('queues one gated cover.generate job with a held reservation and refuses stale approvals and double runs',async()=>{
  const f=await fixture();
  await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{}','Ink wash.')",[owner,f.project.id]);
  expect((await req('POST',`/projects/${f.project.id}/cover/generate`,{quality:'medium',max_cost_usd:1,expected_approval_id:randomUUID()})).json().error).toBe('bible_approval_required');
  const approval=await approve(f.project.id);
  expect((await req('POST',`/projects/${f.project.id}/cover/generate`,{quality:'medium',max_cost_usd:1,expected_approval_id:randomUUID()})).json().error).toBe('bible_approval_changed');
  expect((await req('POST',`/projects/${f.project.id}/cover/generate`,{quality:'high',max_cost_usd:0.05,expected_approval_id:approval.id})).json().error).toBe('cover_budget_below_estimate');
  const started=await req('POST',`/projects/${f.project.id}/cover/generate`,{quality:'medium',max_cost_usd:1,expected_approval_id:approval.id});
  expect(started.statusCode,started.body).toBe(200);expect(started.json().operation.status).toBe('queued');
  const op=await one("select * from operations where id=$1",[started.json().operation.id]);
  expect(op.operation_type).toBe('cover.generate');expect(op.input_snapshot.kind).toBe('cover');expect(op.input_snapshot.size).toBe(COVER_SIZE);expect(op.input_snapshot.bible_approval_id).toBe(approval.id);expect(op.input_snapshot.parent_artifact_id).toBeNull();
  expect((await one("select kind,status from mw2_private.jobs where operation_id=$1",[op.id]))).toEqual({kind:'cover.generate',status:'queued'});
  expect(Number((await one("select held_usd from mw2_private.provider_reservations where operation_id=$1",[op.id])).held_usd)).toBe(1);
  expect((await req('POST',`/projects/${f.project.id}/cover/generate`,{quality:'medium',max_cost_usd:1,expected_approval_id:approval.id})).json().error).toBe('cover_generation_already_running');
  const state=(await req('GET',`/projects/${f.project.id}/cover`)).json();expect(state.operations[0].id).toBe(op.id);expect(state.cover).toBeNull();
 });
 it('projects the latest cover row as current and keeps rows immutable',async()=>{
  const f=await fixture();
  const artifact=async(hash:string)=>{const id=randomUUID(),rev=randomUUID();return one("insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values($1,$2,$3,$4,'cover','image/png',$5,$6,10,1024,1536,'{}','{}') returning id,revision_id",[id,rev,owner,f.project.id,`accounts/${owner}/artifacts/${id}/revisions/${rev}/cover/${hash}.png`,hash]);};
  const older=await artifact('1'.repeat(64)),newer=await artifact('2'.repeat(64));
  await embedded.query("insert into project_covers(account_id,project_id,artifact_id,artifact_revision_id,source,actor_user_id,created_at) values($1,$2,$3,$4,'uploaded',$5,now()-interval '1 minute')",[owner,f.project.id,older.id,older.revision_id,user]);
  const current=await one("insert into project_covers(account_id,project_id,artifact_id,artifact_revision_id,source,actor_user_id) values($1,$2,$3,$4,'uploaded',$5) returning id",[owner,f.project.id,newer.id,newer.revision_id,user]);
  const state=(await req('GET',`/projects/${f.project.id}/cover`)).json();
  expect(state.cover.id).toBe(current.id);expect(state.cover.source).toBe('uploaded');expect(state.cover.width).toBe(1024);
  await expect(embedded.query("update project_covers set source='generated' where id=$1",[current.id])).rejects.toThrow();
 });
});
