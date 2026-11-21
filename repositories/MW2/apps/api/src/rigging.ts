import {randomUUID,createHash} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {RiggingPlanSchema,RigReviewSchema,RigProfileSchema,ApproveModelPlanSchema} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';
import {MESHY_RIG_PROFILE,meshyRequest} from './meshy-provider.js';
import {signedArtifactUrl} from './media-storage.js';
const json=(v:unknown)=>v as postgres.JSONValue;
const projectId=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
export function registerRiggingRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function project(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string){const [p]=await sql`select id from projects where id=${id} and account_id=${a} and status='active' for update`;if(!p)throw new DomainError(404,'project_not_found');}
 app.get('/projects/:id/rigs',async req=>{
  const id=projectId(req.params),a=await account(actor(req));const [p]=await db`select id from projects where id=${id} and account_id=${a.id} and status in('active','archived')`;if(!p)throw new DomainError(404,'project_not_found');
  const rows=await db`select r.*,a.storage_path from rig_assets r join media_artifacts a on a.id=r.artifact_id where r.account_id=${a.id} and r.project_id=${id} order by r.created_at desc limit 100`;
  return {rigs:await Promise.all(rows.map(async row=>{const {storage_path,...safe}=row;return {...safe,url:await signedArtifactUrl(storage_path).catch(()=>null)};})),profiles:await db`select * from rig_profiles where account_id=${a.id} and project_id=${id} order by created_at desc`,plans:await db`select * from rigging_plans where account_id=${a.id} and project_id=${id} order by created_at desc limit 30`,operations:await db`select id,status,error_code,input_snapshot->>'rigging_plan_id' as plan_id from operations where account_id=${a.id} and project_id=${id} and operation_type='model.rig' order by created_at desc limit 30`,capability:{...MESHY_RIG_PROFILE,configured:!!process.env.MESHY_API_KEY}};
 });
 app.post('/projects/:id/rigging-plans',async req=>{
  const id=projectId(req.params),input=RiggingPlanSchema.parse(req.body);
  return mutate(actor(req),req.id,'rigging.plan',req.headers['idempotency-key'],{project_id:id,...input},async(tx,a)=>{
   await project(tx,id,a);
   const [source]=await tx`select r.*,e.entity_kind,refs.style_revision_id,reference_plan.input->>'presentation' as presentation from representations r join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id join reference_images refs on refs.id=r.reference_id join reference_selections selected on selected.reference_id=refs.id join reference_plans reference_plan on reference_plan.id=refs.plan_id join project_intents style on style.project_id=r.project_id and style.revision_id=refs.style_revision_id where r.id=${input.representation_id} and r.revision_id=${input.expected_representation_revision_id} and r.account_id=${a} and r.project_id=${id}`;
   if(!source)throw new DomainError(409,'current_selected_representation_required');
   if(source.entity_kind!=='cast'||source.presentation!=='human'||source.provider_model!=='meshy-7'||source.readiness.texture_complete!==true||source.validation.triangles>300000)throw new DomainError(409,'standard_textured_humanoid_required');
   if(source.readiness.skeleton_valid===true)throw new DomainError(409,'representation_already_rigged');
   const frozen={...input,...MESHY_RIG_PROFILE,source_provider_task_id:source.provider_task_id,source_artifact_id:source.artifact_id,entity_id:source.entity_id,entity_revision_id:source.entity_revision_id,reference_id:source.reference_id,reference_revision_id:source.reference_revision_id,style_revision_id:source.style_revision_id,height_meters:source.bounds.max[1]-source.bounds.min[1]};
   const [plan]=await tx`insert into rigging_plans(account_id,project_id,representation_id,representation_revision_id,input,actor_user_id) values(${a},${id},${source.id},${source.revision_id},${tx.json(json(frozen))},${actor(req)}) returning *`;return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/projects/:id/rigging-plans/:planId/approve',async req=>{
  const {id,planId}=z.object({id:z.string().uuid(),planId:z.string().uuid()}).parse(req.params),input=ApproveModelPlanSchema.parse(req.body);
  const balance=await meshyRequest('balance');if(!Number.isFinite(balance.balance))throw new DomainError(503,'meshy_balance_unavailable');
  return mutate(actor(req),req.id,'rigging.approve',req.headers['idempotency-key'],{project_id:id,planId,...input},async(tx,a)=>{
   await project(tx,id,a);const [plan]=await tx`select * from rigging_plans where id=${planId} and revision_id=${input.expected_revision_id} and account_id=${a} and project_id=${id} for update`;if(!plan)throw new DomainError(409,'rigging_plan_changed');
   const [prior]=await tx`select id,status from operations where account_id=${a} and operation_type='model.rig' and input_snapshot->>'rigging_plan_id'=${planId}`;if(prior)return {targetId:plan.id,result:{operation:prior}};if(plan.status!=='proposed')throw new DomainError(409,'rigging_plan_unavailable');
   const [current]=await tx`select r.id from representations r join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id join reference_selections selected on selected.reference_id=r.reference_id join project_intents style on style.project_id=r.project_id and style.revision_id=${plan.input.style_revision_id} where r.id=${plan.representation_id} and r.revision_id=${plan.representation_revision_id} and r.account_id=${a}`;if(!current)throw new DomainError(409,'rigging_inputs_changed');
   await tx`select pg_advisory_xact_lock(hashtext('mw2-meshy-provider-reservation'))`;const [holds]=await tx`select coalesce(sum(held_credits),0)::int as amount from mw2_private.native_provider_budgets where provider='meshy'`;if(balance.balance-Number(holds!.amount)<5)throw new DomainError(409,'meshy_insufficient_provider_credits');
   const [budget]=await tx`update mw2_private.native_provider_budgets set held_credits=held_credits+5,updated_at=now() where account_id=${a} and provider='meshy' and authorized_credits-spent_credits-held_credits>=5 returning account_id`;if(!budget)throw new DomainError(409,'meshy_spend_authorization_required');
   const operationId=randomUUID(),snapshot={...plan.input,project_id:id,model:'meshy-7',entity_kind:'cast',model_plan_id:planId,rigging_plan_id:planId,source_representation_id:plan.representation_id,source_representation_revision_id:plan.representation_revision_id,actor_user_id:actor(req),representation_id:randomUUID(),representation_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID(),original_artifact_id:randomUUID(),original_artifact_revision_id:randomUUID(),rig_asset_id:randomUUID(),rig_asset_revision_id:randomUUID()};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${id},'model.rig',${planId},${createHash('sha256').update(JSON.stringify(snapshot)).digest('hex')},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.native_provider_reservations(operation_id,account_id,provider,reserved_credits) values(${operationId},${a},'meshy',5)`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'model.rig')`;await tx`update rigging_plans set status='approved' where id=${planId}`;return {targetId:plan.id,result:{operation:{id:operationId,status:'queued'}}};
  });
 });
 app.post('/projects/:id/rigs/:rigId/review',async req=>{
  const {id,rigId}=z.object({id:z.string().uuid(),rigId:z.string().uuid()}).parse(req.params),input=RigReviewSchema.parse(req.body);
  return mutate(actor(req),req.id,'rigging.review',req.headers['idempotency-key'],{project_id:id,rigId,...input},async(tx,a)=>{
   await project(tx,id,a);const [rig]=await tx`select * from rig_assets where id=${rigId} and revision_id=${input.expected_rig_revision_id} and account_id=${a} and project_id=${id}`;if(!rig)throw new DomainError(409,'rig_revision_changed');
   const names=new Set(rig.skeleton.bones.map((bone:{name:string})=>bone.name));if(Object.values(input.semantic_map).some(name=>!names.has(name))||Object.keys(input.joint_limits).some(name=>!names.has(name)))throw new DomainError(422,'rig_mapping_bone_not_found');
   const profile=RigProfileSchema.parse({coordinate_space:'joint_local_rest_delta',bones:rig.skeleton.bones,semantic_map:input.semantic_map,joint_limits:input.joint_limits,mapping_status:'reviewed'});
   const [row]=await tx`insert into rig_profiles(account_id,project_id,rig_asset_id,rig_asset_revision_id,representation_id,representation_revision_id,artifact_id,artifact_revision_id,profile,review,actor_user_id) values(${a},${id},${rig.id},${rig.revision_id},${rig.representation_id},${rig.representation_revision_id},${rig.artifact_id},${rig.artifact_revision_id},${tx.json(profile)},${tx.json(input)},${actor(req)}) returning *`;return {targetId:row!.id,result:{profile:row,static_pose_ready:true,motion_ready:false}};
  });
 });
}
