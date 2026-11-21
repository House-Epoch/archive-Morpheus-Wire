import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {VideoPlanSchema,VideoPreviewPlanSchema,ApproveVideoPreviewSchema,VideoSegmentDispatchSchema,VIDEO_CAPABILITY_EVIDENCE,SEEDANCE_MODEL,segmentIntervals,segmentCoverage,videoRoute,sequentialReadiness,seedanceInputMapping,seedanceEstimateUsd,seedanceUsdPerSecond,flattenVideoPrompt,type VideoPromptComponents} from '@morpheus-wire/contracts';
import {reserveProviderSpend} from './spend.js';
import {StoryboardSchema,resolveStoryboard,SceneDraftSchema} from '@morpheus-wire/spatial';
import {DomainError,type ApiContext} from './core.js';
import {signedArtifactUrl,mediaStorage} from './media-storage.js';
const json=(v:unknown)=>v as postgres.JSONValue;
const routeId=(v:unknown)=>z.object({id:z.string().uuid()}).parse(v).id;
export function registerVideoPlanRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function production(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string,write=false){
  const [row]=await sql`select p.* from productions p join projects s on s.id=p.project_id and s.account_id=p.account_id where p.id=${id} and p.account_id=${a} and s.status in ${sql(write?['active']:['active','archived'])}`;
  if(!row)throw new DomainError(404,'production_not_found');if(row.output_mode!=='video')throw new DomainError(409,'video_production_required');return row;
 }
 app.get('/productions/:id/video-plans',async req=>{
  const id=routeId(req.params),a=await account(actor(req)),p=await production(db,id,a.id);
  const [storyboard]=await db`select revision_id,state from storyboards where production_id=${id} and account_id=${a.id}`;
  const plans=await db`select p.*,o.status,o.error_code from video_plans p join operations o on o.id=p.operation_id where p.production_id=${id} and p.account_id=${a.id} order by p.created_at desc limit 20`;
  const segments=await db`select s.*,a.storage_path from video_segments s join media_artifacts a on a.id=s.artifact_id where s.production_id=${id} and s.account_id=${a.id} order by s.created_at desc,s.segment_index limit 200`;
  const masters=await db`select id,revision_id,metadata,provenance,storage_path from media_artifacts where account_id=${a.id} and production_id=${id} and media_kind='animatic' order by created_at desc limit 15`;
  const outputs=await db`select v.*,a.storage_path,a.provenance,a.metadata,a.content_hash,a.byte_length,(select to_jsonb(r) from (select decision,checks,note,created_at from video_output_reviews r where r.output_id=v.id order by r.created_at desc limit 1) r) as review from video_outputs v join media_artifacts a on a.id=v.artifact_id where v.account_id=${a.id} and v.production_id=${id} order by v.created_at desc limit 30`;
  const withUrls=async(rows:postgres.Row[])=>Promise.all(rows.map(async row=>{const {storage_path,...safe}=row;return {...safe,url:await signedArtifactUrl(storage_path).catch(()=>null)};}));
  const [budget]=await db`select authorized_usd,spent_usd,held_usd from mw2_private.provider_budgets where account_id=${a.id}`;
  return {project_id:p.project_id,storyboard:storyboard??null,plans,segments:await withUrls(segments),masters:await withUrls(masters),outputs:await withUrls(outputs),preview_plans:await db`select * from video_preview_plans where account_id=${a.id} and production_id=${id} order by created_at desc limit 30`,
   operations:await db`select o.id,o.status,o.error_code,o.result,o.operation_type,o.created_at,o.input_snapshot->>'segment_id' as segment_id,(o.input_snapshot->>'max_cost_usd')::float8 as max_cost_usd,(select jsonb_agg(jsonb_build_object('stage',c.stage,'status',c.status,'provider_response_id',c.provider_response_id,'estimated_cost_usd',c.estimated_cost_usd,'actual_cost_usd',c.actual_cost_usd,'pricing_evidence',c.pricing_evidence,'rejection',c.response->'rejection','prediction',c.response->'prediction')) from mw2_private.provider_calls c where c.operation_id=o.id) as provider_calls from operations o where o.account_id=${a.id} and o.input_snapshot->>'production_id'=${id} and o.operation_type in('video.segment.prepare','video.reference_preview','video.generate_segment') order by o.created_at desc limit 30`,
   capabilities:{...VIDEO_CAPABILITY_EVIDENCE,model:SEEDANCE_MODEL,xai_configured:!!process.env.XAI_API_KEY,replicate_configured:!!process.env.REPLICATE_API_TOKEN,budget:budget??null}};
 });
 app.post('/productions/:id/video-plans',async req=>{
  const id=routeId(req.params),input=VideoPlanSchema.parse(req.body);
  return mutate(actor(req),req.id,'video.plan',req.headers['idempotency-key'],{production_id:id,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true);
   const [master]=await tx`select * from media_artifacts where id=${input.master_artifact_id} and revision_id=${input.master_artifact_revision_id} and account_id=${a} and production_id=${id} and media_kind='animatic' and media_type='video/mp4'`;
   if(!master)throw new DomainError(409,'validated_full_animatic_required');
   const [board]=await tx`select state,revision_id from storyboards where account_id=${a} and production_id=${id} and revision_id=${input.expected_storyboard_revision_id}`;
   if(!board||master.provenance.storyboard_revision_id!==board.revision_id)throw new DomainError(409,'animatic_storyboard_revision_mismatch');
   const [style]=await tx`select * from project_intents where account_id=${a} and project_id=${p.project_id}`;if(!style)throw new DomainError(409,'project_style_required');
   const timeline=resolveStoryboard(StoryboardSchema.parse(board.state));if(timeline.conflicts.length)throw new DomainError(409,'dialogue_timing_conflicts');
   if(timeline.duration_ticks!==master.metadata.duration_ticks)throw new DomainError(409,'animatic_duration_mismatch');
   if(input.coverage.some(row=>row.end_tick>timeline.duration_ticks))throw new DomainError(422,'coverage_outside_master');
   const entities=await tx`select * from entities where account_id=${a} and project_id=${p.project_id}`;
   const references=await tx`select r.* from reference_images r join reference_selections s on s.reference_id=r.id where r.account_id=${a} and r.project_id=${p.project_id}`;
   for(const coverage of input.coverage){
    const entity=entities.find(entity=>entity.id===coverage.entity_id&&entity.revision_id===coverage.entity_revision_id);if(!entity)throw new DomainError(409,'coverage_entity_revision_changed');
    if(coverage.reference_id&&!references.some(reference=>reference.id===coverage.reference_id&&reference.revision_id===coverage.reference_revision_id&&reference.entity_id===coverage.entity_id&&reference.entity_revision_id===coverage.entity_revision_id&&reference.style_revision_id===style.revision_id))throw new DomainError(409,'coverage_reference_unselected_or_stale');
   }
   const sourceRefs=await tx`select id,revision_id from sources where account_id=${a} and project_id=${p.project_id} order by id`;
   const moments=await tx`select revision_id,event_id,scene_state from moments where account_id=${a} and production_id=${id} and revision_id in ${tx(timeline.entries.map(entry=>entry.moment_revision_id))}`;
   const events=await tx`select * from events where account_id=${a} and project_id=${p.project_id}`;
   const dialogues=await tx`select * from dialogues where account_id=${a} and project_id=${p.project_id}`;
   const intervals=segmentIntervals(timeline.duration_ticks,input.segment_seconds);
   const segments=intervals.map(interval=>{
    const coverage=segmentCoverage(input.coverage,interval.start_tick,interval.end_tick),route=videoRoute(style.intent.media_format,coverage,input.coverage_reviewed);
    const requiredReferences=[...new Set(coverage.filter(row=>row.visibility!=='offscreen'&&row.reference_id).map(row=>row.reference_id!))].map(id=>references.find(ref=>ref.id===id)!);
    const entries=timeline.entries.filter(entry=>entry.start_tick<interval.end_tick&&entry.end_tick>interval.start_tick);
    const selectedMoments=entries.map(entry=>moments.find(moment=>moment.revision_id===entry.moment_revision_id));
    if(selectedMoments.some(moment=>!moment))throw new DomainError(409,'moment_revision_unavailable');
    const issues=sequentialReadiness(route,requiredReferences.length,interval.index,interval.duration_ticks/24000);
    // Plan time: no predecessor clip exists yet, so chained segments declare it unsent until the previous clip is machine-validated. Dispatch recomputes with that clip.
    const inputMapping=route==='seedance'?seedanceInputMapping(interval.index,requiredReferences.length,interval.duration_ticks/24000,null):null;
    if(!input.coverage_reviewed)issues.push('complete_master_coverage_review_required');
    if(coverage.some(row=>row.visibility==='unknown'))issues.push('subject_visibility_unresolved');
    if(coverage.some(row=>row.visibility!=='offscreen'&&!row.reference_id))issues.push('visible_subject_reference_missing');
    const plannedEntities=[...new Set(selectedMoments.flatMap(moment=>SceneDraftSchema.parse(moment!.scene_state).nodes.flatMap(node=>node.entity_id?[node.entity_id]:[])))];
    for(const entityId of plannedEntities){
     const spans=coverage.filter(row=>row.entity_id===entityId).sort((a,b)=>a.local_start_tick-b.local_start_tick);let cursor=0;for(const span of spans){if(span.local_start_tick>cursor)break;cursor=Math.max(cursor,span.local_end_tick);}if(cursor<interval.duration_ticks)issues.push(`planned_entity_coverage_incomplete:${entityId}`);
    }
    const cues=timeline.cues.filter(cue=>cue.enabled&&cue.start_tick!==null&&cue.end_tick!==null&&cue.start_tick<interval.end_tick&&cue.end_tick>interval.start_tick);
    const exactDialogue=cues.map(cue=>{
     const dialogue=dialogues.find(line=>line.id===cue.dialogue_id&&line.revision_id===cue.dialogue_revision_id&&!line.candidate);if(!dialogue)throw new DomainError(409,'dialogue_revision_unresolved');
     if(cue.start_tick!<interval.start_tick||cue.end_tick!>interval.end_tick)issues.push(`dialogue_crosses_segment_boundary:${cue.id}`);
     const speaker=entities.find(entity=>entity.id===dialogue.speaker_entity_id);
     if(dialogue.speaker_kind==='cast'&&(!speaker||speaker.identity_status!=='established'||speaker.revision_id!==dialogue.speaker_revision_id))throw new DomainError(409,'dialogue_speaker_revision_unresolved');
     return {cue_id:cue.id,dialogue_id:dialogue.id,dialogue_revision_id:dialogue.revision_id,speaker:speaker?.display_name??dialogue.speaker_kind,text:dialogue.text,delivery:dialogue.delivery_intent,voice:speaker?.voice??'',start_seconds:(cue.start_tick!-interval.start_tick)/24000,end_seconds:(cue.end_tick!-interval.start_tick)/24000};
    });
    const selectedEvents=events.filter(event=>selectedMoments.some(moment=>moment!.event_id===event.id));
    const referenceLabel=(index:number)=>route==='seedance'?`[Image${index+1}]`:`<IMAGE_${index}>`;
    const components:VideoPromptComponents={style_prefix:style.resolved_style_prefix,narrative_direction:input.narrative_direction,reference_legend:requiredReferences.map((reference,index)=>{const entity=entities.find(entity=>entity.id===reference.entity_id)!,spans=coverage.filter(row=>row.reference_id===reference.id);return {label:referenceLabel(index),entity_name:entity.display_name,appearance:`${reference.branch_label}. ${entity.appearance||entity.summary}`,start_seconds:Math.min(...spans.map(row=>row.local_start_tick))/24000,end_seconds:Math.max(...spans.map(row=>row.local_end_tick))/24000};}),events:selectedEvents.map(event=>({title:event.title,description:event.description})),actions:entries.map(entry=>`Storyboard entry ${entry.id}: master interval ${entry.start_tick/24000}–${entry.end_tick/24000} seconds.`),dialogue:exactDialogue,
     ...(route==='seedance'?{motion_reference:interval.index===0?'Motion reference: [Video1] is the clean animatic for this exact interval. Reproduce its camera path, blocking, timing and staging beat for beat; replace its stand-in geometry with the finished characters and set described below.':'Motion reference: [Video1] is the clean animatic for this exact interval; reproduce its camera path, blocking and timing beat for beat. [Video2] is the machine-validated previous clip; continue directly from its final frame with the same characters, wardrobe, lighting and set.'}:{}),
     camera:'Follow the approved camera movement in the clean animatic segment.',continuity:interval.index===0?'Begin the staged sequence.':'Condition on the exact validated predecessor output and this next clean animatic segment. Preserve the approved characters, states, scene and chronology.'};
    return {id:randomUUID(),revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID(),...interval,route,predecessor_index:interval.index?interval.index-1:null,predecessor_required:interval.index>0,output_time_mapping:route==='seedance'?'segment_local_seconds_from_animatic_interval':'unresolved_until_supported_adapter',input_mapping:inputMapping,model:route==='seedance'?{provider:SEEDANCE_MODEL.provider,slug:SEEDANCE_MODEL.slug,version:SEEDANCE_MODEL.version}:route==='xai'?{provider:'xai',slug:'grok-imagine-video-1.5',version:null}:null,coverage,coverage_review:{reviewed:input.coverage_reviewed,note:input.coverage_review_note,method:'author_master_and_expected_entrance_review'},reference_refs:requiredReferences.map(reference=>({id:reference.id,revision_id:reference.revision_id,artifact_id:reference.artifact_id,entity_id:reference.entity_id,entity_revision_id:reference.entity_revision_id})),entry_refs:entries.map(entry=>({id:entry.id,moment_id:entry.moment_id,moment_revision_id:entry.moment_revision_id})),event_refs:selectedEvents.map(event=>({id:event.id,revision_id:event.revision_id})),dialogue_cues:exactDialogue,components,prompt:flattenVideoPrompt(components),readiness_issues:[...new Set(issues)]};
   });
   const planId=randomUUID(),revision=randomUUID(),operationId=randomUUID();
   const manifest={schema_version:'1.0',tick_rate:24000,master:{id:master.id,revision_id:master.revision_id,content_hash:master.content_hash,duration_ticks:timeline.duration_ticks},source_refs:sourceRefs,storyboard_revision_id:board.revision_id,style_revision_id:style.revision_id,segments,capability_evidence:VIDEO_CAPABILITY_EVIDENCE};
   const snapshot={plan_id:planId,production_id:id,project_id:p.project_id,master_storage_path:master.storage_path,...manifest,actor_user_id:actor(req)};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${p.project_id},'video.segment.prepare',${planId},${createHash('sha256').update(JSON.stringify(snapshot)).digest('hex')},'queued',${req.id},${tx.json(json(snapshot))})`;
   const [plan]=await tx`insert into video_plans(id,revision_id,account_id,project_id,production_id,master_artifact_id,master_artifact_revision_id,storyboard_revision_id,style_revision_id,input,manifest,operation_id,actor_user_id) values(${planId},${revision},${a},${p.project_id},${id},${master.id},${master.revision_id},${board.revision_id},${style.revision_id},${tx.json(input)},${tx.json(json(manifest))},${operationId},${actor(req)}) returning *`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'video.segment.prepare')`;
   return {targetId:planId,result:{plan,operation:{id:operationId,status:'queued'},paid_generation_dispatched:false}};
  });
 });
 /** Sequential generation of one segment on the pinned Seedance 2.0 Fast version. The caller must acknowledge every input the planner declares unsent; nothing is dropped silently. */
 app.post('/productions/:id/video-segments/:segmentId/dispatch',async req=>{
  const {id,segmentId}=z.object({id:z.string().uuid(),segmentId:z.string().uuid()}).parse(req.params),input=VideoSegmentDispatchSchema.parse(req.body);
  if(!process.env.REPLICATE_API_TOKEN)throw new DomainError(409,'replicate_not_configured');mediaStorage();
  return mutate(actor(req),req.id,'video.segment.dispatch',req.headers['idempotency-key'],{production_id:id,segment_id:segmentId,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[segment]=await tx`select s.*,m.storage_path as animatic_storage_path,m.content_hash as animatic_content_hash from video_segments s join media_artifacts m on m.id=s.artifact_id and m.revision_id=s.artifact_revision_id where s.id=${segmentId} and s.revision_id=${input.expected_segment_revision_id} and s.account_id=${a} and s.production_id=${id}`;
   if(!segment)throw new DomainError(409,'segment_revision_changed');const manifest=segment.manifest;
   if(manifest.route!=='seedance'||!manifest.input_mapping)throw new DomainError(409,manifest.route==='xai'?'sequential_provider_combined_input_gate':'video_route_not_dispatchable');
   if(manifest.model?.slug!==SEEDANCE_MODEL.slug||manifest.model?.version!==SEEDANCE_MODEL.version)throw new DomainError(409,'video_plan_model_pin_outdated');
   if((segment.readiness_issues as string[]).length)throw new DomainError(409,'video_segment_readiness_issues_open');
   const [prior]=await tx`select id,status from operations where account_id=${a} and operation_type='video.generate_segment' and input_snapshot->>'segment_id'=${segment.id} and status not in('failed','blocked','cancelled')`;if(prior)return {targetId:segment.id,result:{operation:prior,already_dispatched:true}};
   await assertVideoInputs(tx,a,segment.plan_id);
   // Predecessor: the machine-validated clip of the previous segment, named exactly in the snapshot.
   let predecessor:Record<string,any>|null=null;
   if(segment.segment_index>0){
   const [validated]=await tx`select v.id as output_id,v.revision_id as output_revision_id,m.id as artifact_id,m.storage_path,m.content_hash,(m.metadata->>'duration_ticks')::int as duration_ticks from video_outputs v join video_segments s on s.id=v.segment_id join media_artifacts m on m.id=v.artifact_id where v.account_id=${a} and v.production_id=${id} and v.mode='sequential_segment' and s.plan_id=${segment.plan_id} and s.segment_index=${segment.segment_index-1} and coalesce(v.validation->>'continuation_eligible','false')='true' order by v.created_at desc limit 1`;
    if(!validated)throw new DomainError(409,'predecessor_clip_not_validated');
    predecessor={output_id:validated.output_id,output_revision_id:validated.output_revision_id,artifact_id:validated.artifact_id,storage_path:validated.storage_path,content_hash:validated.content_hash,duration_seconds:validated.duration_ticks/24000};
   }
   const durationSeconds=manifest.duration_ticks/24000;if(!Number.isInteger(durationSeconds)||durationSeconds<SEEDANCE_MODEL.limits.duration_seconds.min||durationSeconds>SEEDANCE_MODEL.limits.duration_seconds.max)throw new DomainError(409,'seedance_duration_unsupported');
   const mapping=seedanceInputMapping(segment.segment_index,manifest.reference_refs.length,durationSeconds,predecessor?predecessor.duration_seconds:null);
   if(mapping.not_sent.some(row=>!input.acknowledged_unsent_inputs.includes(row.input)))throw new DomainError(409,'unsent_inputs_not_acknowledged');
   if(mapping.limits.reference_videos.seconds_used>mapping.limits.reference_videos.seconds_max||mapping.limits.reference_images.used>mapping.limits.reference_images.max)throw new DomainError(409,'seedance_reference_limits_exceeded');
   const rate=seedanceUsdPerSecond(input.resolution,true),estimate=seedanceEstimateUsd(durationSeconds,input.resolution,true);
   if(input.max_cost_usd<estimate)throw new DomainError(422,'video_allowance_below_estimate');
   const priced=await reserveProviderSpend(tx,a,input.max_cost_usd);
   const operationId=randomUUID();
   const snapshot={plan_id:segment.plan_id,segment_id:segment.id,segment_revision_id:segment.revision_id,segment_index:segment.segment_index,production_id:id,project_id:p.project_id,duration_seconds:durationSeconds,resolution:input.resolution,aspect_ratio:'16:9',max_cost_usd:input.max_cost_usd,customer_cost_usd:priced.customer_usd,execution_multiplier:priced.multiplier,plan_code:priced.plan,model:{provider:SEEDANCE_MODEL.provider,slug:SEEDANCE_MODEL.slug,version:SEEDANCE_MODEL.version},pricing:{usd_per_output_second:rate,tier:`video_in:${input.resolution}`,estimate_usd:estimate,customer_estimate_usd:priced.customer_usd},prompt:segment.prompt,input_mapping:mapping,acknowledged_unsent_inputs:input.acknowledged_unsent_inputs,animatic:{artifact_id:segment.artifact_id,artifact_revision_id:segment.artifact_revision_id,storage_path:segment.animatic_storage_path,content_hash:segment.animatic_content_hash},predecessor,reference_refs:manifest.reference_refs,actor_user_id:actor(req),output_id:randomUUID(),output_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID()};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${p.project_id},'video.generate_segment',${`${segment.id}:${randomUUID()}`},${createHash('sha256').update(JSON.stringify(snapshot)).digest('hex')},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd,execution_multiplier) values(${operationId},${a},${priced.customer_usd},${priced.multiplier})`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'video.generate_segment')`;
   return {targetId:segment.id,result:{operation:{id:operationId,status:'queued'},model:snapshot.model,estimate_usd:estimate,customer_estimate_usd:priced.customer_usd,execution_multiplier:priced.multiplier,usd_per_output_second:rate,inputs_sent:mapping.sent,inputs_not_sent:mapping.not_sent,review_required:false,validated_clip:'machine'}};
  });
 });
 app.post('/productions/:id/video-segments/:segmentId/reference-preview',async req=>{
  const {id,segmentId}=z.object({id:z.string().uuid(),segmentId:z.string().uuid()}).parse(req.params),input=VideoPreviewPlanSchema.parse(req.body);
  return mutate(actor(req),req.id,'video.preview.plan',req.headers['idempotency-key'],{production_id:id,segment_id:segmentId,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[segment]=await tx`select * from video_segments where id=${segmentId} and revision_id=${input.expected_segment_revision_id} and account_id=${a} and production_id=${id}`;
   if(!segment)throw new DomainError(409,'segment_revision_changed');const manifest=segment.manifest;
   if(manifest.route!=='xai'||manifest.reference_refs.length<1||manifest.reference_refs.length>7||manifest.duration_ticks%24000||manifest.duration_ticks>15*24000)throw new DomainError(409,'xai_reference_preview_input_incompatible');
   const contentIssues=segment.readiness_issues.filter((issue:string)=>!['xai_animatic_plus_identity_references_incompatible','combined_continuation_inputs_unverified'].includes(issue));if(contentIssues.length)throw new DomainError(409,'video_coverage_or_dialogue_review_required');
   const cost=manifest.duration_ticks/24000*0.14+manifest.reference_refs.length*0.01;
   if(input.max_cost_usd<cost+0.1)throw new DomainError(422,'video_preview_allowance_below_estimate');
   const components={...segment.prompt_components,camera:'Create a reference-guided camera performance using the direction below; this preview does not condition on animatic motion.',continuity:'Independent reference-only preview. It is not a validated production continuation.'};
   const frozen={...input,segment_id:segment.id,segment_revision_id:segment.revision_id,reference_refs:manifest.reference_refs,duration_seconds:manifest.duration_ticks/24000,model:'grok-imagine-video-1.5',resolution:'720p',aspect_ratio:'16:9',original_plan_id:segment.plan_id};
   const [plan]=await tx`insert into video_preview_plans(account_id,project_id,production_id,segment_id,mode,input,prompt,estimated_cost_usd,actor_user_id) values(${a},${p.project_id},${id},${segment.id},'reference_only_preview',${tx.json(json(frozen))},${flattenVideoPrompt(components)},${cost},${actor(req)}) returning *`;
   return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/productions/:id/video-preview-plans/:planId/approve',async req=>{
  const {id,planId}=z.object({id:z.string().uuid(),planId:z.string().uuid()}).parse(req.params),input=ApproveVideoPreviewSchema.parse(req.body);
  if(!process.env.XAI_API_KEY)throw new DomainError(409,'xai_not_configured');mediaStorage();
  return mutate(actor(req),req.id,'video.preview.approve',req.headers['idempotency-key'],{production_id:id,planId,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[plan]=await tx`select * from video_preview_plans where id=${planId} and revision_id=${input.expected_revision_id} and account_id=${a} and production_id=${id} for update`;
   if(!plan)throw new DomainError(409,'video_preview_plan_changed');
   const [prior]=await tx`select id,status from operations where account_id=${a} and operation_type='video.reference_preview' and input_snapshot->>'preview_plan_id'=${plan.id}`;if(prior)return {targetId:plan.id,result:{operation:prior}};
   if(plan.status!=='proposed')throw new DomainError(409,'video_preview_plan_unavailable');
   await assertVideoInputs(tx,a,plan.input.original_plan_id);
   const limit=Number(plan.input.max_cost_usd),[budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${limit},updated_at=now() where account_id=${a} and authorized_usd-spent_usd-held_usd>=${limit} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const operationId=randomUUID(),snapshot={...plan.input,preview_plan_id:plan.id,prompt:plan.prompt,project_id:p.project_id,production_id:id,actor_user_id:actor(req),output_id:randomUUID(),output_revision_id:randomUUID(),artifact_id:randomUUID(),artifact_revision_id:randomUUID()};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${p.project_id},'video.reference_preview',${plan.id},${createHash('sha256').update(JSON.stringify(snapshot)).digest('hex')},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${operationId},${a},${limit})`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'video.reference_preview')`;await tx`update video_preview_plans set status='approved' where id=${plan.id}`;
   return {targetId:plan.id,result:{operation:{id:operationId,status:'queued'},mode:'reference_only_preview'}};
  });
 });
}
export async function assertVideoInputs(tx:postgres.TransactionSql,accountId:string,planId:string){
 const [plan]=await tx`select * from video_plans where id=${planId} and account_id=${accountId}`;if(!plan)throw new DomainError(409,'video_plan_unavailable');
 const [board]=await tx`select revision_id from storyboards where production_id=${plan.production_id} and account_id=${accountId}`;
 const [style]=await tx`select revision_id from project_intents where project_id=${plan.project_id} and account_id=${accountId}`;
 if(board?.revision_id!==plan.storyboard_revision_id||style?.revision_id!==plan.style_revision_id)throw new DomainError(409,'video_plan_inputs_changed');
 const currentSources=await tx`select id,revision_id from sources where project_id=${plan.project_id} and account_id=${accountId} order by id`;
 if(JSON.stringify(currentSources)!==JSON.stringify(plan.manifest.source_refs))throw new DomainError(409,'video_source_revisions_changed');
 for(const segment of plan.manifest.segments)for(const reference of segment.reference_refs){
  const [selected]=await tx`select r.id from reference_images r join reference_selections s on s.reference_id=r.id join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id where r.id=${reference.id} and r.revision_id=${reference.revision_id} and r.account_id=${accountId}`;
  if(!selected)throw new DomainError(409,'video_reference_revisions_changed');
 }
 for(const segment of plan.manifest.segments){
  for(const coverage of segment.coverage){const [entity]=await tx`select id from entities where id=${coverage.entity_id} and revision_id=${coverage.entity_revision_id} and account_id=${accountId}`;if(!entity)throw new DomainError(409,'video_coverage_identity_changed');}
  for(const event of segment.event_refs){const [current]=await tx`select id from events where id=${event.id} and revision_id=${event.revision_id} and account_id=${accountId}`;if(!current)throw new DomainError(409,'video_event_revision_changed');}
  for(const cue of segment.dialogue_cues){const [line]=await tx`select id from dialogues where id=${cue.dialogue_id} and revision_id=${cue.dialogue_revision_id} and candidate=false and account_id=${accountId}`;if(!line)throw new DomainError(409,'video_dialogue_revision_changed');}
 }
}
