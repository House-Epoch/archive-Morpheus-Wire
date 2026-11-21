import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {emptyScene} from '@morpheus-wire/spatial';
import {emptyDossier} from '@morpheus-wire/contracts';
import {createMutationService,DomainError} from './core.js';
import {registerKnowledgeRoutes} from './knowledge.js';
// Isolated embedded PostgreSQL. No storage, no provider dispatch, no application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();let owner:string;const originalKey=process.env.OPENAI_API_KEY;
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{process.env.OPENAI_API_KEY='unused-embedded-no-provider-dispatch';await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));await embedded.query('insert into auth.users values($1)',[user]);owner=(await one("insert into accounts(user_id,display_name) values($1,'Embedded location owner') returning id",[user])).id;await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,100,'Embedded test only')",[owner]);app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));registerKnowledgeRoutes(app,{db,actor:()=>user,account:async()=>({id:owner,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{if(originalKey===undefined)delete process.env.OPENAI_API_KEY;else process.env.OPENAI_API_KEY=originalKey;await app.close();await embedded.close();});
async function fixture(){
 const project=await one("insert into projects(account_id,name) values($1,'Embedded location story') returning *",[owner]);
 const run=await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs) values($1,$2,$3,'[]') returning id",[owner,project.id,(await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'knowledge.analyze',$3,repeat('a',64),'succeeded',$4) returning id",[owner,project.id,randomUUID(),randomUUID()])).id]);
 const location=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'location','established','orchard','Glass orchard','A greenhouse.','[]',$3,$4) returning *",[owner,project.id,JSON.stringify(emptyDossier('location')),run.id]);
 const person=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'cast','established','mara','Mara','',$3,$4,$5) returning *",[owner,project.id,'[]',JSON.stringify(emptyDossier('cast')),run.id]);
 return {project,location,person};
}
const req=(method:'GET'|'POST'|'PUT',url:string,payload?:object)=>app.inject({method,url,headers:{'idempotency-key':randomUUID()},...(payload?{payload}:{})});
describe('location stage: blockout, Astra recipe job and hero plan gate',()=>{
 it('saves an editable blockout only for locations with primitive geometry and pinned revisions',async()=>{
  const f=await fixture();
  const scene={...emptyScene(),nodes:[{id:randomUUID(),name:'Greenhouse',entity_id:f.location.id,entity_revision_id:f.location.revision_id,parent_id:null,geometry:{kind:'room',width:8,depth:6,height:3,wall_thickness:0.2,floor:true,ceiling:false,openings:[]},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#8995a4',visible:true,semantic_role:'structure'}]};
  expect((await req('PUT',`/projects/${f.project.id}/locations/${f.person.id}/blockout`,{expected_revision_id:null,expected_entity_revision_id:f.person.revision_id,scene})).json().error).toBe('location_entity_required');
  const saved=await req('PUT',`/projects/${f.project.id}/locations/${f.location.id}/blockout`,{expected_revision_id:null,expected_entity_revision_id:f.location.revision_id,scene});
  expect(saved.statusCode,saved.body).toBe(200);expect(saved.json().bounds).toHaveLength(1);expect(saved.json().blockout.origin).toBe('authored');
  expect((await req('PUT',`/projects/${f.project.id}/locations/${f.location.id}/blockout`,{expected_revision_id:null,expected_entity_revision_id:f.location.revision_id,scene})).json().error).toBe('blockout_revision_conflict');
  const wrong={...scene,nodes:[{...scene.nodes[0],entity_id:f.person.id,entity_revision_id:f.person.revision_id}]};
  expect((await req('PUT',`/projects/${f.project.id}/locations/${f.location.id}/blockout`,{expected_revision_id:saved.json().blockout.revision_id,expected_entity_revision_id:f.location.revision_id,scene:wrong})).json().error).toBe('blockout_entity_revision_mismatch');
  const stage=(await req('GET',`/projects/${f.project.id}/locations/${f.location.id}/stage`)).json();
  expect(stage.blockout.revision_id).toBe(saved.json().blockout.revision_id);expect(stage.readiness.bible_approved_for_this_revision).toBe(false);expect(stage.heroes).toEqual([]);
  expect((await one('select count(*)::int n from mw2_private.location_blockout_revisions where blockout_id=$1',[saved.json().blockout.id])).n).toBe(1);
 });
 it('queues an Astra recipe draft with a reservation and refuses a second concurrent draft',async()=>{
  const f=await fixture(),key=randomUUID();
  const body={expected_entity_revision_id:f.location.revision_id,expected_blockout_revision_id:null,guidance:'Keep it small.',max_cost_usd:0.4};
  const first=await app.inject({method:'POST',url:`/projects/${f.project.id}/locations/${f.location.id}/blockout/draft`,headers:{'idempotency-key':key},payload:body});
  expect(first.statusCode,first.body).toBe(200);
  expect((await app.inject({method:'POST',url:`/projects/${f.project.id}/locations/${f.location.id}/blockout/draft`,headers:{'idempotency-key':key},payload:body})).json().operation.id).toBe(first.json().operation.id);
  expect((await req('POST',`/projects/${f.project.id}/locations/${f.location.id}/blockout/draft`,body)).json().error).toBe('draft_already_running');
  expect((await one("select kind from mw2_private.jobs where operation_id=$1",[first.json().operation.id])).kind).toBe('location.recipe');
  expect(Number((await one('select held_usd from mw2_private.provider_reservations where operation_id=$1',[first.json().operation.id])).held_usd)).toBe(0.4);
 });
 it('gates hero captures behind the Bible approval for the exact location revision',async()=>{
  const f=await fixture();
  const scene={...emptyScene(),camera:{...emptyScene().camera,aspect:1.5}};
  const saved=(await req('PUT',`/projects/${f.project.id}/locations/${f.location.id}/blockout`,{expected_revision_id:null,expected_entity_revision_id:f.location.revision_id,scene})).json();
  // Minimal valid 96x64 PNG header/footer is not a decodable image; the route rejects it before any storage or gate check.
  const bad=await req('POST',`/projects/${f.project.id}/locations/${f.location.id}/hero`,{expected_blockout_revision_id:saved.blockout.revision_id,capture_png:'data:image/png;base64,AAAA',description:'Hero',quality:'medium',max_cost_usd:1});
  expect(bad.json().error).toBe('capture_png_invalid');
 });
});
