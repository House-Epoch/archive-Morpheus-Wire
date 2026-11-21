import {randomUUID,createHash} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {ModelPlanSchema,ApproveModelPlanSchema} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';
import {mediaStorage,downloadArtifactBytes,signedArtifactUrl} from './media-storage.js';
import {MESHY_PROFILE,meshyRequest} from './meshy-provider.js';
const idOf=(value:unknown)=>z.object({id:z.string().uuid()}).parse(value).id;
export function registerRepresentationRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/projects/:id/representations',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  const [project]=await db`select id from projects where id=${id} and account_id=${a.id} and status in ('active','archived')`;
  if(!project)throw new DomainError(404,'project_not_found');
  const [budget]=await db`select authorized_credits,spent_credits,held_credits from mw2_private.native_provider_budgets where account_id=${a.id} and provider='meshy'`;
  const rows=await db`select r.*,a.storage_path from representations r join media_artifacts a on a.id=r.artifact_id where r.account_id=${a.id} and r.project_id=${id} order by r.created_at desc limit 200`;
  return {representations:await Promise.all(rows.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:await signedArtifactUrl(storage_path).catch(()=>null)};})),
   plans:await db`select * from model_plans where account_id=${a.id} and project_id=${id} order by created_at desc limit 30`,
   operations:await db`select id,status,error_code,result,input_snapshot->>'model_plan_id' as plan_id from operations where account_id=${a.id} and project_id=${id} and operation_type='model.generate' order by created_at desc limit 30`,
   capability:{...MESHY_PROFILE,configured:!!process.env.MESHY_API_KEY,budget:budget??null,rigging:'requires_humanoid_compatibility_review',usd_cost:'conversion_not_established'}};
 });
 app.get('/projects/:id/representations/:representationId/glb',async(req,reply)=>{
  const {id,representationId}=z.object({id:z.string().uuid(),representationId:z.string().uuid()}).parse(req.params),a=await account(actor(req));
  const [artifact]=await db`select a.storage_path,a.content_hash from representations r join media_artifacts a on a.id=r.artifact_id where r.id=${representationId} and r.project_id=${id} and r.account_id=${a.id}`;
  if(!artifact)throw new DomainError(404,'representation_not_found');
  const bytes=await downloadArtifactBytes(artifact.storage_path);
  if(createHash('sha256').update(bytes).digest('hex')!==artifact.content_hash)throw new DomainError(503,'representation_integrity_failure');
  return reply.type('model/gltf-binary').send(bytes);
 });
 app.post('/projects/:id/models/plans',async req=>{
  const id=idOf(req.params),input=ModelPlanSchema.parse(req.body);
  return mutate(actor(req),req.id,'model.plan',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [reference]=await tx`select r.*,e.entity_kind from reference_images r join reference_selections s on s.reference_id=r.id join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id join project_intents i on i.project_id=r.project_id and i.revision_id=r.style_revision_id where r.id=${input.reference_id} and r.revision_id=${input.expected_reference_revision_id} and r.account_id=${a} and r.project_id=${id}`;
   if(!reference)throw new DomainError(409,'selected_current_reference_required');
   const frozen={...input,...MESHY_PROFILE,source_artifact_id:reference.artifact_id,entity_kind:reference.entity_kind,style_revision_id:reference.style_revision_id,reference_kind:reference.kind,reference_branch_label:reference.branch_label};
   const [plan]=await tx`insert into model_plans(account_id,project_id,entity_id,entity_revision_id,reference_id,reference_revision_id,input,actor_user_id) values(${a},${id},${reference.entity_id},${reference.entity_revision_id},${reference.id},${reference.revision_id},${tx.json(frozen)},${actor(req)}) returning *`;
   return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/projects/:id/models/plans/:planId/approve',async req=>{
  const {id,planId}=z.object({id:z.string().uuid(),planId:z.string().uuid()}).parse(req.params),input=ApproveModelPlanSchema.parse(req.body);
  if(!process.env.MESHY_API_KEY)throw new DomainError(409,'meshy_not_configured');mediaStorage();
  const balance=await meshyRequest('balance');
  if(!Number.isFinite(balance.balance))throw new DomainError(503,'meshy_balance_unavailable');
  return mutate(actor(req),req.id,'model.approve',req.headers['idempotency-key'],{id,planId,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;
   if(!project)throw new DomainError(404,'project_not_found');
   const [plan]=await tx`select * from model_plans where id=${planId} and revision_id=${input.expected_revision_id} and account_id=${a} and project_id=${id} for update`;
   if(!plan)throw new DomainError(409,'model_plan_changed');
   const [prior]=await tx`select id,status from operations where operation_type='model.generate' and account_id=${a} and input_snapshot->>'model_plan_id'=${plan.id}`;
   if(prior)return {targetId:plan.id,result:{operation:prior}};
   if(plan.status!=='proposed')throw new DomainError(409,'model_plan_not_available');
   const [reference]=await tx`select r.id from reference_images r join reference_selections s on s.reference_id=r.id join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id join project_intents i on i.project_id=r.project_id and i.revision_id=r.style_revision_id where r.id=${plan.reference_id} and r.revision_id=${plan.reference_revision_id} and r.account_id=${a} and r.project_id=${id}`;
   if(!reference)throw new DomainError(409,'model_inputs_changed');
   await tx`select pg_advisory_xact_lock(hashtext('mw2-meshy-provider-reservation'))`;
   const [holds]=await tx`select coalesce(sum(held_credits),0)::int as amount from mw2_private.native_provider_budgets where provider='meshy'`;
   const credits=MESHY_PROFILE.estimated_credits;
   if(balance.balance-Number(holds!.amount)<credits)throw new DomainError(409,'meshy_insufficient_provider_credits');
   const [budget]=await tx`update mw2_private.native_provider_budgets set held_credits=held_credits+${credits},updated_at=now() where account_id=${a} and provider='meshy' and authorized_credits-spent_credits-held_credits>=${credits} returning account_id`;
   if(!budget)throw new DomainError(409,'meshy_spend_authorization_required');
   const operationId=randomUUID();
   const snapshot={...plan.input,project_id:id,entity_id:plan.entity_id,entity_revision_id:plan.entity_revision_id,reference_id:plan.reference_id,reference_revision_id:plan.reference_revision_id,model_plan_id:plan.id,actor_user_id:actor(req),representation_id:randomUUID(),representation_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID(),original_artifact_id:randomUUID(),original_artifact_revision_id:randomUUID()};
   const hash=createHash('sha256').update(JSON.stringify(snapshot)).digest('hex');
   const [operation]=await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${id},'model.generate',${plan.id},${hash},'queued',${req.id},${tx.json(snapshot)}) returning id,status`;
   await tx`insert into mw2_private.native_provider_reservations(operation_id,account_id,provider,reserved_credits) values(${operationId},${a},'meshy',${credits})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'model.generate')`;
   await tx`update model_plans set status='approved',approved_at=now() where id=${plan.id}`;
   return {targetId:plan.id,result:{operation}};
  });
 });
}
