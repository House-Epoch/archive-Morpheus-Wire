import {createHash,randomUUID} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {ComicPagePlanRequestSchema,ComicEditionSchema,ComicLayoutSchema,StoryboardSchema,type ComicEdition} from '@morpheus-wire/spatial';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {mediaStorage,signedArtifactUrl} from './media-storage.js';
import {imagePricing,referenceEstimate} from './reference-provider.js';
import {comicFontUrl,blankComicLayout,resolveComicOverlays,validateComicLayout} from './comic-data.js';
import type {ComicInput,ComicSnapshot} from './comic-provider.js';
const json=(v:unknown)=>v as postgres.JSONValue,digest=(v:unknown)=>createHash('sha256').update(JSON.stringify(v)).digest('hex');
const params=(v:unknown)=>z.object({id:z.string().uuid()}).parse(v).id;
async function production(sql:postgres.Sql|postgres.TransactionSql,id:string,accountId:string,write=false){const [p]=await sql`select p.id,p.project_id from productions p join projects s on s.id=p.project_id and s.account_id=p.account_id where p.id=${id} and p.account_id=${accountId} and s.status in ${sql(write?['active']:['active','archived'])}`;if(!p)throw new DomainError(404,'production_not_found');return p;}
export async function assertComicPlanCurrent(sql:postgres.Sql|postgres.TransactionSql,a:string,plan:{production_id:string;project_id:string;storyboard_revision_id:string;style_revision_id:string;inputs:ComicInput[]}){
 const [board]=await sql`select id from storyboards where account_id=${a} and production_id=${plan.production_id} and revision_id=${plan.storyboard_revision_id}`;
 const [style]=await sql`select id from project_intents where account_id=${a} and project_id=${plan.project_id} and revision_id=${plan.style_revision_id}`;
 if(!board||!style)throw new DomainError(409,'comic_plan_inputs_changed');
 for(const ref of plan.inputs.filter(i=>i.kind==='reference')){const [r]=await sql`select r.id from reference_images r join reference_selections s on s.reference_id=r.id join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id where r.account_id=${a} and r.project_id=${plan.project_id} and r.id=${ref.id} and r.revision_id=${ref.revision_id} and r.style_revision_id=${plan.style_revision_id}`;if(!r)throw new DomainError(409,'comic_reference_changed');}
}
export function registerComicRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/comic-font',async(req,reply)=>{await account(actor(req));return reply.header('Content-Type','font/ttf').header('Cache-Control','private,max-age=86400').send(await readFile(comicFontUrl));});
 app.get('/productions/:id/comic',async req=>{
  const id=params(req.params),a=await account(actor(req)),p=await production(db,id,a.id);
  let storage=true;try{mediaStorage();}catch{storage=false;}
  const [edition]=await db`select * from comic_editions where account_id=${a.id} and production_id=${id}`;
  const editionState=ComicEditionSchema.parse(edition?.state??{pages:[]});
  const raw=await db`select p.*,a.width,a.height,a.content_hash,a.storage_path from comic_pages p join media_artifacts a on a.id=p.artifact_id and a.revision_id=p.artifact_revision_id where p.account_id=${a.id} and p.production_id=${id} order by p.created_at desc limit 100`;
  const missing=editionState.pages.filter(e=>!raw.some(p=>p.id===e.page_id&&p.revision_id===e.page_revision_id));
  if(missing.length)raw.push(...await db`select p.*,a.width,a.height,a.content_hash,a.storage_path from comic_pages p join media_artifacts a on a.id=p.artifact_id and a.revision_id=p.artifact_revision_id where p.account_id=${a.id} and p.production_id=${id} and p.id in ${db(missing.map(e=>e.page_id))}`);
  const pages=await Promise.all(raw.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:storage?await signedArtifactUrl(storage_path).catch(()=>null):null};}));
  const layoutIds=editionState.pages.map(e=>e.layout_revision_id).filter((id):id is string=>id!==null);
  const layouts=layoutIds.length?await db`select * from comic_layouts where account_id=${a.id} and production_id=${id} and revision_id in ${db(layoutIds)}`:[];
  const resolved=await Promise.all(layouts.map(async row=>{try{return {...row,resolved_overlays:await resolveComicOverlays(db,a.id,p.project_id,row.state)};}catch{return {...row,resolved_overlays:[],conflict:'canonical_dialogue_revision_unavailable'};}}));
  const outputs=await db`select id,revision_id,storage_path,media_type,metadata,created_at from media_artifacts where account_id=${a.id} and production_id=${id} and media_kind='comic_export' order by created_at desc limit 25`;
  const artifacts=await Promise.all(outputs.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:storage?await signedArtifactUrl(storage_path).catch(()=>null):null};}));
  return {pages,edition:edition??null,layouts:resolved,artifacts,plans:await db`select * from comic_page_plans where account_id=${a.id} and production_id=${id} order by created_at desc limit 30`,operations:await db`select id,status,error_code,operation_type,result,input_snapshot->>'comic_plan_id' as plan_id,input_snapshot->>'format' as format from operations where account_id=${a.id} and project_id=${p.project_id} and input_snapshot->>'production_id'=${id} and operation_type in ('comic.page','comic.export') order by created_at desc limit 30`,capability:{configured:storage&&!!process.env.OPENAI_API_KEY,model:'gpt-image-2',max_inputs:10,provider_evidence:'adapter_implemented_live_probe_required'}};
 });
 app.post('/productions/:id/comic/plans',async req=>{
  const id=params(req.params),input=ComicPagePlanRequestSchema.parse(req.body);
  return mutate(actor(req),req.id,'comic.plan',req.headers['idempotency-key'],{production_id:id,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[board]=await tx`select * from storyboards where account_id=${a} and production_id=${id} and revision_id=${input.expected_storyboard_revision_id}`;
   if(input.replaces_page_id){const [parent]=await tx`select id from comic_pages where account_id=${a} and production_id=${id} and id=${input.replaces_page_id}`;if(!parent)throw new DomainError(409,'comic_parent_page_unavailable');}
   if(!board)throw new DomainError(409,'storyboard_revision_conflict');
   const state=StoryboardSchema.parse(board.state),entries=state.entries.filter(e=>input.entry_ids.includes(e.id));if(entries.length!==input.entry_ids.length)throw new DomainError(409,'comic_storyboard_entry_unavailable');
   const [style]=await tx`select revision_id,resolved_style_prefix from project_intents where account_id=${a} and project_id=${p.project_id}`;if(!style)throw new DomainError(409,'project_style_required');
   const inputs:ComicInput[]=[];
   for(const entry of entries){const [m]=await tx`select * from moments where account_id=${a} and production_id=${id} and id=${entry.moment_id} and revision_id=${entry.moment_revision_id}`;if(!m)throw new DomainError(409,'comic_moment_revision_unavailable');inputs.push({kind:'moment',id:m.id,revision_id:m.revision_id,entry_id:entry.id,event_id:m.event_id,dialogue_associations:state.cues.filter(c=>c.enabled&&c.entry_id===entry.id).map(c=>({dialogue_id:c.dialogue_id,dialogue_revision_id:c.dialogue_revision_id})),storage_path:m.capture_storage_path,content_hash:m.capture_hash,label:String(m.name)});}
   for(const refId of input.reference_ids){const [r]=await tx`select r.*,a.revision_id as artifact_revision_id,a.storage_path,a.content_hash,e.display_name from reference_images r join reference_selections s on s.reference_id=r.id join media_artifacts a on a.id=r.artifact_id join entities e on e.id=r.entity_id and e.revision_id=r.entity_revision_id where r.id=${refId} and r.account_id=${a} and r.project_id=${p.project_id} and r.style_revision_id=${style.revision_id}`;if(!r)throw new DomainError(409,'comic_selected_reference_unavailable_or_stale');inputs.push({kind:'reference',id:r.id,revision_id:r.revision_id,artifact_id:r.artifact_id,artifact_revision_id:r.artifact_revision_id,storage_path:r.storage_path,content_hash:r.content_hash,label:`${r.display_name} (${r.branch_label})`});}
   // Staging stand-ins (blockout cylinders, placeholder boxes) mean the thing they are labelled with, never the shape.
   const legends:string[]=[];
   for(const [index,entry] of entries.entries()){const [m]=await tx`select scene_state from moments where account_id=${a} and production_id=${id} and id=${entry.moment_id} and revision_id=${entry.moment_revision_id}`;const nodes=((m?.scene_state as {nodes?:{name:string;semantic_role:string;geometry:{kind:string}}[]})?.nodes??[]).filter(n=>n.semantic_role==='cast_blockout'||/\((placeholder|blockout)\)$/.test(n.name)||(n.semantic_role==='prop'&&n.geometry.kind!=='model'));if(nodes.length)legends.push(`Panel ${index+1}: ${nodes.map(n=>`the plain ${n.geometry.kind} labelled "${n.name}" stands for ${n.name.replace(/\s*\((placeholder|blockout|facing)\)$/,'')} — draw the real thing at that position and size, not a ${n.geometry.kind}`).join('; ')}.`);}
   const prompt=[style.resolved_style_prefix,`Create exactly one finished comic page, ${input.size} pixels. Reading direction ${input.direction==='ltr'?'left to right':'right to left'}. Use ${entries.length} ordered panels corresponding to the supplied captured moments. Keep readable panel separation and coherent spatial relationships. Preserve identity from the following reference plates.`,inputs.map((i,index)=>`Input ${index+1}: ${i.kind==='moment'?'ordered panel composition and staging':'canonical identity reference'} — ${i.label}`).join('\n'),legends.length?`What the staging stand-ins mean: ${legends.join(' ')}`:'','Produce clean page ART ONLY: no lettering, dialogue, speech balloons, caption boxes, sound effects, labels or watermark. Leave clear negative space for separately authored text overlays. The application adds exact canonical dialogue later.',`Page direction and composition brief: ${input.creative_brief}`].filter(Boolean).join('\n\n');
   if(prompt.length>30000)throw new DomainError(422,'comic_prompt_too_long');
   const base=referenceEstimate(prompt,input.quality,true,input.size),estimate={...base,reserve_recommended_usd:Math.ceil((base.reserve_recommended_usd+0.25*(inputs.length-1))*100)/100,input_image_count:inputs.length};
   if(input.max_cost_usd<estimate.reserve_recommended_usd)throw new DomainError(422,'comic_budget_below_estimate');
   const requestHash=digest({input,prompt,inputs,style_revision_id:style.revision_id}),[plan]=await tx`insert into comic_page_plans(account_id,project_id,production_id,storyboard_revision_id,style_revision_id,input,input_manifest,prompt,request_hash,pricing_evidence,actor_user_id) values(${a},${p.project_id},${id},${board.revision_id},${style.revision_id},${tx.json(json(input))},${tx.json(json(inputs))},${prompt},${requestHash},${tx.json({...imagePricing,...estimate})},${actor(req)}) returning *`;
   return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/productions/:id/comic/plans/:planId/approve',async req=>{
  const {id,planId}=z.object({id:z.string().uuid(),planId:z.string().uuid()}).parse(req.params),input=z.object({expected_revision_id:z.string().uuid(),approve_spend:z.literal(true)}).strict().parse(req.body);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');mediaStorage();
  return mutate(actor(req),req.id,'comic.approve',req.headers['idempotency-key'],{production_id:id,planId,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true);await assertExecutionAuthority(tx,a,'comic.page');
   const [plan]=await tx`select * from comic_page_plans where id=${planId} and revision_id=${input.expected_revision_id} and account_id=${a} and production_id=${id} for update`;if(!plan)throw new DomainError(409,'comic_plan_changed');
   const [prior]=await tx`select id,status from operations where account_id=${a} and operation_type='comic.page' and idempotency_key=${plan.id}`;if(prior)return {targetId:plan.id,result:{operation:prior}};
   if(plan.status!=='proposed')throw new DomainError(409,'comic_plan_unavailable');
   await assertComicPlanCurrent(tx,a,{production_id:id,project_id:p.project_id,storyboard_revision_id:plan.storyboard_revision_id,style_revision_id:plan.style_revision_id,inputs:plan.input_manifest});
   const max=Number(plan.input.max_cost_usd),[budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${max},updated_at=now() where account_id=${a} and authorized_usd-spent_usd-held_usd>=${max} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID(),snapshot:ComicSnapshot={project_id:p.project_id,production_id:id,comic_plan_id:plan.id,plan_revision_id:plan.revision_id,storyboard_revision_id:plan.storyboard_revision_id,style_revision_id:plan.style_revision_id,actor_user_id:actor(req),model:'gpt-image-2',size:plan.input.size,quality:plan.input.quality,prompt:plan.prompt,request_hash:plan.request_hash,max_cost_usd:max,inputs:plan.input_manifest,artifact_id:randomUUID(),artifact_revision_id:randomUUID(),page_id:randomUUID(),page_revision_id:randomUUID(),snapshot_policy:'export_pinned_revision'};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a},${p.project_id},'comic.page',${plan.id},${plan.request_hash},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a},${max})`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${opId},'comic.page')`;await tx`update comic_page_plans set status='approved',approved_at=now() where id=${plan.id}`;
   return {targetId:plan.id,result:{operation:{id:opId,status:'queued'}}};
  });
 });
 app.put('/productions/:id/comic/edition',async req=>{
  const id=params(req.params),input=z.object({expected_revision_id:z.string().uuid().nullable(),edition:ComicEditionSchema,reviewed_art:z.literal(true)}).strict().parse(req.body);
  return mutate(actor(req),req.id,'comic.edition.save',req.headers['idempotency-key'],{production_id:id,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[current]=await tx`select * from comic_editions where account_id=${a} and production_id=${id} for update`;if((current?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'comic_edition_revision_conflict');
   for(const entry of input.edition.pages){const [page]=await tx`select id from comic_pages where account_id=${a} and production_id=${id} and id=${entry.page_id} and revision_id=${entry.page_revision_id}`;if(!page)throw new DomainError(409,'comic_page_revision_unavailable');if(entry.layout_revision_id){const [layout]=await tx`select revision_id from comic_layouts where account_id=${a} and production_id=${id} and page_id=${entry.page_id} and page_revision_id=${entry.page_revision_id} and revision_id=${entry.layout_revision_id}`;if(!layout)throw new DomainError(409,'comic_layout_revision_unavailable');}}
   const edition=await writeEdition(tx,a,p.project_id,id,current,input.edition);return {targetId:edition.id,result:{edition}};
  });
 });
 app.put('/productions/:id/comic/layouts/:entryId',async req=>{
  const {id,entryId}=z.object({id:z.string().uuid(),entryId:z.string().uuid()}).parse(req.params),input=z.object({expected_edition_revision_id:z.string().uuid(),layout:ComicLayoutSchema}).strict().parse(req.body);
  return mutate(actor(req),req.id,'comic.layout.save',req.headers['idempotency-key'],{production_id:id,entryId,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true),[edition]=await tx`select * from comic_editions where account_id=${a} and production_id=${id} and revision_id=${input.expected_edition_revision_id} for update`;if(!edition)throw new DomainError(409,'comic_edition_revision_conflict');
   const state=ComicEditionSchema.parse(edition.state),entry=state.pages.find(e=>e.id===entryId);if(!entry)throw new DomainError(409,'comic_page_placement_unavailable');
   const [page]=await tx`select a.width,a.height from comic_pages p join media_artifacts a on a.id=p.artifact_id and a.revision_id=p.artifact_revision_id where p.account_id=${a} and p.production_id=${id} and p.id=${entry.page_id} and p.revision_id=${entry.page_revision_id}`;if(!page)throw new DomainError(409,'comic_page_unavailable');
   await validateComicLayout(tx,a,p.project_id,input.layout,page.width,page.height);const revision=randomUUID();
   await tx`insert into comic_layouts(revision_id,account_id,production_id,page_id,page_revision_id,state,actor_user_id) values(${revision},${a},${id},${entry.page_id},${entry.page_revision_id},${tx.json(json(input.layout))},${actor(req)})`;
   const updated=await writeEdition(tx,a,p.project_id,id,edition,{pages:state.pages.map(e=>e.id===entryId?{...e,layout_revision_id:revision}:e)});
   return {targetId:entry.page_id,result:{edition:updated,layout_revision_id:revision}};
  });
 });
 app.post('/productions/:id/comic/exports',async req=>{
  const id=params(req.params),input=z.object({expected_edition_revision_id:z.string().uuid(),format:z.enum(['pdf','png_zip']),reviewed_layout:z.literal(true)}).strict().parse(req.body),key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);mediaStorage();
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');await assertExecutionAuthority(tx,a.id,'comic.export');
   const hash=digest({id,...input}),[prior]=await tx`select id,status,request_hash from operations where account_id=${a.id} and operation_type='comic.export' and idempotency_key=${key}`;if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return {operation:{id:prior.id,status:prior.status}};}
   const p=await production(tx,id,a.id,true),[edition]=await tx`select * from comic_editions where account_id=${a.id} and production_id=${id} and revision_id=${input.expected_edition_revision_id}`;if(!edition)throw new DomainError(409,'comic_edition_revision_conflict');
   const state=ComicEditionSchema.parse(edition.state);if(!state.pages.length||state.pages.length>40)throw new DomainError(422,'comic_export_requires_1_to_40_pages');const pages=[];
   for(const entry of state.pages){const [page]=await tx`select p.*,a.storage_path,a.content_hash,a.width,a.height from comic_pages p join media_artifacts a on a.id=p.artifact_id and a.revision_id=p.artifact_revision_id where p.account_id=${a.id} and p.production_id=${id} and p.id=${entry.page_id} and p.revision_id=${entry.page_revision_id}`;if(!page)throw new DomainError(409,'comic_page_unavailable');const [layout]=entry.layout_revision_id?await tx`select state from comic_layouts where account_id=${a.id} and production_id=${id} and revision_id=${entry.layout_revision_id} and page_id=${entry.page_id} and page_revision_id=${entry.page_revision_id}`:[];if(entry.layout_revision_id&&!layout)throw new DomainError(409,'comic_layout_unavailable');const layoutState=layout?.state??blankComicLayout(),validated=await validateComicLayout(tx,a.id,p.project_id,layoutState,page.width,page.height);pages.push({...entry,artifact_id:page.artifact_id,artifact_revision_id:page.artifact_revision_id,storage_path:page.storage_path,content_hash:page.content_hash,width:page.width,height:page.height,layout:layoutState,resolved_overlays:validated.resolved});}
   const opId=randomUUID(),snapshot={schema_version:'1.0',project_id:p.project_id,production_id:id,edition_id:edition.id,edition_revision_id:edition.revision_id,pages,format:input.format,snapshot_policy:'export_pinned_revision',artifact_id:randomUUID(),artifact_revision_id:randomUUID(),requested_at:new Date().toISOString()};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${p.project_id},'comic.export',${key},${hash},'queued',${req.id},${tx.json(json(snapshot))})`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'comic.export')`;return {operation:{id:opId,status:'queued'}};
  });
 });
}
async function writeEdition(tx:postgres.TransactionSql,a:string,projectId:string,productionId:string,current:Record<string,any>|undefined,state:ComicEdition){
 const id=current?.id??randomUUID(),revision=randomUUID();await tx`insert into mw2_private.comic_edition_revisions(revision_id,record_id,account_id,project_id,production_id,state) values(${revision},${id},${a},${projectId},${productionId},${tx.json(json(state))})`;
 const [edition]=await tx`insert into comic_editions(id,revision_id,account_id,project_id,production_id,state) values(${id},${revision},${a},${projectId},${productionId},${tx.json(json(state))}) on conflict(production_id) do update set revision_id=excluded.revision_id,state=excluded.state,updated_at=now() returning *`;return edition!;
}
