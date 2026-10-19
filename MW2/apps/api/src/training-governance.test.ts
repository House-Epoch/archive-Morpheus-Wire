import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { createHash,randomUUID } from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import { afterAll,beforeAll,describe,expect,it } from 'vitest';
import { assertExecutionAuthority,createMutationService,DomainError } from './core.js';
import { registerTrainingGovernanceRoutes } from './training-governance.js';
import { registerDeletionPlanRoutes } from './deletion-plans.js';
import { registerPlatformRoutes } from './platform.js';

// Embedded SQL and explicit test identities. No fixture is written to the application DB.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql {const sql:any=(parts:string|TemplateStringsArray,...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};const params:any[]=[];let query=parts[0]??'';values.forEach((v,i)=>{if(v&&typeof v==='object'&&'identifier'in v)query+=v.identifier;else{params.push(v);query+=`$${params.length}`;}query+=parts[i+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()});
const user='50000000-0000-4000-8000-000000000001',staff='50000000-0000-4000-8000-000000000002';
let accountId:string,staffAccount:string,first:any,second:any,firstExample:string,secondExample:string,datasetId:string,runId:string;
async function one(query:string,params:unknown[]=[]) {return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
async function request(url:string,payload:object,admin=false) {return app.inject({method:'POST',url:`/api${url}`,headers:{'idempotency-key':randomUUID(),'x-unit-actor':admin?staff:user},payload});}
async function story(name:string,text:string) {
 const project=await one('insert into projects(account_id,name) values($1,$2) returning *',[accountId,name]);
 const source=await one('insert into sources(account_id,project_id,title,authored_text,content_hash) values($1,$2,$3,$4,$5) returning *',[accountId,project.id,name,text,createHash('sha256').update(text).digest('hex')]);
 const operationId=randomUUID(),runId=randomUUID();
 await embedded.query("insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values($1::uuid,$2,$3,'knowledge.analyze',$1::text,repeat('a',64),'succeeded',gen_random_uuid(),$4)",[operationId,accountId,project.id,JSON.stringify({knowledge_run_id:runId,source_refs:[{id:source.id,revision_id:source.revision_id}]})]);
 await embedded.query("insert into knowledge_runs(id,account_id,project_id,operation_id,source_refs,status) values($1,$2,$3,$4,'[]','completed')",[runId,accountId,project.id,operationId]);
 const entity=await one("insert into entities(account_id,project_id,entity_kind,tag,display_name,summary,evidence,knowledge_run_id) values($1,$2,'prop','unit_prop','Unit prop',$3,'[]',$4) returning *",[accountId,project.id,text,runId]);
 return {project,source,entity,operationId};
}
const contribution=(operationId:string)=>({operation_id:operationId,rights_note:'Unit-owned original text.',redaction_note:'Reviewed isolated fixture data.',redact_terms:[] as string[]});
async function contribute(operationId:string) {const input=contribution(operationId),preview=await request('/account/training/preview',input);expect(preview.statusCode).toBe(200);const saved=await request('/account/training/examples',{...input,reviewed_snapshot_hash:preview.json().snapshot_hash,confirmed:true});expect(saved.statusCode).toBe(200);return saved.json().example.id as string;}
beforeAll(async()=>{
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const name of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919190823_provider_reservation_recovery.sql','20260919192133_platform_accounts_library_governance.sql','20260919193409_scoped_remote_mcp_oauth.sql','20260919194935_operation_controls_notifications.sql','20260919200155_training_governance_deletion_plans.sql','20260919202426_governance_consent_publication_notifications.sql','20260919232803_service_readiness_heartbeats.sql','20260920180000_commercial_ops_motion.sql','20260920210000_evening_notifications_purge.sql'])await embedded.exec(await readFile(new URL(`../../../supabase/migrations/${name}`,import.meta.url),'utf8'));
 await embedded.query('insert into auth.users values($1),($2)',[user,staff]);
 accountId=(await one("insert into accounts(user_id,display_name) values($1,'Unit contributor') returning id",[user])).id;
 staffAccount=(await one("insert into accounts(user_id,display_name) values($1,'Unit staff') returning id",[staff])).id;
 await embedded.query("insert into account_roles(account_id,role) values($1,'admin')",[staffAccount]);
 first=await story('Unit lantern','A brass lantern lights the deserted platform.');second=await story('Unit orchard','Silver leaves drift over the sleeping orchard.');
 app.setErrorHandler((error,_req,reply)=>reply.code(error instanceof DomainError?error.status:500).send({error:error instanceof DomainError?error.code:'unexpected_test_error'}));
 app.register(async secured=>{const context={db,actor:(req:any)=>String(req.headers['x-unit-actor']??user),account:async(id:string)=>({id:id===user?accountId:staffAccount,display_name:'Unit account',status:'active'}),mutate:createMutationService(db)};registerPlatformRoutes(secured,context);registerTrainingGovernanceRoutes(secured,context);registerDeletionPlanRoutes(secured,context);},{prefix:'/api'});
 await app.ready();
});
afterAll(async()=>{await app.close();await embedded.close();});
describe('training governance and deletion contracts',()=>{
 it('collects nothing automatically and requires current optional training consent',async()=>{
  expect((await one('select count(*)::int as count from training_examples')).count).toBe(0);
  expect((await request('/account/training/preview',contribution(first.operationId))).statusCode).toBe(403);
  const notice=await one("insert into legal_documents(kind,title,version,body,content_hash,status,effective_at) values('training','Unit notice','unit-v1','Unit notice body',repeat('a',64),'published',now()) returning id");
  const consent=await request('/account/consents',{purpose:'training',decision:'granted',document_id:notice.id});expect(consent.statusCode).toBe(200);
 });
 it('requires the reviewed snapshot and stores redactions without rewriting source canon',async()=>{
  const input={...contribution(first.operationId),redact_terms:['brass']};const preview=await request('/account/training/preview',input);expect(preview.statusCode).toBe(200);expect(JSON.stringify(preview.json().snapshot)).not.toContain('brass');
  expect((await request('/account/training/examples',{...input,reviewed_snapshot_hash:'0'.repeat(64),confirmed:true})).statusCode).toBe(409);
  const saved=await request('/account/training/examples',{...input,reviewed_snapshot_hash:preview.json().snapshot_hash,confirmed:true});expect(saved.statusCode).toBe(200);firstExample=saved.json().example.id;
  expect((await one('select authored_text from sources where id=$1',[first.source.id])).authored_text).toContain('brass');
  const evidence=await one("select input_snapshot from operations where operation_type='training.example.contribute'");expect(JSON.stringify(evidence.input_snapshot.redact_terms)).not.toContain('brass');
  await expect(embedded.query("update training_examples set snapshot='{}' where id=$1",[firstExample])).rejects.toThrow(/immutable/);
 });
 it('denies member dataset materialization and requires independent split lineages',async()=>{
  const payload={name:'Unit dataset',example_ids:[firstExample,firstExample],evaluation_percent:20};
  expect((await request('/admin/training/datasets',payload)).statusCode).toBe(403);
  expect((await request('/admin/training/datasets',payload,true)).statusCode).toBe(409);
  secondExample=await contribute(second.operationId);
  const created=await request('/admin/training/datasets',{...payload,example_ids:[firstExample,secondExample]},true);expect(created.statusCode).toBe(200);datasetId=created.json().dataset.id;
  const splits=(await embedded.query<Record<string,any>>('select split from mw2_private.training_dataset_items where dataset_id=$1',[datasetId])).rows.map(r=>r.split);expect(splits.sort()).toEqual(['evaluation','train']);
 });
 it('evaluates actual stored governance evidence while keeping provider training unavailable',async()=>{
  const evaluated=await request(`/admin/training/datasets/${datasetId}/evaluate`,{},true);expect(evaluated.statusCode).toBe(200);expect(evaluated.json().evaluation.status).toBe('passed');expect(evaluated.json().evaluation.report.scope).toContain('no model quality');
  const requested=await request('/admin/training/runs',{dataset_id:datasetId,provider:'unit-requested-provider',base_model:'unit-requested-model',max_cost_usd:0,confirmed:true},true);expect(requested.statusCode).toBe(200);expect(requested.json().run.status).toBe('blocked');expect(requested.json().provider_dispatched).toBe(false);runId=requested.json().run.id;
 });
 it('withdrawal invalidates datasets and future runs with retained impact evidence',async()=>{
  expect((await request('/account/consents',{purpose:'training',decision:'withdrawn'})).statusCode).toBe(200);
  expect((await one('select mw2_private.training_example_eligible($1) as eligible',[firstExample])).eligible).toBe(false);
  expect((await one('select status from mw2_private.training_datasets where id=$1',[datasetId])).status).toBe('invalidated');
  expect((await one('select status from mw2_private.training_runs where id=$1',[runId])).status).toBe('invalidated');
  expect((await one('select withdrawal_requested_at from mw2_private.training_runs where id=$1',[runId])).withdrawal_requested_at).toBeTruthy();
  expect((await one('select count(*)::int as count from training_withdrawal_impacts where account_id=$1',[accountId])).count).toBe(2);
  const again=await request(`/admin/training/datasets/${datasetId}/evaluate`,{},true);expect(again.json().evaluation.status).toBe('failed');
  expect((await request('/account/training/preview',contribution(first.operationId))).statusCode).toBe(403);
 });
 it('protects training content and platform datasets from unrelated member access',async()=>{
  await embedded.exec('set role authenticated');try{await embedded.query("select set_config('request.jwt.claim.sub',$1,false)",[staff]);expect((await embedded.query('select * from public.training_examples')).rows).toEqual([]);await expect(embedded.query('select * from mw2_private.training_datasets')).rejects.toThrow(/permission denied/);}finally{await embedded.exec('reset role');}
 });
 it('binds deletion confirmation to a fresh manifest and typed name',async()=>{
  const plan=await request(`/projects/${first.project.id}/deletion-plan`,{});expect(plan.statusCode).toBe(200);
  const input={plan_id:plan.json().plan_id,plan_token:plan.json().plan_token,confirmation_name:'Wrong name'};
  expect((await request(`/projects/${first.project.id}/deletion-request`,input)).statusCode).toBe(400);
  await embedded.query("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'New unit production','comic')",[accountId,first.project.id]);
  expect((await request(`/projects/${first.project.id}/deletion-request`,{...input,confirmation_name:first.project.name})).statusCode).toBe(409);
 });
 it('retires a confirmed project while retaining account library and truthful purge status',async()=>{
  const saved=await request('/library',{project_id:first.project.id,entity_id:first.entity.id,expected_revision_id:first.entity.revision_id,rights_note:'Unit-only owned content.'});expect(saved.statusCode).toBe(200);
  const plan=await request(`/projects/${first.project.id}/deletion-plan`,{});expect(plan.statusCode).toBe(200);expect(plan.json().manifest.retained_account_library).toHaveLength(1);
  const confirmed=await request(`/projects/${first.project.id}/deletion-request`,{plan_id:plan.json().plan_id,plan_token:plan.json().plan_token,confirmation_name:first.project.name,action:'archive'});expect(confirmed.statusCode).toBe(200);expect(confirmed.json().physically_deleted).toBe(false);expect(confirmed.json().action).toBe('archive');
  expect((await one('select status from projects where id=$1',[first.project.id])).status).toBe('archived');
  expect((await one('select count(*)::int as count from library_resources where source_project_id=$1',[first.project.id])).count).toBe(1);
  expect((await one('select count(*)::int as count from sources where project_id=$1',[first.project.id])).count).toBe(1);
 });
 it('preserves lineage fields and immutable dataset manifests',async()=>{
  await expect(embedded.query('update training_examples set source_hashes=$2 where id=$1',[firstExample,['rewritten']])).rejects.toThrow(/immutable/);
  await expect(embedded.query("update mw2_private.training_datasets set manifest='{}' where id=$1",[datasetId])).rejects.toThrow(/immutable/);
 });
 it('new consent receipts exclude prior examples and never revive withdrawn lineage',async()=>{
  const notice=await one("select id from legal_documents where kind='training'");
  expect((await request('/account/consents',{purpose:'training',decision:'granted',document_id:notice.id})).statusCode).toBe(200);
  expect((await one('select mw2_private.training_example_eligible($1) as eligible',[secondExample])).eligible).toBe(false);
  const fresh=await contribute(second.operationId);expect((await one('select mw2_private.training_example_eligible($1) as eligible',[fresh])).eligible).toBe(true);
  expect((await request('/account/consents',{purpose:'training',decision:'granted',document_id:notice.id})).statusCode).toBe(200);
  expect((await one('select mw2_private.training_example_eligible($1) as eligible',[fresh])).eligible).toBe(false);
  expect((await one('select reason from training_withdrawal_impacts where example_id=$1',[fresh])).reason).toBe('training_consent_revision_changed');
 });
 it('publishes approved updates with preference-filtered notifications and persistent reads',async()=>{
  expect((await request('/admin/updates',{title:'Unit publication',body:'Isolated unit publication.'})).statusCode).toBe(403);
  await embedded.query("update accounts set preferences=jsonb_set(preferences,'{notifications,product_updates}','true') where id=$1",[accountId]);
  const draft=await request('/admin/updates',{title:'Unit publication',body:'Isolated unit publication.'},true);expect(draft.statusCode).toBe(200);const id=draft.json().update.id;
  const published=await request(`/admin/updates/${id}/publish`,{review_basis:'Isolated fixture review.',confirmation:'PUBLISH'},true);expect(published.statusCode).toBe(200);
  const rows=(await embedded.query<Record<string,any>>("select account_id,publication_id from notifications where update_id=$1",[id])).rows;expect(rows).toHaveLength(1);expect(rows[0]!.account_id).toBe(accountId);expect(rows[0]!.publication_id).toBeTruthy();
  const unread=await app.inject({method:'GET',url:'/api/updates',headers:{'x-unit-actor':user}});expect(unread.json().updates[0].read_at).toBeNull();
  const receipt=await request(`/updates/${id}/read`,{});expect(receipt.statusCode).toBe(200);expect(receipt.json().receipt.read_at).toBeTruthy();
  expect((await one('select read_at from notifications where update_id=$1',[id])).read_at).toBeTruthy();
  const again=await request(`/updates/${id}/read`,{});expect(again.json().receipt.read_at).toBe(receipt.json().receipt.read_at);
 });
 it('checks latest effective policy and retains historical acceptance evidence',async()=>{
  const old=await one("insert into legal_documents(kind,title,version,body,content_hash,status,required,effective_at) values('terms','Unit older terms','unit-old','Unit historical policy',repeat('b',64),'published',true,now()-interval '1 day') returning *");
  const current=await one("insert into legal_documents(kind,title,version,body,content_hash,status,required,effective_at) values('terms','Unit current terms','unit-current','Unit current policy',repeat('c',64),'published',true,now()) returning *");
  const future=await one("insert into legal_documents(kind,title,version,body,content_hash,status,required,effective_at) values('terms','Unit future terms','unit-future','Unit future policy',repeat('d',64),'published',true,now()+interval '1 day') returning *");
  await expect(assertExecutionAuthority(db,accountId,'project.create')).rejects.toThrow('required_legal_acceptance');
  expect((await request('/account/legal/accept',{document_id:current.id,content_hash:current.content_hash,accepted:true})).statusCode).toBe(200);
  await expect(assertExecutionAuthority(db,accountId,'project.create')).resolves.toBeUndefined();
  const response=await app.inject({method:'GET',url:'/api/account/legal',headers:{'x-unit-actor':user}});expect(response.statusCode).toBe(200);expect(response.json().documents.filter((d:any)=>d.kind==='terms').map((d:any)=>d.id)).toEqual([current.id]);
  expect((await one('select count(*)::int as count from legal_documents where id=any($1::uuid[])',[[old.id,current.id,future.id]])).count).toBe(3);
 });
});
