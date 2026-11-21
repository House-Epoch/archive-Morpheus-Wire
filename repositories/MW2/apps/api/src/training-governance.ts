import { createHash } from 'node:crypto';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { DatasetCreateSchema,LegalDraftSchema,PublishLegalSchema,TrainingContributionSchema,TrainingPreviewSchema,TrainingRunRequestSchema,UpdateDraftSchema,assignTrainingSplits,containsCredentialMaterial,hasPlatformPermission,type PlatformRole } from '@morpheus-wire/contracts';
import { DomainError,assertExecutionAuthority,type ApiContext } from './core.js';
const canonical=(value:unknown):unknown=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.fromEntries(Object.entries(value).sort(([a],[b])=>a.localeCompare(b)).map(([key,entry])=>[key,canonical(entry)])):value;
const hash=(value:unknown)=>createHash('sha256').update(typeof value==='string'?value:JSON.stringify(canonical(value))).digest('hex');
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;

export function registerTrainingGovernanceRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext) {
 async function admin(userId:string,superOnly=false) {
  const a=await account(userId),roles=await db`select role from public.account_roles where account_id=${a.id}`;
  if(superOnly?!roles.some(r=>r.role==='super_admin'):!hasPlatformPermission(roles.map(r=>r.role as PlatformRole),'admin'))throw new DomainError(403,superOnly?'super_admin_permission_required':'admin_permission_required');
  return a;
 }
 async function preview(sql:postgres.Sql|postgres.TransactionSql,accountId:string,input:z.infer<typeof TrainingPreviewSchema>) {
  const [consent]=await sql`select c.id,c.decision,c.document_id from public.consent_events c where c.account_id=${accountId} and c.purpose='training' order by c.created_at desc,c.id desc limit 1`;
  if(!consent||consent.decision!=='granted')throw new DomainError(403,'current_training_consent_required');
  const [operation]=await sql`select o.id,o.project_id,o.input_snapshot from public.operations o join public.projects p on p.id=o.project_id and p.account_id=o.account_id where o.id=${input.operation_id} and o.account_id=${accountId} and o.operation_type='knowledge.analyze' and o.status='succeeded' and p.status in('active','archived')`;
  if(!operation)throw new DomainError(409,'completed_source_interpretation_required');
  const refs=z.array(z.object({id:z.string().uuid(),revision_id:z.string().uuid()})).min(1).parse(operation.input_snapshot.source_refs);
  const sources=await sql`select id,revision_id,title,authored_text,content_hash from public.sources where account_id=${accountId} and project_id=${operation.project_id} and id=any(${refs.map(r=>r.id)}::uuid[]) order by id`;
  if(sources.length!==refs.length||sources.some(s=>!refs.some(r=>r.id===s.id&&r.revision_id===s.revision_id)))throw new DomainError(409,'source_snapshot_unavailable');
  const outputs:Record<string,unknown>={};
  for(const table of ['entities','events','dialogues'] as const){
   const records=await sql`select * from ${sql(table)} where account_id=${accountId} and project_id=${operation.project_id} and knowledge_run_id=${operation.input_snapshot.knowledge_run_id} order by id`;
   outputs[table]=records.map(record=>{const {account_id,project_id,knowledge_run_id,created_at,...content}=record;return content;});
  }
  let snapshot:unknown={task_type:'source_interpretation',sources:sources.map(s=>({id:s.id,revision_id:s.revision_id,title:s.title,text:s.authored_text})),outputs,validation:{basis:'persisted_canon_and_revision_contracts',visual_quality_evaluated:false},consent_event_id:consent.id};
  const redactions:{term_hash:string;occurrences:number}[]=[];
  for(const term of [...new Set(input.redact_terms)]){
   let occurrences=0;const redact=(value:unknown):unknown=>{if(typeof value==='string'){occurrences+=value.split(term).length-1;return value.replaceAll(term,'[redacted]');}if(Array.isArray(value))return value.map(redact);if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([key,entry])=>[key,redact(entry)]));return value;};
   snapshot=redact(snapshot);if(!occurrences)throw new DomainError(400,'redaction_term_not_present');redactions.push({term_hash:hash(term),occurrences});
  }
  if(containsCredentialMaterial(JSON.stringify(snapshot)))throw new DomainError(409,'credential_redaction_required');
  return {project_id:operation.project_id,consent_event_id:consent.id,snapshot:snapshot as postgres.JSONValue,snapshot_hash:hash(snapshot),source_hashes:sources.map(s=>s.content_hash),redaction_manifest:{method:'explicit_literal_redaction_v1',redactions,review_note:input.redaction_note}};
 }
 app.get('/account/training',async req=>{
  const a=await account(actor(req));
  const examples=await db`select id,revision_id,project_id,operation_id,task_type,snapshot_hash,rights_note,redaction_note,eligibility_status,created_at,mw2_private.training_example_eligible(id) as currently_eligible from public.training_examples where account_id=${a.id} order by created_at desc limit 100`;
  const impacts=await db`select * from public.training_withdrawal_impacts where account_id=${a.id} order by created_at desc limit 100`;
  const eligible_operations=await db`select o.id,o.project_id,o.created_at,p.name as project_name from public.operations o join public.projects p on p.id=o.project_id and p.account_id=o.account_id where o.account_id=${a.id} and o.operation_type='knowledge.analyze' and o.status='succeeded' and p.status in('active','archived') order by o.created_at desc limit 100`;
  return {examples,impacts,eligible_operations,collection:'explicit_contribution_only',provider_execution:'unavailable',withdrawal_effect:'Stops future eligibility and records affected datasets, runs and candidates. It does not claim to remove influence from an already trained model.'};
 });
 app.post('/account/training/preview',async req=>{const a=await account(actor(req)),input=TrainingPreviewSchema.parse(req.body);return preview(db,a.id,input);});
 app.post('/account/training/examples',async req=>{
  const input=TrainingContributionSchema.parse(req.body);
  const safeInput={...input,redact_terms:input.redact_terms.map(term=>({term_hash:hash(term)}))};
  return mutate(actor(req),req.id,'training.example.contribute',req.headers['idempotency-key'],safeInput,async(tx,a)=>{
   const prepared=await preview(tx,a,input);if(prepared.snapshot_hash!==input.reviewed_snapshot_hash)throw new DomainError(409,'training_preview_changed');
   const [example]=await tx`insert into public.training_examples(account_id,project_id,operation_id,consent_event_id,task_type,snapshot,snapshot_hash,source_hashes,rights_note,redaction_note,redaction_manifest)
    values(${a},${prepared.project_id},${input.operation_id},${prepared.consent_event_id},'source_interpretation',${tx.json(prepared.snapshot)},${prepared.snapshot_hash},${prepared.source_hashes},${input.rights_note},${input.redaction_note},${tx.json(prepared.redaction_manifest)}) returning id,revision_id,project_id,snapshot_hash,eligibility_status,created_at`;
   return {targetId:example!.id,result:{example}};
  });
 });
 app.post('/account/training/examples/:id/withdraw',async req=>{
  const id=idOf(req.params);
  return mutate(actor(req),req.id,'consent.training_example.withdraw',req.headers['idempotency-key'],{example_id:id},async(tx,a)=>{
   const [example]=await tx`select id,project_id from public.training_examples where id=${id} and account_id=${a}`;if(!example)throw new DomainError(404,'training_example_not_found');
   // Project-scoped withdrawal is explicit, avoiding partially retained duplicate contributions.
   await tx`select mw2_private.invalidate_training_examples(${a},${example.project_id},'contribution_withdrawn')`;
   return {targetId:id,result:{withdrawn:true,scope:'project_contributions',project_id:example.project_id}};
  });
 });
 app.get('/admin/governance',async req=>{
  await admin(actor(req));
  const documents=await db`select id,revision_id,kind,title,version,body,content_hash,required,status,effective_at,created_at from public.legal_documents order by created_at desc limit 100`;
  const updates=await db`select * from public.product_updates order by created_at desc limit 100`;
  const examples=await db`select id,revision_id,project_id,task_type,snapshot_hash,eligibility_status,created_at,mw2_private.training_example_eligible(id) as currently_eligible from public.training_examples order by created_at desc limit 200`;
  const datasets=await db`select * from mw2_private.training_datasets order by created_at desc limit 100`;
  const evaluations=await db`select * from mw2_private.training_evaluations order by created_at desc limit 100`;
  const runs=await db`select * from mw2_private.training_runs order by created_at desc limit 100`;
  const candidates=await db`select id,training_run_id,provider_model_id,status,created_at from mw2_private.model_candidates order by created_at desc limit 100`;
  return {documents,updates,examples,datasets,evaluations,runs,candidates,training_provider_status:'unavailable',model_deployment_status:'unavailable',beta_enrollment_status:'awaiting_approved_program_and_legal_policy'};
 });
 app.post('/admin/legal',async req=>{
  const input=LegalDraftSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.legal.create',req.headers['idempotency-key'],input,async(tx,a)=>{
   const [document]=await tx`insert into public.legal_documents(kind,title,version,body,content_hash,required,effective_at) values(${input.kind},${input.title},${input.version},${input.body},${hash(input.body)},${input.required},${input.effective_at}) returning *`;
   return {targetId:document!.id,result:{document}};
  });
 });
 app.post('/admin/legal/:id/publish',async req=>{
  const id=idOf(req.params),input=PublishLegalSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.legal.publish',req.headers['idempotency-key'],{document_id:id,...input},async(tx,a)=>{
   const [document]=await tx`update public.legal_documents set status='published' where id=${id} and revision_id=${input.expected_revision_id} and status='draft' returning *`;
   if(!document)throw new DomainError(409,'legal_draft_changed_or_published');
   await tx`insert into mw2_private.governance_publication_evidence(document_id,actor_user_id,review_basis,request_id) values(${id},${actor(req)},${input.review_basis},${req.id})`;
   return {targetId:id,result:{document}};
  });
 });
 app.post('/admin/updates',async req=>{
  const input=UpdateDraftSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.update.create',req.headers['idempotency-key'],input,async(tx,a)=>{const [update]=await tx`insert into public.product_updates(title,body,audience,scheduled_at) values(${input.title},${input.body},${input.audience},${input.scheduled_at??null}) returning *`;return {targetId:update!.id,result:{update}};});
 });
 app.post('/admin/updates/:id/publish',async req=>{
  const id=idOf(req.params),input=z.object({review_basis:z.string().min(1).max(4000),confirmation:z.literal('PUBLISH')}).strict().parse(req.body);
  return mutate(actor(req),req.id,'admin.update.publish',req.headers['idempotency-key'],{update_id:id,...input},async(tx,a)=>{
   const [update]=await tx`update public.product_updates set status='published',published_at=now() where id=${id} and status='draft' returning *`;if(!update)throw new DomainError(409,'update_not_draft');
   await tx`insert into mw2_private.governance_publication_evidence(update_id,actor_user_id,review_basis,request_id) values(${id},${actor(req)},${input.review_basis},${req.id})`;return {targetId:id,result:{update}};
  });
 });
 app.post('/admin/training/datasets',async req=>{
  const input=DatasetCreateSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.training.dataset.materialize',req.headers['idempotency-key'],input,async(tx,a)=>{
   // Consent changes acquire the contributor account lock before invalidating lineage.
   await tx`select id from public.accounts where id in(select account_id from public.training_examples where id=any(${input.example_ids}::uuid[])) order by id for share`;
   const examples=await tx`select * from public.training_examples where id=any(${input.example_ids}::uuid[]) for share`;
   if(examples.length!==new Set(input.example_ids).size)throw new DomainError(404,'training_example_not_found');
   const checks=await tx`select id from public.training_examples where id=any(${input.example_ids}::uuid[]) and not mw2_private.training_example_eligible(id)`;if(checks.length)throw new DomainError(409,'training_consent_or_rights_changed');
   let splits:Record<string,'train'|'evaluation'>;try{splits=assignTrainingSplits(examples.map(e=>({id:e.id,project_id:e.project_id,source_hashes:e.source_hashes,source_texts:(e.snapshot.sources??[]).map((s:{text:string})=>s.text)})),input.evaluation_percent);}catch{throw new DomainError(409,'independent_training_and_evaluation_lineages_required');}
   const manifest={schema_version:'1',evaluation_percent:input.evaluation_percent,split_policy:'complete_project_shared_source_and_lexical_near_duplicate_v1',near_duplicate_rule:{metric:'word_trigram_jaccard',minimum_similarity:.8,max_words_per_source:2000},semantic_duplicate_review:'required_before_provider_training',examples:examples.map(e=>({id:e.id,revision_id:e.revision_id,snapshot_hash:e.snapshot_hash,consent_event_id:e.consent_event_id,split:splits[e.id]})).sort((a,b)=>a.id.localeCompare(b.id))};
   const [dataset]=await tx`insert into mw2_private.training_datasets(name,manifest,checksum,created_by) values(${input.name},${tx.json(manifest)},${hash(manifest)},${actor(req)}) returning *`;
   for(const e of examples)await tx`insert into mw2_private.training_dataset_items(dataset_id,example_id,example_revision_id,split) values(${dataset!.id},${e.id},${e.revision_id},${splits[e.id]!})`;
   return {targetId:dataset!.id,result:{dataset}};
  });
 });
 app.post('/admin/training/datasets/:id/evaluate',async req=>{
  const id=idOf(req.params);
  return mutate(actor(req),req.id,'admin.training.dataset.evaluate',req.headers['idempotency-key'],{dataset_id:id},async(tx,a)=>{
   await tx`select id from public.accounts where id in(select e.account_id from public.training_examples e join mw2_private.training_dataset_items i on i.example_id=e.id where i.dataset_id=${id}) order by id for share`;
   const [dataset]=await tx`select * from mw2_private.training_datasets where id=${id}`;if(!dataset)throw new DomainError(404,'dataset_not_found');
   const items=await tx`select e.*,i.split,mw2_private.training_example_eligible(e.id) as current_eligibility from mw2_private.training_dataset_items i join public.training_examples e on e.id=i.example_id and e.revision_id=i.example_revision_id where i.dataset_id=${id}`;
   let splitsMatch=false;try{const expected=assignTrainingSplits(items.map(e=>({id:e.id,project_id:e.project_id,source_hashes:e.source_hashes,source_texts:(e.snapshot.sources??[]).map((s:{text:string})=>s.text)})),dataset.manifest.evaluation_percent);splitsMatch=items.every(i=>expected[i.id]===i.split);}catch{/* No independent lineage is a failed evidence check. */}
   const recordedItems=items.map(i=>({id:i.id,revision_id:i.revision_id,snapshot_hash:i.snapshot_hash,consent_event_id:i.consent_event_id,split:i.split})).sort((a,b)=>a.id.localeCompare(b.id));
   const assertions={all_examples_currently_eligible:items.length>0&&items.every(i=>i.current_eligibility),both_splits_present:items.some(i=>i.split==='train')&&items.some(i=>i.split==='evaluation'),dataset_manifest_checksum:hash(dataset.manifest)===dataset.checksum,dataset_items_match_manifest:hash(recordedItems)===hash(dataset.manifest.examples),lineage_and_lexical_split_checks:splitsMatch,no_credential_markers:items.every(i=>!containsCredentialMaterial(JSON.stringify(i.snapshot))),snapshots_match_checksums:items.every(i=>hash(i.snapshot)===i.snapshot_hash)};
   const status=Object.values(assertions).every(Boolean)?'passed':'failed';
   const [evaluation]=await tx`insert into mw2_private.training_evaluations(dataset_id,suite,status,report,created_by) values(${id},'dataset-governance-v1',${status},${tx.json({assertions,scope:'Dataset eligibility and stored evidence only; no model quality, visual quality, training or provider compatibility evaluation.',near_duplicate_review:{lexical_rule:dataset.manifest.near_duplicate_rule,semantic_review:'required_before_provider_training'}})},${actor(req)}) returning *`;
   return {targetId:evaluation!.id,result:{evaluation}};
  });
 });
 app.post('/admin/training/runs',async req=>{
  const input=TrainingRunRequestSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.training.run.request',req.headers['idempotency-key'],input,async(tx,a)=>{
   const [dataset]=await tx`select id from mw2_private.training_datasets where id=${input.dataset_id} and status='materialized' for share`;if(!dataset)throw new DomainError(409,'dataset_not_materialized');
   const ineligible=await tx`select i.example_id from mw2_private.training_dataset_items i where i.dataset_id=${dataset.id} and not mw2_private.training_example_eligible(i.example_id)`;if(ineligible.length)throw new DomainError(409,'training_consent_or_rights_changed');
   const [run]=await tx`insert into mw2_private.training_runs(dataset_id,provider,base_model,max_cost_usd,status,error_code,created_by) values(${dataset.id},${input.provider},${input.base_model},${input.max_cost_usd},'blocked','training_provider_adapter_unavailable',${actor(req)}) returning *`;
   return {targetId:run!.id,result:{run,provider_dispatched:false,budget_reserved:false}};
  });
 });
 app.post('/admin/training/candidates/:id/publish',async req=>{
  await admin(actor(req),true);await assertExecutionAuthority(db,(await account(actor(req))).id,'admin.model.publish');
  const id=idOf(req.params),[candidate]=await db`select id,status from mw2_private.model_candidates where id=${id}`;
  if(!candidate)throw new DomainError(404,'model_candidate_not_found');
  if(candidate.status!=='passed')throw new DomainError(409,'model_evaluation_required');
  throw new DomainError(409,'model_deployment_adapter_unavailable');
 });
}
