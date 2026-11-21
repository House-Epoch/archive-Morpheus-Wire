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
import {registerStagingRoutes,resolveEventPacket} from './staging.js';
// Isolated embedded PostgreSQL. No storage, no provider dispatch, no application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();let owner:string;const originalKey=process.env.OPENAI_API_KEY;
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{process.env.OPENAI_API_KEY='unused-embedded-no-provider-dispatch';await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));await embedded.query('insert into auth.users values($1)',[user]);owner=(await one("insert into accounts(user_id,display_name) values($1,'Embedded staging owner') returning id",[user])).id;await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,100,'Embedded test only')",[owner]);app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));registerStagingRoutes(app,{db,actor:()=>user,account:async()=>({id:owner,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{if(originalKey===undefined)delete process.env.OPENAI_API_KEY;else process.env.OPENAI_API_KEY=originalKey;await app.close();await embedded.close();});
async function fixture(){
 const project=await one("insert into projects(account_id,name) values($1,'Embedded staging story') returning *",[owner]);
 const production=await one("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Unit film','video') returning *",[owner,project.id]);
 const operation=await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'knowledge.analyze',$3,repeat('a',64),'succeeded',$4) returning id",[owner,project.id,randomUUID(),randomUUID()]);
 const run=await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs) values($1,$2,$3,'[]') returning id",[owner,project.id,operation.id]);
 const entity=async(kind:string,tag:string,name:string)=>one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,$3,'established',$4,$5,'','[]',$6,$7) returning *",[owner,project.id,kind,tag,name,JSON.stringify(emptyDossier(kind)),run.id]);
 const orchard=await entity('location','orchard','Glass orchard'),mara=await entity('cast','mara','Mara'),box=await entity('prop','tin_box','Tin box');
 const event=await one("insert into events(account_id,project_id,title,description,time_description,time_certainty,location_entity_id,knowledge_run_id,evidence) values($1,$2,'Mara finds the box','','dusk','established',$3,$4,'[]') returning *",[owner,project.id,orchard.id,run.id]);
 for(const e of [mara,box,orchard])await embedded.query('insert into event_participants(account_id,project_id,event_id,entity_id) values($1,$2,$3,$4)',[owner,project.id,event.id,e.id]);
 return {project,production,orchard,mara,box,event};
}
const req=(method:'GET'|'POST',url:string,payload?:object)=>app.inject({method,url,headers:{'idempotency-key':randomUUID()},...(payload?{payload}:{})});
describe('event staging: resolver readiness and Astra proposal queue',()=>{
 it('resolves the event packet, treats locations as anchors and reports blockout readiness',async()=>{
  const f=await fixture();
  let packet=await resolveEventPacket(db,owner,f.project.id,f.event.id);
  expect(packet.readiness).toEqual({location:'blockout_missing',subjects:[{key:'mara',display_name:'Mara',kind:'cast',status:'blockout_only'},{key:'tin_box',display_name:'Tin box',kind:'prop',status:'blockout_only'}],blocked:true});
  expect((await req('POST',`/productions/${f.production.id}/staging/propose`,{event_id:f.event.id,expected_scene_revision_id:null,guidance:'',max_cost_usd:0.5})).json().error).toBe('location_blockout_required');
  const scene={...emptyScene(),nodes:[{id:randomUUID(),name:'Orchard rows',entity_id:f.orchard.id,entity_revision_id:f.orchard.revision_id,parent_id:null,geometry:{kind:'room',width:8,depth:6,height:3,wall_thickness:0.2,floor:true,ceiling:false,openings:[]},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#8995a4',visible:true,semantic_role:'structure'}]};
  await embedded.query('insert into location_blockouts(account_id,project_id,entity_id,entity_revision_id,state) values($1,$2,$3,$4,$5)',[owner,f.project.id,f.orchard.id,f.orchard.revision_id,JSON.stringify(scene)]);
  packet=await resolveEventPacket(db,owner,f.project.id,f.event.id);
  expect(packet.readiness.blocked).toBe(false);expect(packet.anchors.map(a=>a.key)).toEqual(['orchard_rows']);
  const http=(await req('GET',`/productions/${f.production.id}/staging/events/${f.event.id}/packet`)).json();
  expect(http.readiness.location).toBe('blockout_ready');expect(http.blockout.revision_id).toBeTruthy();
 });
 it('queues one Astra staging proposal per production with a reservation and scene revision pin',async()=>{
  const f=await fixture();
  await embedded.query('insert into location_blockouts(account_id,project_id,entity_id,entity_revision_id,state) values($1,$2,$3,$4,$5)',[owner,f.project.id,f.orchard.id,f.orchard.revision_id,JSON.stringify(emptyScene())]);
  const body={event_id:f.event.id,expected_scene_revision_id:null,guidance:'Keep it quiet.',max_cost_usd:0.5},key=randomUUID();
  const first=await app.inject({method:'POST',url:`/productions/${f.production.id}/staging/propose`,headers:{'idempotency-key':key},payload:body});
  expect(first.statusCode,first.body).toBe(200);expect(first.json().readiness.blocked).toBe(false);
  expect((await app.inject({method:'POST',url:`/productions/${f.production.id}/staging/propose`,headers:{'idempotency-key':key},payload:body})).json().operation.id).toBe(first.json().operation.id);
  expect((await req('POST',`/productions/${f.production.id}/staging/propose`,body)).json().error).toBe('staging_already_running');
  expect((await req('POST',`/productions/${f.production.id}/staging/propose`,{...body,expected_scene_revision_id:randomUUID()})).json().error).toBe('scene_revision_conflict');
  expect((await one("select kind from mw2_private.jobs where operation_id=$1",[first.json().operation.id])).kind).toBe('staging.propose');
  expect(Number((await one('select held_usd from mw2_private.provider_reservations where operation_id=$1',[first.json().operation.id])).held_usd)).toBe(0.5);
  expect((await req('GET',`/productions/${f.production.id}/staging/plans`)).json().plans[0].status).toBe('queued');
 });
});
