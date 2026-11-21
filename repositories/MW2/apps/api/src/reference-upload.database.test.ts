import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {createHash,randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import sharp from 'sharp';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect,vi} from 'vitest';
import {z} from 'zod';
import {emptyDossier} from '@morpheus-wire/contracts';
// Storage is the only external dependency of an upload; it is replaced with a deterministic in-memory recorder here.
// Nothing is uploaded anywhere. Isolated embedded PostgreSQL, no application data.
const stored:Record<string,Buffer>={};
vi.mock('./media-storage.js',async importOriginal=>{const actual=await importOriginal<typeof import('./media-storage.js')>();return {...actual,ensureArtifactBucket:async()=>{},mediaStorage:()=>({}) as any,signedArtifactUrl:async(path:string)=>`signed:${path}`,
 uploadArtifactBytes:async(accountId:string,artifactId:string,revisionId:string,role:string,bytes:Buffer,mimeType:string,extension:string)=>{const content_hash=createHash('sha256').update(bytes).digest('hex');const storage_path=`accounts/${accountId}/artifacts/${artifactId}/revisions/${revisionId}/${role}/${content_hash}.${extension}`;stored[storage_path]=bytes;return {storage_path,content_hash,byte_length:bytes.length,media_type:mimeType};}};});
const {createMutationService,DomainError}=await import('./core.js');
const {registerReferenceRoutes}=await import('./reference.js');
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();let owner:string;
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));await embedded.query('insert into auth.users values($1)',[user]);owner=(await one("insert into accounts(user_id,display_name) values($1,'Embedded upload owner') returning id",[user])).id;
 app.addContentTypeParser('application/octet-stream',{parseAs:'buffer',bodyLimit:50_000_000},(_req,body,done)=>done(null,body));
 app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));
 registerReferenceRoutes(app,{db,actor:()=>user,account:async()=>({id:owner,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{await app.close();await embedded.close();});
async function fixture(){
 const project=await one("insert into projects(account_id,name) values($1,'Embedded upload story') returning *",[owner]);
 const run=await one("insert into knowledge_runs(account_id,project_id,operation_id,source_refs) values($1,$2,$3,'[]') returning id",[owner,project.id,(await one("insert into operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,$2,'knowledge.analyze',$3,repeat('a',64),'succeeded',$4) returning id",[owner,project.id,randomUUID(),randomUUID()])).id]);
 const cast=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'cast','established','mara','Mara','',$3,$4,$5) returning *",[owner,project.id,'[]',JSON.stringify(emptyDossier('cast')),run.id]);
 const location=await one("insert into entities(account_id,project_id,entity_kind,identity_status,tag,display_name,summary,evidence,dossier,knowledge_run_id) values($1,$2,'location','established','orchard','Orchard','','[]',$3,$4) returning *",[owner,project.id,JSON.stringify(emptyDossier('location')),run.id]);
 return {project,cast,location};
}
// Generated pixel fixtures for the decoder only; never uploaded anywhere real.
const image=(color:string)=>sharp({create:{width:640,height:640,channels:3,background:color}}).png().toBuffer();
const upload=(projectId:string,bytes:Buffer,headers:Record<string,string>)=>app.inject({method:'POST',url:`/projects/${projectId}/references/upload`,headers:{'idempotency-key':randomUUID(),'content-type':'application/octet-stream','x-media-type':'image/png',...headers},payload:bytes});
describe('owner-supplied reference plates',()=>{
 it('validates the subject, style and lineage before anything is stored',async()=>{
  const f=await fixture(),bytes=await image('#336699');
  const base={'x-entity-id':f.cast.id,'x-entity-revision-id':f.cast.revision_id,'x-kind':'root','x-branch-label':'Root%20identity'};
  expect((await upload(f.project.id,bytes,base)).json().error).toBe('project_style_required');
  await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{}','Ink wash.')",[owner,f.project.id]);
  expect((await upload(f.project.id,bytes,{...base,'x-entity-id':f.location.id,'x-entity-revision-id':f.location.revision_id})).json().error).toBe('location_requires_spatial_hero_capture');
  expect((await upload(f.project.id,bytes,{...base,'x-entity-revision-id':randomUUID()})).json().error).toBe('entity_revision_changed');
  expect((await upload(f.project.id,bytes,{...base,'x-kind':'age'})).json().error).toBe('reference_input_required');
  expect((await upload(f.project.id,bytes,{...base,'x-kind':'state','x-parent-reference-id':randomUUID()})).json().error).toBe('reference_input_required');
  const small=await sharp({create:{width:200,height:200,channels:3,background:'#000000'}}).png().toBuffer();
  expect((await upload(f.project.id,small,base)).json().error).toBe('reference_too_small');
  expect((await upload(f.project.id,bytes,{...base,'x-media-type':'image/jpeg'})).json().error).toBe('reference_mime_mismatch');
  expect(Object.keys(stored)).toHaveLength(0);
 });
 it('publishes the upload as a root plate with lineage, plan and provenance, then derives a state from it once selected',async()=>{
  const f=await fixture();await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{}','Ink wash.')",[owner,f.project.id]);
  const bytes=await image('#996633'),base={'x-entity-id':f.cast.id,'x-entity-revision-id':f.cast.revision_id,'x-kind':'root','x-branch-label':'Root%20identity'};
  const first=await upload(f.project.id,bytes,base);expect(first.statusCode,first.body).toBe(200);expect(first.json().selection_required).toBe(true);
  const reference=await one('select * from reference_images where id=$1',[first.json().reference_id]);
  expect(reference.origin).toBe('uploaded');expect(reference.kind).toBe('root');expect(reference.root_reference_id).toBe(reference.id);expect(reference.entity_revision_id).toBe(f.cast.revision_id);
  expect((await one('select status,prompt from reference_plans where id=$1',[reference.plan_id]))).toEqual({status:'uploaded',prompt:'User-supplied reference image; no generation prompt.'});
  expect((await one('select operation_type,status from operations where id=$1',[reference.operation_id]))).toEqual({operation_type:'reference.upload.publish',status:'succeeded'});
  const artifact=await one('select media_kind,content_hash,width,provenance from media_artifacts where id=$1',[reference.artifact_id]);
  expect(artifact.media_kind).toBe('image');expect(artifact.width).toBe(640);expect(artifact.provenance.origin).toBe('user_upload');expect(stored[Object.keys(stored)[0]!]!.equals(bytes)).toBe(true);
  // The same bytes again for the same identity are recognized, not duplicated.
  const again=await upload(f.project.id,bytes,base);expect(again.json()).toEqual({reference_id:reference.id,duplicate:true});
  // A derived state needs the root to be selected first.
  const stateBytes=await image('#113355');
  expect((await upload(f.project.id,stateBytes,{...base,'x-kind':'state','x-branch-label':'Wet%20coat','x-parent-reference-id':reference.id})).json().error).toBe('reference_input_must_be_selected');
  const selected=await app.inject({method:'POST',url:`/projects/${f.project.id}/references/${reference.id}/select`,headers:{'idempotency-key':randomUUID()},payload:{expected_revision_id:reference.revision_id}});expect(selected.statusCode,selected.body).toBe(200);
  const state=await upload(f.project.id,stateBytes,{...base,'x-kind':'state','x-branch-label':'Wet%20coat','x-parent-reference-id':reference.id});expect(state.statusCode,state.body).toBe(200);
  const derived=await one('select kind,root_reference_id,parent_reference_id,origin from reference_images where id=$1',[state.json().reference_id]);
  expect(derived).toEqual({kind:'state',root_reference_id:reference.id,parent_reference_id:reference.id,origin:'uploaded'});
  const listed=(await app.inject({method:'GET',url:`/projects/${f.project.id}/references`})).json();
  expect(listed.references.find((r:any)=>r.id===reference.id).origin).toBe('uploaded');expect(listed.references.find((r:any)=>r.id===reference.id).selected).toBe(true);
 });
});
