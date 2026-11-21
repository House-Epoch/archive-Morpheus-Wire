import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {SceneDraftSchema,LocationRecipeSchema,compileLocationRecipe,validateLocationRecipe,evaluateScene,disposeScene,deriveNavigationGraph,type LocationRecipe} from '@morpheus-wire/spatial';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ExecutionError,textCall,type ProviderContext} from './provider.js';
import {inspectStillImage,uploadArtifactBytes,ensureArtifactBucket,signedArtifactUrl,mediaStorage} from './media-storage.js';
import {imagePricing,referenceEstimate} from './reference-provider.js';
import {IMAGE_REFERENCE_PROFILE} from '@morpheus-wire/contracts';
import {inspectCapturePng} from './spatial.js';
import {behaviorV4,parseStoredDossier} from './story-understanding.js';
import {knowledgeHash} from './knowledge-v3-plan.js';

const json=(value:unknown)=>value as postgres.JSONValue;
const ids=(params:unknown)=>z.object({id:z.string().uuid(),entityId:z.string().uuid()}).parse(params);
export const SaveBlockoutSchema=z.object({expected_revision_id:z.string().uuid().nullable(),expected_entity_revision_id:z.string().uuid(),scene:SceneDraftSchema}).strict();
export const DraftBlockoutSchema=z.object({expected_entity_revision_id:z.string().uuid(),expected_blockout_revision_id:z.string().uuid().nullable(),guidance:z.string().trim().max(2000),max_cost_usd:z.number().positive().max(5)}).strict();
export const HeroCaptureSchema=z.object({expected_blockout_revision_id:z.string().uuid(),capture_png:z.string().max(7_000_000),description:z.string().trim().min(1).max(8000),quality:z.enum(['low','medium','high']),max_cost_usd:z.number().min(0.5).max(10)}).strict();
export const HERO_SIZE='1536x1024' as const;

async function locationEntity(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,entityId:string,write=false){
 const [project]=await sql`select id from projects where id=${projectId} and account_id=${accountId} and status in ${sql(write?['active']:['active','archived'])}`;
 if(!project)throw new DomainError(404,'project_not_found');
 const [entity]=await sql`select * from entities where id=${entityId} and account_id=${accountId} and project_id=${projectId}`;
 if(!entity)throw new DomainError(404,'entity_not_found');
 if(entity.entity_kind!=='location')throw new DomainError(409,'location_entity_required');
 return entity;
}
function assertBlockoutScene(scene:z.infer<typeof SceneDraftSchema>,entity:{id:string;revision_id:string}){
 for(const node of scene.nodes){
  if(node.geometry.kind==='model')throw new DomainError(422,'blockout_uses_primitives_only');
  if(node.entity_id&&(node.entity_id!==entity.id||node.entity_revision_id!==entity.revision_id))throw new DomainError(409,'blockout_entity_revision_mismatch');
 }
 const evaluated=evaluateScene(scene);disposeScene(evaluated.root);return evaluated.bounds;
}

export function registerLocationRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/projects/:id/locations/:entityId/stage',async req=>{
  const {id,entityId}=ids(req.params),a=await account(actor(req));const entity=await locationEntity(db,a.id,id,entityId);
  const [blockout]=await db`select * from location_blockouts where account_id=${a.id} and project_id=${id} and entity_id=${entityId}`;
  let storageConfigured=true;try{mediaStorage();}catch{storageConfigured=false;}
  const heroes=await db`select r.*,a.storage_path,a.content_hash,a.width,a.height,s.id is not null as selected from reference_images r join media_artifacts a on a.id=r.artifact_id left join reference_selections s on s.reference_id=r.id where r.account_id=${a.id} and r.project_id=${id} and r.entity_id=${entityId} and r.kind='hero' order by r.created_at desc limit 20`;
  const [approval]=await db`select id from bible_approvals where account_id=${a.id} and project_id=${id} and snapshot->'entities' @> ${db.json([{id:entity.id,revision_id:entity.revision_id}])} order by created_at desc limit 1`;
  const [style]=await db`select revision_id,resolved_style_prefix from project_intents where account_id=${a.id} and project_id=${id}`;
  return {entity:{id:entity.id,revision_id:entity.revision_id,display_name:entity.display_name},blockout:blockout??null,
   heroes:await Promise.all(heroes.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:storageConfigured?await signedArtifactUrl(storage_path).catch(()=>null):null};})),
   plans:await db`select * from reference_plans where account_id=${a.id} and project_id=${id} and entity_id=${entityId} order by created_at desc limit 20`,
   operations:await db`select id,operation_type,status,error_code,result,input_snapshot->>'reference_plan_id' as plan_id from operations where account_id=${a.id} and project_id=${id} and operation_type in ('reference.image','location.recipe') and (input_snapshot->>'entity_id')=${entityId} order by created_at desc limit 20`,
   readiness:{bible_approved_for_this_revision:!!approval,style_set:!!style,storage:storageConfigured,text_provider:!!process.env.OPENAI_API_KEY,hero_size:HERO_SIZE}};
 });
 app.put('/projects/:id/locations/:entityId/blockout',async req=>{
  const {id,entityId}=ids(req.params),input=SaveBlockoutSchema.parse(req.body);
  return mutate(actor(req),req.id,'location.blockout.save',req.headers['idempotency-key'],{id,entityId,...input},async(tx,a)=>{
   const entity=await locationEntity(tx,a,id,entityId,true);
   if(entity.revision_id!==input.expected_entity_revision_id)throw new DomainError(409,'entity_revision_changed');
   const bounds=assertBlockoutScene(input.scene,{id:entity.id,revision_id:entity.revision_id});
   const [prior]=await tx`select id,revision_id from location_blockouts where account_id=${a} and project_id=${id} and entity_id=${entityId} for update`;
   if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'blockout_revision_conflict');
   const revision=randomUUID();
   const [row]=prior?await tx`update location_blockouts set state=${tx.json(json(input.scene))},entity_revision_id=${entity.revision_id},revision_id=${revision},origin='authored',updated_at=now() where id=${prior.id} returning *`:await tx`insert into location_blockouts(account_id,project_id,entity_id,entity_revision_id,revision_id,state) values(${a},${id},${entityId},${entity.revision_id},${revision},${tx.json(json(input.scene))}) returning *`;
   await tx`insert into mw2_private.location_blockout_revisions(revision_id,account_id,project_id,blockout_id,entity_revision_id,content,origin) values(${revision},${a},${id},${row!.id},${entity.revision_id},${tx.json(json(input.scene))},'authored')`;
   const graph=deriveNavigationGraph(input.scene);
   await tx`insert into public.location_navigation_graphs(account_id,project_id,entity_id,entity_revision_id,graph) values(${a},${id},${entityId},${entity.revision_id},${tx.json(json(graph))}) on conflict(entity_id,entity_revision_id) do update set graph=excluded.graph`;
   return {targetId:row!.id,result:{blockout:row,bounds,navigation_graph:graph}};
  });
 });
 app.post('/projects/:id/locations/:entityId/blockout/draft',async req=>{
  const {id,entityId}=ids(req.params),input=DraftBlockoutSchema.parse(req.body),userId=actor(req);
  const key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');
  const model=process.env.OPENAI_REASONING_MODEL??'gpt-5.4';
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${userId} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'location.recipe');
   const fingerprint=knowledgeHash({id,entityId,...input});
   const [prior]=await tx`select id,request_hash,status from operations where account_id=${a.id} and operation_type='location.recipe' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==fingerprint)throw new DomainError(409,'idempotency_conflict');return {operation:prior};}
   const entity=await locationEntity(tx,a.id,id,entityId,true);
   if(entity.revision_id!==input.expected_entity_revision_id)throw new DomainError(409,'entity_revision_changed');
   const [blockout]=await tx`select revision_id from location_blockouts where account_id=${a.id} and project_id=${id} and entity_id=${entityId}`;
   if((blockout?.revision_id??null)!==input.expected_blockout_revision_id)throw new DomainError(409,'blockout_revision_conflict');
   const [active]=await tx`select id from operations where account_id=${a.id} and project_id=${id} and operation_type='location.recipe' and (input_snapshot->>'entity_id')=${entityId} and status in ('queued','running','recovering') limit 1`;if(active)throw new DomainError(409,'draft_already_running');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID();
   const snapshot={project_id:id,entity_id:entityId,entity_revision_id:entity.revision_id,expected_blockout_revision_id:input.expected_blockout_revision_id,guidance:input.guidance,model,max_cost_usd:input.max_cost_usd,actor_user_id:userId};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${id},'location.recipe',${key},${fingerprint},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a.id},${input.max_cost_usd})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'location.recipe')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${userId},${req.id},${opId},'location.recipe',${entityId})`;
   return {operation:{id:opId,status:'queued'}};
  });
 });
 app.post('/projects/:id/locations/:entityId/hero',async req=>{
  const {id,entityId}=ids(req.params),input=HeroCaptureSchema.parse(req.body),capture=inspectCapturePng(input.capture_png);
  await inspectStillImage(capture.bytes);
  const [width,height]=HERO_SIZE.split('x').map(Number);
  if(Math.abs(capture.width/capture.height-width!/height!)>0.02)throw new DomainError(422,'hero_capture_aspect_mismatch');
  mediaStorage();
  const {capture_png,...plan}=input;
  return mutate(actor(req),req.id,'location.hero.plan',req.headers['idempotency-key'],{id,entityId,...plan,capture_hash:capture.content_hash},async(tx,a)=>{
   const entity=await locationEntity(tx,a,id,entityId,true);
   if(entity.identity_status!=='established')throw new DomainError(409,'entity_identity_review_required');
   const [blockout]=await tx`select * from location_blockouts where account_id=${a} and project_id=${id} and entity_id=${entityId}`;
   if(!blockout||blockout.revision_id!==input.expected_blockout_revision_id)throw new DomainError(409,'blockout_revision_conflict');
   if(blockout.entity_revision_id!==entity.revision_id)throw new DomainError(409,'blockout_entity_revision_stale');
   const [approval]=await tx`select id from bible_approvals where account_id=${a} and project_id=${id} and snapshot->'entities' @> ${tx.json([{id:entity.id,revision_id:entity.revision_id}])} order by created_at desc limit 1`;
   if(!approval)throw new DomainError(409,'bible_approval_required');
   const [style]=await tx`select revision_id,resolved_style_prefix from project_intents where account_id=${a} and project_id=${id}`;if(!style)throw new DomainError(409,'project_style_required');
   await ensureArtifactBucket();
   const artifactId=randomUUID(),artifactRevision=randomUUID();
   const stored=await uploadArtifactBytes(a,artifactId,artifactRevision,'hero_capture',capture.bytes,'image/png','png');
   await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values(${artifactId},${artifactRevision},${a},${id},'image','image/png',${stored.storage_path},${stored.content_hash},${stored.byte_length},${capture.width},${capture.height},${tx.json({role:'hero_capture',blockout_revision_id:blockout.revision_id,camera:blockout.state.camera})},${tx.json({origin:'captured_blockout',entity_revision_id:entity.revision_id,blockout_revision_id:blockout.revision_id})})`;
   const dossier=parseStoredDossier(entity.dossier,'location');
   // Massing shapes stand in for things; the finished image must render the thing, never the shape.
   const recipe=blockout.recipe as null|{rooms?:{label:string;openings?:{label:string;kind:string;wall:string}[]}[];landmarks?:{label:string;shape:string;role:string}[]};
   const legend=recipe?[...(recipe.rooms??[]).map(r=>`the walls, floor and openings are the ${r.label}${r.openings?.length?` (${r.openings.map(o=>`${o.kind} on the ${o.wall} wall: ${o.label}`).join('; ')})`:''}`),...(recipe.landmarks??[]).map(l=>`the plain ${l.shape} stands in for ${l.label}${l.role==='prop_placeholder'?' (a separate object)':''} — paint the real thing at that position and size, not a ${l.shape}`)]:[];
   const prompt=[style.resolved_style_prefix,
    'Location hero image. The attached image is a clean blockout render of this exact camera view: keep its framing, horizon, spatial layout, room proportions, openings and the positions and sizes of the placeholder shapes exactly; replace every plain blockout surface and placeholder shape with the finished location. No people, creatures, lettering, captions or watermarks.',
    legend.length?`What the blockout shapes mean: ${legend.join('; ')}.`:'',
    `Location: ${entity.display_name}. ${entity.summary}`,
    dossier.kind==='location'?[dossier.identity.setting,dossier.appearance.description,dossier.appearance.lighting&&`Lighting: ${dossier.appearance.lighting}`,dossier.appearance.atmosphere&&`Atmosphere: ${dossier.appearance.atmosphere}`,dossier.appearance.materials.length&&`Materials: ${dossier.appearance.materials.join(', ')}`].filter(Boolean).join(' '):'',
    `Approved creative brief (hero): ${input.description}`].filter(Boolean).join('\n\n');
   if(prompt.length>30000)throw new DomainError(422,'reference_prompt_too_long');
   const estimate=referenceEstimate(prompt,input.quality,true,HERO_SIZE);
   if(estimate.reserve_recommended_usd>input.max_cost_usd)throw new DomainError(422,'reference_budget_below_estimate');
   const frozen={entity_id:entityId,expected_entity_revision_id:entity.revision_id,kind:'hero',branch_label:'hero',parent_reference_id:null,parent_revision_id:null,parent_artifact_id:artifactId,root_reference_id:null,description:input.description,presentation:'object',quality:input.quality,max_cost_usd:input.max_cost_usd,blockout_revision_id:blockout.revision_id,hero_camera:blockout.state.camera,...IMAGE_REFERENCE_PROFILE,size:HERO_SIZE};
   const [row]=await tx`insert into reference_plans(account_id,project_id,entity_id,entity_revision_id,style_revision_id,input,prompt,request_hash,pricing_evidence,actor_user_id) values(${a},${id},${entity.id},${entity.revision_id},${style.revision_id},${tx.json(json(frozen))},${prompt},${createHash('sha256').update(JSON.stringify({input:frozen,prompt,entity_revision_id:entity.revision_id,style_revision_id:style.revision_id})).digest('hex')},${tx.json({...imagePricing,...estimate})},${actor(req)}) returning *`;
   return {targetId:row!.id,result:{plan:row,capture_artifact_id:artifactId}};
  });
 });
}

/** Astra drafts a location blockout recipe from the dossier's spatial structure; the runtime compiles and saves it as an editable blockout revision. */
export class LocationRecipeRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void,private fail:(job:{id:string;account_id:string;operation_id:string;lease_token:string;kind:string},code:string)=>Promise<void>){}
 async run(job:{id:string;account_id:string;operation_id:string;lease_token:string;kind:string}){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  try{
   const [op]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new ExecutionError('operation_missing');
   const s=op.input_snapshot as {project_id:string;entity_id:string;entity_revision_id:string;expected_blockout_revision_id:string|null;guidance:string;model:string;max_cost_usd:number;actor_user_id:string};
   const fence=async(tx:postgres.TransactionSql)=>{
    const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;if(!account)throw new ExecutionError('account_unavailable');
    await assertExecutionAuthority(tx,job.account_id,'location.recipe');
    const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.status in ('queued','running','recovering') for update of j,o`;if(!lease)throw new ExecutionError('lease_or_intent_lost');
    const [entity]=await tx`select id from entities where id=${s.entity_id} and account_id=${job.account_id} and revision_id=${s.entity_revision_id}`;if(!entity)throw new ExecutionError('entity_revision_changed');
   };
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   const ctx:ProviderContext={db:this.db,accountId:job.account_id,operationId:job.operation_id,model:s.model,maxCost:Number(s.max_cost_usd),fence};
   const [entity]=await this.db`select * from entities where id=${s.entity_id} and account_id=${job.account_id}`;
   const events=await this.db`select e.title,e.description,e.time_description from events e where e.account_id=${job.account_id} and e.project_id=${s.project_id} and e.location_entity_id=${s.entity_id} order by e.sequence_index nulls last limit 60`;
   const claims=await this.db`select predicate,value from claims where account_id=${job.account_id} and entity_id=${s.entity_id} order by id limit 100`;
   const [current]=await this.db`select state,recipe from location_blockouts where account_id=${job.account_id} and project_id=${s.project_id} and entity_id=${s.entity_id}`;
   const dossier=parseStoredDossier(entity!.dossier,entity!.entity_kind);
   const instructions=behaviorV4+' Location blockout recipe: turn this location\'s committed dossier into a simple, film-usable stage in meters (+Y up, world origin near the main action). Use rooms (true voids with walls, floor, optional ceiling and openings placed on north/south/east/west walls) for interiors, and landmarks (box, cylinder, sphere massing) for large features, furniture, trees, vehicles or prop placeholders; mark placeholders for things that are separate Bible props. Give every area in the dossier a room or landmark with matching label. Keep proportions plausible for people about 1.7 m tall; doorways about 0.9×2.1 m; do not invent architecture the source contradicts, and list what you had to assume in open_questions. Choose a hero camera that shows the place as a whole at roughly eye height or a gentle high angle, looking at the main action area, 35–60° field of view. Colors are muted blockout greys and earth tones. Every distance is in meters and every key is a stable snake_case string.';
   const input={location:{display_name:entity!.display_name,summary:entity!.summary,aliases:entity!.aliases,appearance:entity!.appearance,dossier},events_here:events,claims,user_guidance:s.guidance,current_recipe:current?.recipe??null,current_blockout_summary:current?{nodes:(current.state as any).nodes?.length??0}:null};
   const check=(text:string)=>{const recipe=LocationRecipeSchema.parse(JSON.parse(text));const errors=validateLocationRecipe(recipe);if(errors.length)throw new ExecutionError(`location_recipe_invalid:${errors.join(',')}`);return recipe;};
   let recipe:LocationRecipe;const raw=await textCall(ctx,'location_recipe',instructions,JSON.stringify(input),9000,LocationRecipeSchema);
   try{recipe=check(raw);}catch(error){
    const message=error instanceof Error?error.message:'schema_invalid';
    recipe=check(await textCall(ctx,'location_recipe_repair',instructions+' This is the only bounded repair: correct the listed validation failures, keeping all other decisions.',JSON.stringify({...input,invalid_output:raw,validation_errors:message}),9000,LocationRecipeSchema));
   }
   const scene=compileLocationRecipe(recipe,{id:entity!.id,revision_id:entity!.revision_id},job.operation_id);
   await this.db.begin(async tx=>{
    await fence(tx);
    const [prior]=await tx`select id,revision_id from location_blockouts where account_id=${job.account_id} and project_id=${s.project_id} and entity_id=${s.entity_id} for update`;
    if((prior?.revision_id??null)!==s.expected_blockout_revision_id)throw new ExecutionError('blockout_revision_conflict');
    const revision=randomUUID();
    const [row]=prior?await tx`update location_blockouts set state=${tx.json(json(scene))},recipe=${tx.json(json(recipe))},entity_revision_id=${entity!.revision_id},revision_id=${revision},origin='astra_recipe',operation_id=${job.operation_id},updated_at=now() where id=${prior.id} returning id`:await tx`insert into location_blockouts(account_id,project_id,entity_id,entity_revision_id,revision_id,state,recipe,origin,operation_id) values(${job.account_id},${s.project_id},${s.entity_id},${entity!.revision_id},${revision},${tx.json(json(scene))},${tx.json(json(recipe))},'astra_recipe',${job.operation_id}) returning id`;
    await tx`insert into mw2_private.location_blockout_revisions(revision_id,account_id,project_id,blockout_id,entity_revision_id,content,recipe,origin) values(${revision},${job.account_id},${s.project_id},${row!.id},${entity!.revision_id},${tx.json(json(scene))},${tx.json(json(recipe))},'astra_recipe')`;
    const result={blockout_id:row!.id,blockout_revision_id:revision,rooms:recipe.rooms.length,landmarks:recipe.landmarks.length,open_questions:recipe.open_questions,summary:recipe.summary};
    await tx`update operations set status='succeeded',result=${tx.json(json(result))},error_code=null,updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
    await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
    await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${s.actor_user_id},${op.request_id},${job.operation_id},'location.blockout.draft',${row!.id})`;
   });
   this.log({event:'job_completed',operation_id:job.operation_id,job_id:job.id,kind:job.kind});
  }catch(error){
   const code=error instanceof ExecutionError||error instanceof DomainError?error.code:'worker_execution_failed';
   await this.fail(job,code);this.log({event:'job_stopped',operation_id:job.operation_id,job_id:job.id,error_code:code,detail:code==='worker_execution_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}
