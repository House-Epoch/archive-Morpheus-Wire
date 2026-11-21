import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {ReferencePlanSchema,ApproveReferencePlanSchema,SelectReferenceSchema,IMAGE_REFERENCE_PROFILE,validateReferenceLineage} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';
import {ensureArtifactBucket,inspectStillImage,mediaStorage,signedArtifactUrl,uploadArtifactBytes} from './media-storage.js';
import {imagePricing,referenceEstimate} from './reference-provider.js';
import {parseStoredDossier} from './story-understanding.js';
const projectId=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
const nestedId=(params:unknown)=>z.object({id:z.string().uuid(),referenceId:z.string().uuid()}).parse(params);
const digest=(value:unknown)=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
/**
 * Typed prompt slots. A root plate depicts core identity only; an age plate adds its life stage; a state plate adds
 * exactly one appearance state. Other states are named so they are not mixed in, never cross-contaminated.
 */
export function referenceSlots(entity:{entity_kind:string;summary:string;appearance:string;dossier:unknown},kind:'root'|'age'|'state'|'hero',branchLabel:string):{identity:string;age:string;state:string;excluded:string}{
 const dossier=parseStoredDossier(entity.dossier,entity.entity_kind);
 const matches=(item:{key:string;label:string})=>item.label.toLowerCase()===branchLabel.toLowerCase()||item.key.toLowerCase()===branchLabel.toLowerCase();
 if(dossier.kind==='cast'){
  const core=dossier.core_identity,identity=[core.species,core.race_ethnicity,core.gender,core.physical_baseline].filter(Boolean).join('; ')||entity.appearance||entity.summary;
  const branch=kind==='age'?dossier.age_branches.find(matches):kind==='state'?dossier.age_branches.find(b=>b.key===dossier.appearance_states.find(matches)?.age_branch_key):undefined;
  const state=kind==='state'?dossier.appearance_states.find(matches):undefined;
  const excluded=dossier.appearance_states.filter(s=>s!==state).map(s=>s.label).join(', ');
  return {identity,age:branch?[branch.label,branch.life_stage!=='unknown'?branch.life_stage.replaceAll('_',' '):'',branch.approximate_age,branch.appearance].filter(Boolean).join('; '):'',state:state?`${state.label}: ${state.description}`:'',excluded:kind==='root'&&excluded?`${excluded} (temporary states; this plate is the neutral identity)`:''};
 }
 if(dossier.kind==='prop'||dossier.kind==='other'){
  const identity=[dossier.identity.category,dossier.physical.description,dossier.physical.size,'materials'in dossier.physical?dossier.physical.materials.join(', '):'',dossier.physical.distinguishing_marks].filter(Boolean).join('; ')||entity.appearance||entity.summary;
  const state=kind==='state'?dossier.states.find(matches):undefined;
  return {identity,age:'',state:state?`${state.label}: ${state.description}`:'',excluded:''};
 }
 return {identity:entity.appearance||entity.summary,age:'',state:'',excluded:''};
}
export function registerReferenceRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/projects/:id/references',async req=>{
  const id=projectId(req.params),a=await account(actor(req));
  const [project]=await db`select id from projects where id=${id} and account_id=${a.id} and status in ('active','archived')`;
  if(!project)throw new DomainError(404,'project_not_found');
  let storageConfigured=true;try{mediaStorage();}catch{storageConfigured=false;}
  const rows=await db`select r.*,e.display_name,a.storage_path,a.content_hash,a.width,a.height,s.id is not null as selected from reference_images r join entities e on e.id=r.entity_id join media_artifacts a on a.id=r.artifact_id left join reference_selections s on s.reference_id=r.id where r.account_id=${a.id} and r.project_id=${id} order by r.created_at desc limit 200`;
  const references=await Promise.all(rows.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:storageConfigured?await signedArtifactUrl(storage_path).catch(()=>null):null};}));
  return {references,plans:await db`select * from reference_plans where account_id=${a.id} and project_id=${id} order by created_at desc limit 30`,
   operations:await db`select id,status,error_code,result,input_snapshot->>'reference_plan_id' as plan_id from operations where account_id=${a.id} and project_id=${id} and operation_type='reference.image' order by created_at desc limit 30`,
   capability:{configured:!!process.env.OPENAI_API_KEY&&storageConfigured,...IMAGE_REFERENCE_PROFILE,provider_evidence:'adapter_implemented_live_probe_required'}};
 });
 /**
  * A member supplies the base reference for an identity at any time. The upload enters the same lineage
  * (root, or age/state derived from a selected parent), needs the same selection, and is pinned to the same
  * entity and style revisions, so downstream models and plates treat it exactly like a generated plate.
  */
 app.post('/projects/:id/references/upload',{bodyLimit:20_000_000},async req=>{
  const id=projectId(req.params);
  const bytes=req.body;if(!Buffer.isBuffer(bytes)||bytes.length===0)throw new DomainError(400,'reference_bytes_required');
  const headers=z.object({'x-media-type':z.enum(['image/png','image/jpeg','image/webp']),'x-entity-id':z.string().uuid(),'x-entity-revision-id':z.string().uuid(),'x-kind':z.enum(['root','age','state']),'x-branch-label':z.string().min(1).max(300),'x-parent-reference-id':z.string().uuid().optional()}).parse(req.headers);
  let branchLabel:string;try{branchLabel=z.string().trim().min(1).max(100).parse(decodeURIComponent(headers['x-branch-label']));}catch{throw new DomainError(400,'reference_branch_label_invalid');}
  const info=await inspectStillImage(bytes);if(info.media_type!==headers['x-media-type'])throw new DomainError(422,'reference_mime_mismatch');
  if(info.width<512||info.height<512)throw new DomainError(422,'reference_too_small');
  const kind=headers['x-kind'],parentId=headers['x-parent-reference-id']??null,userId=actor(req);
  return mutate(userId,req.id,'reference.upload',req.headers['idempotency-key'],{id,entity_id:headers['x-entity-id'],kind,branch_label:branchLabel,parent_reference_id:parentId,content_hash:info.content_hash},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const [entity]=await tx`select * from entities where id=${headers['x-entity-id']} and account_id=${a} and project_id=${id} and revision_id=${headers['x-entity-revision-id']}`;if(!entity)throw new DomainError(409,'entity_revision_changed');
   if(!['cast','prop','vehicle','animal'].includes(entity.entity_kind))throw new DomainError(409,'location_requires_spatial_hero_capture');
   if(entity.identity_status!=='established')throw new DomainError(409,'entity_identity_review_required');
   if(kind==='age'&&entity.entity_kind!=='cast')throw new DomainError(422,'age_branch_requires_cast');
   const [style]=await tx`select revision_id from project_intents where account_id=${a} and project_id=${id}`;if(!style)throw new DomainError(409,'project_style_required');
   const [parent]=parentId?await tx`select r.*,s.id as selection_id from reference_images r left join reference_selections s on s.reference_id=r.id where r.id=${parentId} and r.entity_id=${entity.id} and r.account_id=${a} and r.project_id=${id}`:[];
   const lineageError=validateReferenceLineage(kind,parent?{kind:parent.kind,id:parent.id,root_reference_id:parent.root_reference_id}:null);if(lineageError)throw new DomainError(422,lineageError);
   if(parent&&!parent.selection_id)throw new DomainError(409,'reference_input_must_be_selected');
   const [duplicate]=await tx`select r.id from reference_images r join media_artifacts m on m.id=r.artifact_id where r.account_id=${a} and r.project_id=${id} and r.entity_id=${entity.id} and m.content_hash=${info.content_hash} limit 1`;
   if(duplicate)return {targetId:duplicate.id,result:{reference_id:duplicate.id,duplicate:true}};
   const artifactId=randomUUID(),artifactRevision=randomUUID(),referenceId=randomUUID(),referenceRevision=randomUUID(),operationId=randomUUID(),planId=randomUUID();
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(a,artifactId,artifactRevision,'reference',bytes,info.media_type,info.extension);
   const frozen={source:'user_upload',kind,branch_label:branchLabel,parent_reference_id:parentId,entity_id:entity.id,expected_entity_revision_id:entity.revision_id,media_type:info.media_type,width:info.width,height:info.height};
   const requestHash=digest({...frozen,content_hash:info.content_hash});
   // The upload is its own recorded operation so the reference row carries the same provenance shape as a generated plate.
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot,result) values(${operationId},${a},${id},'reference.upload.publish',${`upload:${entity.id}:${info.content_hash}`},${requestHash},'succeeded',${req.id},${tx.json(frozen)},${tx.json({reference_id:referenceId,artifact_id:artifactId})})`;
   await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${artifactId},${artifactRevision},${a},${id},'image',${info.media_type},${stored.storage_path},${info.content_hash},${bytes.length},${info.width},${info.height},${tx.json({role:'reference',validation:{decoded:true,source:'user_upload',clean_reference_semantics:'requires_reference_review'}})},${tx.json({origin:'user_upload',actor_user_id:userId,entity_revision_id:entity.revision_id,style_revision_id:style.revision_id,parent_reference_id:parentId})},${operationId})`;
   await tx`insert into reference_plans(id,account_id,project_id,entity_id,entity_revision_id,style_revision_id,input,prompt,request_hash,pricing_evidence,status,actor_user_id) values(${planId},${a},${id},${entity.id},${entity.revision_id},${style.revision_id},${tx.json(frozen)},'User-supplied reference image; no generation prompt.',${requestHash},${tx.json({source:'user_upload',cost_usd:0})},'uploaded',${userId})`;
   await tx`insert into reference_images(id,revision_id,account_id,project_id,entity_id,entity_revision_id,style_revision_id,kind,branch_label,artifact_id,root_reference_id,parent_reference_id,operation_id,plan_id,validation,origin) values(${referenceId},${referenceRevision},${a},${id},${entity.id},${entity.revision_id},${style.revision_id},${kind},${branchLabel},${artifactId},${parent?.root_reference_id??referenceId},${parentId},${operationId},${planId},${tx.json({decoded:true,source:'user_upload',width:info.width,height:info.height,clean_reference_semantics:'requires_reference_review'})},'uploaded')`;
   return {targetId:referenceId,result:{reference_id:referenceId,reference_revision_id:referenceRevision,artifact_id:artifactId,selection_required:true}};
  });
 });
 app.post('/projects/:id/references/plans',async req=>{
  const id=projectId(req.params),input=ReferencePlanSchema.parse(req.body);
  return mutate(actor(req),req.id,'reference.plan',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [entity]=await tx`select * from entities where id=${input.entity_id} and account_id=${a} and project_id=${id} and revision_id=${input.expected_entity_revision_id}`;
   if(!entity)throw new DomainError(409,'entity_revision_changed');
   if(!['cast','prop','vehicle','animal'].includes(entity.entity_kind))throw new DomainError(409,'location_requires_spatial_hero_capture');
   if(entity.identity_status!=='established')throw new DomainError(409,'entity_identity_review_required');
   // Gate G1: reference generation follows an explicit Bible approval that pins this exact identity revision.
   const [approval]=await tx`select id from bible_approvals where account_id=${a} and project_id=${id} and snapshot->'entities' @> ${tx.json([{id:entity.id,revision_id:entity.revision_id}])} order by created_at desc limit 1`;
   if(!approval)throw new DomainError(409,'bible_approval_required');
   if(input.kind==='age'&&entity.entity_kind!=='cast')throw new DomainError(422,'age_branch_requires_cast');
   if(input.presentation==='human'&&entity.entity_kind!=='cast')throw new DomainError(422,'human_presentation_requires_cast');
   const [style]=await tx`select revision_id,resolved_style_prefix from project_intents where account_id=${a} and project_id=${id}`;
   if(!style)throw new DomainError(409,'project_style_required');
   const [parent]=input.parent_reference_id?await tx`select r.*,s.id as selection_id from reference_images r left join reference_selections s on s.reference_id=r.id where r.id=${input.parent_reference_id} and r.entity_id=${entity.id} and r.account_id=${a} and r.project_id=${id}`:[];
   const lineageError=validateReferenceLineage(input.kind,parent?{kind:parent.kind,id:parent.id,root_reference_id:parent.root_reference_id}:null);
   if(lineageError)throw new DomainError(422,lineageError);
   if(parent&&!parent.selection_id)throw new DomainError(409,'reference_input_must_be_selected');
   if(parent&&(parent.entity_revision_id!==entity.revision_id||parent.style_revision_id!==style.revision_id))throw new DomainError(409,'reference_input_is_stale');
   const slots=referenceSlots({entity_kind:String(entity.entity_kind),summary:String(entity.summary??''),appearance:String(entity.appearance??''),dossier:entity.dossier},input.kind,input.branch_label);
   const prompt=[style.resolved_style_prefix,
    `Create one clean, full-subject, front-facing reference image of this ${entity.entity_kind}. One subject only; no grids, multiple views, lettering, captions, labels, watermarks or identity tags. Keep the entire subject visible on a simple neutral backdrop.`,
   `Subject: ${entity.display_name}.${slots.identity?` Identity: ${slots.identity}`:''}${slots.age?` Life stage: ${slots.age}`:''}${slots.state?` State for this plate: ${slots.state}`:''}${slots.excluded?` Do not depict: ${slots.excluded}`:''}`,
    input.presentation==='human'?'Human identity plate: full-body neutral presentation, ordinary age-appropriate coverage, opaque white short-sleeve top and shorts. Keep head, hands and feet entirely in frame; vertical 9:16 composition.':input.presentation==='nonhuman'?'Nonhuman identity plate: show the full natural body with no invented human clothing, vertical 9:16 composition.':'Object reference: preserve its useful shape and materials without humanoid anatomy or clothing.',
    input.kind==='age'?'The only image input is the selected root identity reference. Preserve identity and all unaffected features; derive the requested age directly from this root.':input.kind==='state'?'The only image input is the selected identity or age reference. Preserve the identity and age; change only the described state.':'Establish the identity appearance described below.',
    `Approved creative brief (${input.branch_label}): ${input.description}`].join('\n\n');
   if(prompt.length>30000)throw new DomainError(422,'reference_prompt_too_long');
   const size=input.presentation==='object'?'1024x1024':'1152x2048';
   const estimate=referenceEstimate(prompt,input.quality,!!parent,size);
   if(estimate.reserve_recommended_usd>input.max_cost_usd)throw new DomainError(422,'reference_budget_below_estimate');
   const frozen={...input,parent_revision_id:parent?.revision_id??null,parent_artifact_id:parent?.artifact_id??null,root_reference_id:parent?.root_reference_id??null,...IMAGE_REFERENCE_PROFILE,size};
   const [plan]=await tx`insert into reference_plans(account_id,project_id,entity_id,entity_revision_id,style_revision_id,input,prompt,request_hash,pricing_evidence,actor_user_id)
    values(${a},${id},${entity.id},${entity.revision_id},${style.revision_id},${tx.json(frozen)},${prompt},${digest({input:frozen,prompt,entity_revision_id:entity.revision_id,style_revision_id:style.revision_id})},${tx.json({...imagePricing,...estimate})},${actor(req)}) returning *`;
   return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/projects/:id/references/plans/:referenceId/approve',async req=>{
  const {id,referenceId}=nestedId(req.params),input=ApproveReferencePlanSchema.parse(req.body);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');mediaStorage();
  return mutate(actor(req),req.id,'reference.approve',req.headers['idempotency-key'],{id,referenceId,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [plan]=await tx`select * from reference_plans where id=${referenceId} and account_id=${a} and project_id=${id} and revision_id=${input.expected_revision_id} for update`;
   if(!plan)throw new DomainError(409,'reference_plan_changed');
   const [prior]=await tx`select id,status from operations where account_id=${a} and project_id=${id} and operation_type='reference.image' and input_snapshot->>'reference_plan_id'=${plan.id}`;
   if(prior)return {targetId:plan.id,result:{operation:prior}};
   if(plan.status!=='proposed')throw new DomainError(409,'reference_plan_not_available');
   const [entity]=await tx`select id from entities where id=${plan.entity_id} and account_id=${a} and revision_id=${plan.entity_revision_id} and identity_status='established'`;
   const [style]=await tx`select id from project_intents where account_id=${a} and project_id=${id} and revision_id=${plan.style_revision_id}`;
   if(!entity||!style)throw new DomainError(409,'reference_inputs_changed');
   const max=Number(plan.input.max_cost_usd);
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${max},updated_at=now() where account_id=${a} and authorized_usd-spent_usd-held_usd>=${max} returning account_id`;
   if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const operationId=randomUUID(),artifactId=randomUUID(),revisionId=randomUUID(),referenceImageId=randomUUID();
   const snapshot={reference_plan_id:plan.id,plan_revision_id:plan.revision_id,project_id:id,entity_id:plan.entity_id,entity_revision_id:plan.entity_revision_id,style_revision_id:plan.style_revision_id,actor_user_id:actor(req),prompt:plan.prompt,request_hash:plan.request_hash,artifact_id:artifactId,artifact_revision_id:revisionId,reference_image_id:referenceImageId,...plan.input};
   const [operation]=await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot)
    values(${operationId},${a},${id},'reference.image',${plan.id},${plan.request_hash},'queued',${req.id},${tx.json(snapshot)}) returning id,status`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${operationId},${a},${max})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'reference.image')`;
   await tx`update reference_plans set status='approved',approved_at=now() where id=${plan.id}`;
   return {targetId:plan.id,result:{operation}};
  });
 });
 app.post('/projects/:id/references/:referenceId/select',async req=>{
  const {id,referenceId}=nestedId(req.params),input=SelectReferenceSchema.parse(req.body);
  return mutate(actor(req),req.id,'reference.select',req.headers['idempotency-key'],{id,referenceId,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [reference]=await tx`select r.* from reference_images r join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id join project_intents s on s.project_id=r.project_id and s.revision_id=r.style_revision_id where r.id=${referenceId} and r.revision_id=${input.expected_revision_id} and r.account_id=${a} and r.project_id=${id}`;
   if(!reference)throw new DomainError(409,'reference_revision_changed_or_stale');
   const [existing]=await tx`select reference_id from reference_selections where entity_id=${reference.entity_id} and kind=${reference.kind} and (kind='root' or branch_label=${reference.branch_label})`;
   if(existing&&existing.reference_id!==reference.id)throw new DomainError(409,'reference_replacement_impact_proposal_required');
   if(!existing)await tx`insert into reference_selections(account_id,project_id,entity_id,kind,branch_label,reference_id,actor_user_id) values(${a},${id},${reference.entity_id},${reference.kind},${reference.branch_label},${reference.id},${actor(req)})`;
   return {targetId:reference.id,result:{reference_id:reference.id,selected:true}};
  });
 });
}
