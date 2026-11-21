import { randomUUID,createHash } from 'node:crypto';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { AnalyzeSourceSchema,ResolveConflictSchema,STORY_UNDERSTANDING_CONTRACT_VERSION } from '@morpheus-wire/contracts';
import {registerBibleRoutes,bibleApprovalStatus} from './bible.js';
import {registerLocationRoutes} from './locations.js';
import { DomainError,assertExecutionAuthority,type ApiContext } from './core.js';
import {inspectKnowledgePlan,KNOWLEDGE_V3_RESUMABLE} from './knowledge-analysis-plan.js';
import { registerCanonReviewRoutes } from './canon-review.js';
import {registerReferenceRoutes} from './reference.js';
import {registerRepresentationRoutes} from './representations.js';
import {registerVideoPlanRoutes} from './video-plans.js';
import {registerRiggingRoutes} from './rigging.js';

export function registerKnowledgeRoutes(app:FastifyInstance,context:ApiContext){
 registerCanonReviewRoutes(app,context);
 registerReferenceRoutes(app,context);
 registerRepresentationRoutes(app,context);
 registerVideoPlanRoutes(app,context);
 registerRiggingRoutes(app,context);
 registerBibleRoutes(app,context);
 registerLocationRoutes(app,context);
 const {db,actor,account,mutate}=context;
 const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
 app.get('/projects/:id/bible',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  const [project]=await db`select id from projects where id=${id} and account_id=${a.id} and status in ('active','archived')`;
  if(!project)throw new DomainError(404,'project_not_found');
  const tables=['entities','events','event_participants','claims','relationships','conflicts','dialogues','knowledge_runs','knowledge_dialogue_coverage','bible_edit_proposals'] as const;
  const entries=await Promise.all(tables.map(async table=>{
   const rows=table==='events'?await db`select * from events where account_id=${a.id} and project_id=${id} order by sequence_index nulls last,id limit 1000`:table==='bible_edit_proposals'?await db`select * from bible_edit_proposals where account_id=${a.id} and project_id=${id} order by created_at desc limit 1000`:await db`select * from ${db(table)} where account_id=${a.id} and project_id=${id} order by id limit 1000`;
   const [total]=await db`select count(*)::int as total from ${db(table)} where account_id=${a.id} and project_id=${id}`;
   return {table,rows,count:total!.total as number};
  }));
  // Notebook: latest iteration of the most recent run that produced pages. Working knowledge, not canon.
  const [latestRun]=await db`select knowledge_run_id,max(iteration)::int as iteration from knowledge_notebook_pages where account_id=${a.id} and project_id=${id} group by knowledge_run_id order by max(created_at) desc limit 1`;
  const notebook=latestRun?await db`select page_key,kind,title,body,links,anchor_ids,iteration,knowledge_run_id,created_at from knowledge_notebook_pages where account_id=${a.id} and project_id=${id} and knowledge_run_id=${latestRun.knowledge_run_id} and iteration=${latestRun.iteration} order by kind,title`:[];
  const [style]=await db`select id,revision_id,intent,resolved_style_prefix,updated_at from project_intents where account_id=${a.id} and project_id=${id}`;
  return {...Object.fromEntries(entries.map(e=>[e.table,e.rows])),knowledge_notebook_pages:notebook,style:style??null,bible_approval:await bibleApprovalStatus(db,a.id,id),counts:Object.fromEntries(entries.map(e=>[e.table,e.count])),truncated_tables:entries.filter(e=>e.count>e.rows.length).map(e=>e.table),page_limit:1000};
 });
 app.get('/projects/:id/operations',async req=>{
  const a=await account(actor(req)),id=idOf(req.params);
  return {operations:await db`select id,operation_type,status,error_code,created_at,updated_at,result,input_snapshot->>'knowledge_contract_version' as knowledge_contract_version,
   (operation_type='knowledge.analyze' and input_snapshot->>'knowledge_contract_version' in ('3','4') and status='blocked' and error_code in ${db([...KNOWLEDGE_V3_RESUMABLE])} and not exists(select 1 from mw2_private.provider_calls c where c.operation_id=operations.id and (c.status in('dispatching','submission_unknown') or(c.status='completed' and c.estimated_cost_usd is null))) and exists(select 1 from mw2_private.provider_reservations r join mw2_private.jobs j on j.operation_id=r.operation_id where r.operation_id=operations.id and r.held_usd=0 and r.accounted_estimate_usd<(operations.input_snapshot->>'max_cost_usd')::numeric and j.cancelled_at is null and j.attempts<20)) as resume_eligible,
   (select sum(c.estimated_cost_usd)::text from mw2_private.provider_calls c where c.operation_id=operations.id) as estimated_cost_usd
   from operations where account_id=${a.id} and project_id=${id} order by created_at desc limit 50`};
 });
 app.post('/projects/:id/analysis-plan',async req=>{
  const a=await account(actor(req)),id=idOf(req.params),input=AnalyzeSourceSchema.parse(req.body);
  return (await inspectKnowledgePlan(db,a.id,id,input)).response;
 });
 app.get('/capabilities',async req=>{
  const a=await account(actor(req));
  const [budget]=await db`select authorized_usd,spent_usd,held_usd from mw2_private.provider_budgets where account_id=${a.id}`;
  const [worker]=await db`select max(seen_at)>now()-interval '45 seconds' as alive from mw2_private.worker_heartbeats`;
  return {knowledge:{configured:!!process.env.OPENAI_API_KEY,worker_online:worker?.alive===true,model:process.env.OPENAI_REASONING_MODEL??'gpt-5.4',budget:budget??null},billing:{mode:'sandbox_stub',payments_enabled:false},audio:{generation_enabled:false,source:'user_import'}};
 });
 app.post('/projects/:id/analyze',async req=>{
  const projectId=idOf(req.params),input=AnalyzeSourceSchema.parse(req.body);
  const key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  const userId=actor(req),fingerprint=createHash('sha256').update(JSON.stringify({projectId,...input})).digest('hex');
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');
  if(input.model!==(process.env.OPENAI_REASONING_MODEL??'gpt-5.4'))throw new DomainError(409,'model_profile_not_enabled');
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${userId} and status='active' for update`;
   if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'knowledge.analyze');
   const [prior]=await tx`select id,request_hash,status from operations where account_id=${a.id} and operation_type='knowledge.analyze' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==fingerprint)throw new DomainError(409,'idempotency_conflict');return {operation:prior};}
   const [project]=await tx`select id,revision_id from projects where id=${projectId} and account_id=${a.id} and status='active' and revision_id=${input.expected_project_revision_id} for update`;
   if(!project)throw new DomainError(409,'revision_conflict_or_unavailable');
   const plan=await inspectKnowledgePlan(tx,a.id,projectId,input),sources=plan.sources;
   if(!plan.response.eligibility.allowed)throw new DomainError(409,plan.response.eligibility.reason!);
   if(!input.expected_manifest_hash)throw new DomainError(409,'analysis_plan_required');
   if(input.expected_manifest_hash!==plan.response.manifest_hash)throw new DomainError(409,'analysis_plan_changed');
   if((input.retry_of_operation_id??null)!==plan.response.eligibility.retry_of_operation_id)throw new DomainError(409,'fresh_analysis_requires_stopped_attempt_review');
   if((input.reuse_notes_from_operation_id??null)!==(plan.response.reuse?.from_operation_id??null))throw new DomainError(409,'knowledge_notes_reuse_requires_explicit_confirmation');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;
   if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID(),runId=randomUUID();
   const snapshot={...input,knowledge_contract_version:STORY_UNDERSTANDING_CONTRACT_VERSION,mode:plan.response.mode,pipeline_manifest_hash:plan.response.manifest_hash,pipeline_plan:plan.response.plan,notes_reuse:plan.manifest.notes_reuse??null,source_coverage:plan.response.counts,project_id:projectId,source_refs:sources.map(s=>({id:s.id,revision_id:s.revision_id})),actor_user_id:userId,knowledge_run_id:runId};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${projectId},'knowledge.analyze',${key},${fingerprint},'queued',${req.id},${tx.json(snapshot as postgres.JSONValue)})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a.id},${input.max_cost_usd})`;
   await tx`insert into knowledge_runs(id,account_id,project_id,operation_id,source_refs,contract_version,mode,progress) values(${runId},${a.id},${projectId},${opId},${tx.json(snapshot.source_refs)},${STORY_UNDERSTANDING_CONTRACT_VERSION},${plan.response.mode},${tx.json({phase:'queued',mode:plan.response.mode,coverage:plan.response.counts})})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'knowledge.analyze')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${userId},${req.id},${opId},'knowledge.analyze',${runId})`;
   return {operation:{id:opId,status:'queued'},knowledge_run_id:runId};
  });
 });
 app.post('/projects/:id/operations/:operationId/resume',async req=>{
  const {id,operationId}=z.object({id:z.string().uuid(),operationId:z.string().uuid()}).parse(req.params);
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;
   if(!a)throw new DomainError(403,'account_unavailable');
   const [project]=await tx`select id,revision_id from projects where id=${id} and account_id=${a.id} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [op]=await tx`select * from operations where id=${operationId} and account_id=${a.id} and project_id=${id} for update`;
   if(!op)throw new DomainError(404,'operation_not_found');
   if(op.operation_type!=='knowledge.analyze')throw new DomainError(409,'knowledge_operation_required');
   await assertExecutionAuthority(tx,a.id,'knowledge.analyze');
   if(['queued','running'].includes(op.status))return {operation:{id:op.id,status:op.status}};
   if(['3','4'].includes(op.input_snapshot.knowledge_contract_version)){
    if(op.status!=='blocked'||!KNOWLEDGE_V3_RESUMABLE.includes(op.error_code as any))throw new DomainError(409,'operation_requires_manual_reconciliation');
    if(op.input_snapshot.expected_project_revision_id!==project.revision_id)throw new DomainError(409,'revision_conflict_or_unavailable');
    const resumePlan=await inspectKnowledgePlan(tx,a.id,id,AnalyzeSourceSchema.parse({source_ids:op.input_snapshot.source_refs.map((ref:{id:string})=>ref.id),expected_project_revision_id:op.input_snapshot.expected_project_revision_id,model:op.input_snapshot.model,max_cost_usd:op.input_snapshot.max_cost_usd,...(op.input_snapshot.reuse_notes_from_operation_id?{reuse_notes_from_operation_id:op.input_snapshot.reuse_notes_from_operation_id}:{})}));
    if(resumePlan.response.manifest_hash!==op.input_snapshot.pipeline_manifest_hash)throw new DomainError(409,'analysis_plan_changed');
    const [unknown]=await tx`select id from mw2_private.provider_calls where operation_id=${op.id} and (status in ('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null)) limit 1`;
    if(unknown)throw new DomainError(409,'cost_reconciliation_required');
    const [reservation]=await tx`select * from mw2_private.provider_reservations where operation_id=${op.id} for update`;
    if(!reservation||Number(reservation.held_usd)!==0)throw new DomainError(409,'cost_reconciliation_required');
    const remaining=Number(op.input_snapshot.max_cost_usd)-Number(reservation.accounted_estimate_usd);
    if(remaining<=0)throw new DomainError(409,'operation_budget_exhausted');
    const [job]=await tx`select id,attempts from mw2_private.jobs where operation_id=${op.id} and cancelled_at is null for update`;
    if(!job||job.attempts>=20)throw new DomainError(409,'operation_attempt_limit');
    const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${remaining},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${remaining} returning account_id`;
    if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
    await tx`update mw2_private.provider_reservations set held_usd=${remaining},updated_at=now() where operation_id=${op.id}`;
    await tx`update operations set status='queued',error_code=null,updated_at=now() where id=${op.id}`;
    await tx`update knowledge_runs set status='queued' where id=${op.input_snapshot.knowledge_run_id}`;
    await tx`update mw2_private.jobs set status='queued',available_at=now(),lease_until=null,lease_token=null,max_attempts=least(20,greatest(max_attempts,attempts+1)) where id=${job.id}`;
    await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${op.id},'knowledge.resume',${op.input_snapshot.knowledge_run_id})`;
    return {operation:{id:op.id,status:'queued'}};
   }
   if(op.input_snapshot.knowledge_contract_version!=='2')throw new DomainError(409,'knowledge_contract_upgrade_requires_review');
   const recoverable=['unresolved_location','unresolved_participant','unresolved_claim_subject','unresolved_relationship','unresolved_conflict_subject','duplicate_entity_key','duplicate_event_key','invalid_source_quote','knowledge_schema_invalid'];
   if(op.status!=='blocked'||!String(op.error_code).split(',').every(e=>recoverable.includes(e)))throw new DomainError(409,'operation_requires_manual_reconciliation');
   if(op.input_snapshot.expected_project_revision_id!==project.revision_id)throw new DomainError(409,'revision_conflict_or_unavailable');
   const [repair]=await tx`select id from mw2_private.provider_calls where operation_id=${op.id} and stage='emit_repair'`;
   if(repair)throw new DomainError(409,'bounded_repair_already_used');
   const [reservation]=await tx`select * from mw2_private.provider_reservations where operation_id=${op.id} for update`;
   if(!reservation||Number(reservation.held_usd)!==0)throw new DomainError(409,'cost_reconciliation_required');
   const remaining=Number(op.input_snapshot.max_cost_usd)-Number(reservation.accounted_estimate_usd);
   if(remaining<=0)throw new DomainError(409,'operation_budget_exhausted');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${remaining} where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${remaining} returning account_id`;
   if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   await tx`update mw2_private.provider_reservations set held_usd=${remaining},updated_at=now() where operation_id=${op.id}`;
   await tx`update operations set status='queued',error_code=null,updated_at=now() where id=${op.id}`;
   await tx`update mw2_private.jobs set status='queued',available_at=now(),lease_until=null,lease_token=null where operation_id=${op.id}`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${op.id},'knowledge.resume',${op.input_snapshot.knowledge_run_id})`;
   return {operation:{id:op.id,status:'queued'}};
  });
 });
 app.post('/projects/:id/conflicts/:conflictId/resolve',async req=>{
  const {id,conflictId}=z.object({id:z.string().uuid(),conflictId:z.string().uuid()}).parse(req.params);
  const input=ResolveConflictSchema.parse(req.body);
  return mutate(actor(req),req.id,'conflict.resolve',req.headers['idempotency-key'],{id,conflictId,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [prior]=await tx`select * from conflicts where id=${conflictId} and project_id=${id} and account_id=${a} and revision_id=${input.expected_revision_id} and status='unresolved' for update`;
   if(!prior)throw new DomainError(409,'revision_conflict_or_unavailable');
   if(prior.kind==='unreviewed')throw new DomainError(409,'finding_classification_required');
   await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${prior.revision_id},${a},${id},'Conflict',${prior.id},${tx.json(prior)}) on conflict(revision_id) do nothing`;
   const [conflict]=await tx`update conflicts set status='resolved',resolution=${input.resolution},resolved_by=${actor(req)},resolved_at=now(),revision_id=gen_random_uuid() where id=${conflictId} and project_id=${id} and account_id=${a} and revision_id=${input.expected_revision_id} and status='unresolved' returning *`;
   if(!conflict)throw new DomainError(409,'revision_conflict_or_unavailable');
   await tx`insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content) values(${conflict.revision_id},${a},${id},'Conflict',${conflict.id},${tx.json(conflict)})`;
   await tx`insert into canon_reviews(account_id,project_id,record_type,record_id,previous_revision_id,revision_id,actor_user_id,reason,changes) values(${a},${id},'Conflict',${conflict.id},${prior.revision_id},${conflict.revision_id},${actor(req)},${input.resolution},${tx.json({status:'resolved',resolution:input.resolution})})`;
   return {targetId:conflict.id,result:{conflict}};
  });
 });
}
