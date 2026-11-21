import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {emptyScene} from '@morpheus-wire/spatial';
import {createMutationService,DomainError} from './core.js';
import {registerVideoPlanRoutes,assertVideoInputs} from './video-plans.js';
// Embedded PostgreSQL contract tests only; no real media, provider responses or live records.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{
 const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{
  if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};
  const params:any[]=[];let query=parts[0]??'';
  values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value){query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';}else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);
 };sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;
}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID(),otherUser=randomUUID();let accountId:string,otherAccount:string,projectId:string,productionId:string,masterId:string,masterRevision:string,boardRevision:string;
const originalEnv={REPLICATE_API_TOKEN:process.env.REPLICATE_API_TOKEN,SUPABASE_URL:process.env.SUPABASE_URL,SUPABASE_SECRET_KEY:process.env.SUPABASE_SECRET_KEY};
async function one(query:string,params:unknown[]=[]){return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{
 process.env.REPLICATE_API_TOKEN='unused-embedded-no-provider-dispatch';process.env.SUPABASE_URL='https://embedded.invalid';process.env.SUPABASE_SECRET_KEY='embedded-no-storage';
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of (await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));
 await embedded.query('insert into auth.users values($1),($2)',[user,otherUser]);accountId=(await one("insert into accounts(user_id,display_name) values($1,'Unit segment planner') returning id",[user])).id;otherAccount=(await one("insert into accounts(user_id,display_name) values($1,'Other unit account') returning id",[otherUser])).id;
 projectId=(await one("insert into projects(account_id,name) values($1,'Isolated video planning fixture') returning id",[accountId])).id;productionId=(await one("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Unit production','video') returning id",[accountId,projectId])).id;
 await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{"+'"media_format":"3d"'+"}','Restrained graphite style.')",[accountId,projectId]);
 const momentId=randomUUID(),momentRevision=randomUUID();await embedded.query("insert into moments(revision_id,id,account_id,project_id,production_id,name,scene_revision_id,scene_state,capture_storage_path,capture_hash,capture_width,capture_height) values($1,$2,$3,$4,$5,'Unit moment',gen_random_uuid(),$6,'isolated-only',repeat('a',64),1280,720)",[momentRevision,momentId,accountId,projectId,productionId,JSON.stringify(emptyScene())]);
 boardRevision=(await one('insert into storyboards(account_id,project_id,production_id,state) values($1,$2,$3,$4) returning revision_id',[accountId,projectId,productionId,JSON.stringify({entries:[{id:randomUUID(),moment_id:momentId,moment_revision_id:momentRevision,duration_ticks:20*24000,transition:'cut'}],cues:[]})])).revision_id;
 masterId=randomUUID();masterRevision=randomUUID();
 await embedded.query("insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values($1,$2,$3,$4,$5,'animatic','video/mp4',$6,repeat('b',64),1,1280,720,$7,$8)",[masterId,masterRevision,accountId,projectId,productionId,`accounts/${accountId}/artifacts/${masterId}/revisions/${masterRevision}/isolated-only-not-live`,JSON.stringify({duration_ticks:20*24000}),JSON.stringify({storyboard_revision_id:boardRevision})]);
 app.setErrorHandler((error,_req,reply)=>reply.code(error instanceof DomainError?error.status:error instanceof z.ZodError?422:500).send({error:error instanceof DomainError?error.code:error instanceof z.ZodError?'validation_failed':'unexpected_test_error'}));
 app.register(async secured=>registerVideoPlanRoutes(secured,{db,actor:req=>String(req.headers['x-unit-actor']??user),account:async id=>({id:id===user?accountId:otherAccount,display_name:'Unit',status:'active'}),mutate:createMutationService(db)}),{prefix:'/api'});await app.ready();
});
afterAll(async()=>{for(const [k,v] of Object.entries(originalEnv)){if(v===undefined)delete process.env[k];else process.env[k]=v;}await app.close();await embedded.close();});
const input=()=>({master_artifact_id:masterId,master_artifact_revision_id:masterRevision,expected_storyboard_revision_id:boardRevision,segment_seconds:8,narrative_direction:'Keep the approved action.',coverage_reviewed:true,coverage_review_note:'Complete isolated master review.',coverage:[]});
async function plan(body=input(),actor=user,key=randomUUID()){return app.inject({method:'POST',url:`/api/productions/${productionId}/video-plans`,headers:{'idempotency-key':key,'x-unit-actor':actor},payload:body});}
describe('durable segment planning without provider substitution',()=>{
 it('creates one pinned full-master plan and queued local segment job idempotently',async()=>{
  const key=randomUUID(),response=await plan(input(),user,key);expect(response.statusCode,response.body).toBe(200);const body=response.json();expect(body.plan.manifest.segments).toHaveLength(3);expect(body.plan.manifest.segments[2].end_tick).toBe(20*24000);expect(body.plan.manifest.segments[0].readiness_issues).toEqual([]);expect(body.plan.manifest.segments[0].route).toBe('seedance');expect(body.plan.manifest.segments[0].model).toEqual({provider:'replicate',slug:'bytedance/seedance-2.0-fast',version:'8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158'});expect(body.plan.manifest.segments[0].input_mapping.not_sent.map((row:any)=>row.input)).toEqual(['terminal_frame']);expect(body.plan.manifest.segments[1].input_mapping.not_sent.map((row:any)=>row.reason)).toContain('predecessor_not_validated');expect(body.plan.manifest.segments[0].prompt).toContain('[Video1]');expect(body.paid_generation_dispatched).toBe(false);
  const repeat=await plan(input(),user,key);expect(repeat.statusCode).toBe(200);expect(repeat.json().plan.id).toBe(body.plan.id);expect((await one('select count(*)::int as n from mw2_private.jobs')).n).toBe(1);expect((await one('select count(*)::int as n from mw2_private.provider_calls')).n).toBe(0);
 });
 it('rejects cross-account and changed master/storyboard pins before planning',async()=>{
  expect((await plan(input(),otherUser)).statusCode).toBe(404);expect((await plan({...input(),master_artifact_revision_id:randomUUID()})).statusCode).toBe(409);expect((await plan({...input(),expected_storyboard_revision_id:randomUUID()})).statusCode).toBe(409);
 });
 it('dispatches one Seedance segment only with acknowledged unsent inputs, an allowance and a machine-validated predecessor',async()=>{
  const created=(await plan({...input(),segment_seconds:7})).json(),planId=created.plan.id,segments=created.plan.manifest.segments as any[]; // 7 s intervals so animatic + predecessor stay within the 15 s reference-video limit
  // Stand in for the local segment-preparation job: the clean interval files and segment rows it would publish (isolated fixture only).
  for(const segment of segments.slice(0,2)){
   await embedded.query("insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values($1,$2,$3,$4,$5,'animatic_segment','video/mp4',$6,repeat('d',64),1,1280,720,$7,'{}')",[segment.artifact_id,segment.artifact_revision_id,accountId,projectId,productionId,`accounts/${accountId}/artifacts/${segment.artifact_id}/revisions/${segment.artifact_revision_id}/isolated-only`,JSON.stringify({duration_ticks:segment.duration_ticks})]);
   const {components,prompt,readiness_issues,...manifest}=segment;
   await embedded.query('insert into video_segments(id,revision_id,account_id,project_id,production_id,plan_id,segment_index,artifact_id,artifact_revision_id,manifest,prompt_components,prompt,readiness_issues) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)',[segment.id,segment.revision_id,accountId,projectId,productionId,planId,segment.index,segment.artifact_id,segment.artifact_revision_id,JSON.stringify(manifest),JSON.stringify(components),prompt,JSON.stringify(readiness_issues)]);
  }
  const first=segments[0],second=segments[1];
  const dispatch=(segmentId:string,payload:object,actor=user)=>app.inject({method:'POST',url:`/api/productions/${productionId}/video-segments/${segmentId}/dispatch`,headers:{'idempotency-key':randomUUID(),'x-unit-actor':actor},payload});
  const base={expected_segment_revision_id:first.revision_id,max_cost_usd:1,resolution:'480p',acknowledged_unsent_inputs:['terminal_frame']};
  expect((await dispatch(first.id,{...base,acknowledged_unsent_inputs:[]})).json().error).toBe('unsent_inputs_not_acknowledged');
  expect((await dispatch(first.id,{...base,max_cost_usd:0.5})).json().error).toBe('video_allowance_below_estimate'); // 7 s × $0.08 = $0.56
  expect((await dispatch(first.id,base)).json().error).toBe('provider_spend_authorization_required');
  await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,5,'Embedded test only')",[accountId]);
  expect((await dispatch(second.id,{...base,expected_segment_revision_id:second.revision_id,acknowledged_unsent_inputs:['terminal_frame','predecessor_clip']})).json().error).toBe('predecessor_clip_not_validated');
  const queued=await dispatch(first.id,base);expect(queued.statusCode,queued.body).toBe(200);const body=queued.json();
  expect(body.operation.status).toBe('queued');expect(body.estimate_usd).toBe(0.56);expect(body.inputs_sent.map((row:any)=>row.field)).toEqual(['prompt','reference_videos[0]']);expect(body.review_required).toBe(false);
  const op=await one('select input_snapshot,status from operations where id=$1',[body.operation.id]);expect(op.status).toBe('queued');expect(op.input_snapshot.model.version).toBe('8a876cb913d631d9a4d47b3f777df7326d5571f37c49ed020fdcf4103240b158');expect(op.input_snapshot.animatic.content_hash).toBe('d'.repeat(64));expect(op.input_snapshot.predecessor).toBeNull();
  expect((await one("select count(*)::int as n from mw2_private.jobs where kind='video.generate_segment'")).n).toBe(1);expect(Number((await one('select held_usd from mw2_private.provider_budgets where account_id=$1',[accountId])).held_usd)).toBeCloseTo(1.2);expect(queued.json().execution_multiplier).toBe(1.2);
  expect((await one('select count(*)::int as n from mw2_private.provider_calls')).n).toBe(0); // nothing reaches the provider from the request path
  const again=await dispatch(first.id,base);expect(again.json().already_dispatched).toBe(true);expect(again.json().operation.id).toBe(body.operation.id);
  const outputId=randomUUID(),outputRevision=randomUUID(),clipArtifact=randomUUID(),clipRevision=randomUUID();
  await embedded.query("update operations set status='succeeded' where id=$1",[body.operation.id]);
  await embedded.query("insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values($1,$2,$3,$4,$5,'video_clip','video/mp4',$6,repeat('e',64),1,854,480,$7,'{}',$8)",[clipArtifact,clipRevision,accountId,projectId,productionId,`accounts/${accountId}/artifacts/${clipArtifact}/revisions/${clipRevision}/isolated-only`,JSON.stringify({duration_ticks:first.duration_ticks}),body.operation.id]);
  await embedded.query("insert into video_outputs(id,revision_id,account_id,project_id,production_id,segment_id,artifact_id,artifact_revision_id,mode,validation,operation_id) values($1,$2,$3,$4,$5,$6,$7,$8,'sequential_segment',$9,$10)",[outputId,outputRevision,accountId,projectId,productionId,first.id,clipArtifact,clipRevision,JSON.stringify({continuation_eligible:true,validated_clip:true,review_required:false}),body.operation.id]);
  const chained=await dispatch(second.id,{...base,expected_segment_revision_id:second.revision_id,acknowledged_unsent_inputs:['terminal_frame']});expect(chained.statusCode,chained.body).toBe(200);
  const chainedOp=await one('select input_snapshot from operations where id=$1',[chained.json().operation.id]);expect(chainedOp.input_snapshot.predecessor.output_id).toBe(outputId);expect(chainedOp.input_snapshot.input_mapping.sent.find((row:any)=>row.input==='predecessor_clip').field).toBe('reference_videos[1]');
  const listed=await app.inject({method:'GET',url:`/api/productions/${productionId}/video-plans`,headers:{'x-unit-actor':user}});expect(listed.statusCode).toBe(200);expect(listed.json().outputs[0].validation.continuation_eligible).toBe(true);expect(listed.json().capabilities.seedance.dispatch_enabled).toBe(true);expect(listed.json().capabilities.seedance.requested_model).toBe('bytedance/seedance-2.0-fast');expect(listed.json().capabilities.seedance.fallback).toEqual({provider:'xai',slug:'grok-imagine-video-1.5',role:'live_action_person_visible',automatic_failover:false});expect(listed.json().segments[0].readiness_issues).not.toContain('seedance_2_5_lite_exact_mapping_unverified');
  const humanGate=await app.inject({method:'POST',url:`/api/productions/${productionId}/video-outputs/${outputId}/review`,headers:{'idempotency-key':randomUUID(),'x-unit-actor':user},payload:{decision:'accepted'}});
  expect(humanGate.statusCode).toBe(404);
 });
 it('fences a prepared plan when a source revision set changes',async()=>{
  const response=await plan(),planId=response.json().plan.id;await db.begin(tx=>assertVideoInputs(tx,accountId,planId));
  await embedded.query("insert into sources(account_id,project_id,title,authored_text,content_hash) values($1,$2,'Isolated new source','Source text.',repeat('c',64))",[accountId,projectId]);
  await expect(db.begin(tx=>assertVideoInputs(tx,accountId,planId))).rejects.toThrow('video_source_revisions_changed');
 });
});
