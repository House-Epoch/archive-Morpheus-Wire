// Live verification driver for the story understanding harness (contract 4).
// Reads the local ignored .env only to sign in as the authorized verification user; prints no secrets.
import {readFile,writeFile} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {randomUUID} from 'node:crypto';
import {createClient} from '@supabase/supabase-js';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../../',import.meta.url));
const env=parseEnv(await readFile(root+'.env','utf8'));
if(env.SUPABASE_URL!=='https://vbngnuvzcqpvzizrmvdj.supabase.co'||!env.MW2_TEST_EMAIL||!env.MW2_TEST_PASSWORD)throw new Error('Authorized verification login missing');
const [scenario='orchard',capArg='1.50']=process.argv.slice(2);
const supabase=createClient(env.SUPABASE_URL,env.SUPABASE_PUBLISHABLE_KEY,{auth:{persistSession:false,autoRefreshToken:false}});
const signin=await supabase.auth.signInWithPassword({email:env.MW2_TEST_EMAIL,password:env.MW2_TEST_PASSWORD});
if(signin.error)throw new Error('Sign-in failed: '+signin.error.status);
const token=signin.data.session.access_token;
const base='http://127.0.0.1:3000/api';
async function api(path,method='GET',body){const r=await fetch(base+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':randomUUID()},...(body!==undefined?{body:JSON.stringify(body)}:{})});const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(`${method} ${path} â†’ ${r.status} ${j.error??''} ${JSON.stringify(j.issues??'')}`);return j;}
const log=(event,data={})=>console.log(JSON.stringify({time:new Date().toISOString(),event,...data}));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function waitForOperation(projectId,operationId,timeoutMs=20*60_000){
 const started=Date.now();let lastPhase='';
 while(Date.now()-started<timeoutMs){
  const {operations}=await api(`/projects/${projectId}/operations`);const op=operations.find(o=>o.id===operationId);
  const bible=await api(`/projects/${projectId}/bible`);const run=(bible.knowledge_runs??[]).find(r=>r.operation_id===operationId);
  const phase=`${op?.status}:${run?.status}:${run?.progress?.phase}:${run?.progress?.completed??''}/${run?.progress?.total??''}`;
  if(phase!==lastPhase){log('progress',{operation_id:operationId,phase,estimated_cost_usd:op?.estimated_cost_usd});lastPhase=phase;}
  if(op&&['succeeded','failed','cancelled','blocked','superseded'].includes(op.status))return op;
  await sleep(5000);
 }
 throw new Error('operation timeout');
}
async function waitForProposal(projectId,proposalId,timeoutMs=8*60_000){
 const started=Date.now();while(Date.now()-started<timeoutMs){const {proposals}=await api(`/projects/${projectId}/bible/proposals`);const p=proposals.find(x=>x.id===proposalId);if(p&&!['drafting'].includes(p.status))return p;await sleep(4000);}throw new Error('proposal timeout');
}
async function readAndAnalyze(project,sourceIds,cap){
 const capability=await api('/capabilities');
 const input={source_ids:sourceIds,expected_project_revision_id:project.revision_id,max_cost_usd:Number(cap),model:capability.knowledge.model};
 const plan=await api(`/projects/${project.id}/analysis-plan`,'POST',input);
 log('analysis_plan',{mode:plan.mode,existing_identities:plan.existing_identities,counts:plan.counts,calls:plan.plan.normal_calls,ceiling_usd:plan.plan.output_component_ceiling_usd,eligibility:plan.eligibility,manifest_hash:plan.manifest_hash});
 if(!plan.eligibility.allowed)throw new Error('plan not allowed: '+plan.eligibility.reason);
 const started=await api(`/projects/${project.id}/analyze`,'POST',{...input,expected_manifest_hash:plan.manifest_hash,...(plan.eligibility.retry_of_operation_id?{retry_of_operation_id:plan.eligibility.retry_of_operation_id}:{}),...(plan.reuse?{reuse_notes_from_operation_id:plan.reuse.from_operation_id}:{})});
 log('analysis_started',{operation_id:started.operation.id,knowledge_run_id:started.knowledge_run_id});
 const op=await waitForOperation(project.id,started.operation.id);
 log('analysis_finished',{operation_id:op.id,status:op.status,error_code:op.error_code,result:op.result,estimated_cost_usd:op.estimated_cost_usd});
 return op;
}
function summarize(bible){
 return {
  entities:(bible.entities??[]).map(e=>({name:e.display_name,kind:e.entity_kind,status:e.identity_status,origin:e.canon_origin,aliases:e.aliases,dossier_kind:e.dossier?.kind,core:e.dossier?.core_identity,age_branches:e.dossier?.age_branches?.map(b=>`${b.label} (${b.life_stage}${b.approximate_age?`, ${b.approximate_age}`:''})`),states:(e.dossier?.appearance_states??e.dossier?.states??[]).map(s=>s.label),areas:e.dossier?.spatial_structure?.areas?.map(a=>a.label),capability:e.dossier?.behavior?.capability_class,voice:e.dossier?.voice,psychology:e.dossier?.psychology})),
  events:(bible.events??[]).map(e=>({seq:e.sequence_index,title:e.title,time:e.time_description,certainty:e.time_certainty,state_changes:e.state_changes})),
  dialogues:(bible.dialogues??[]).map(d=>({text:d.text,speaker:(bible.entities??[]).find(e=>e.id===d.speaker_entity_id)?.display_name??d.speaker_kind,candidate:d.candidate,event:(bible.events??[]).find(e=>e.id===d.event_id)?.title??null})),
  findings:(bible.conflicts??[]).map(c=>({kind:c.kind,description:c.description})),
  claims:(bible.claims??[]).length,relationships:(bible.relationships??[]).map(r=>`${(bible.entities??[]).find(e=>e.id===r.from_entity_id)?.display_name} â†’ ${(bible.entities??[]).find(e=>e.id===r.to_entity_id)?.display_name}: ${r.relationship_type}`),
  notebook:(bible.knowledge_notebook_pages??[]).map(p=>({kind:p.kind,title:p.title,iteration:p.iteration,links:p.links,words:p.body.split(/\s+/).length})),
  approval:bible.bible_approval,
 };
}
try{await api('/account');}catch{await api('/account','POST',{display_name:'MW2 Verification'});}
const evidence={scenario,started_at:new Date().toISOString(),steps:[]};
if(scenario==='orchard'){
 const reuse=process.argv[4];let project,source;
 if(reuse){project=(await api('/projects')).projects.find(p=>p.id===reuse);if(!project)throw new Error('project not found');source=(await api(`/projects/${project.id}/sources`)).sources[0];log('project_reused',{project_id:project.id,source_id:source.id});}
 else{
  project=(await api('/projects','POST',{name:'Verification - Glass Orchard (story understanding 4)',description:'Labeled verification story. Agent-authored fictional source; real provider run.'})).project;
  log('project_created',{project_id:project.id});
  const text=await readFile(root+'verification/sources/02-glass-orchard.txt','utf8');
  source=(await api(`/projects/${project.id}/sources`,'POST',{title:'The Glass Orchard',authored_text:text,origin:'uploaded_text'})).source;
  project=(await api('/projects')).projects.find(p=>p.id===project.id);
 }
 const op=await readAndAnalyze(project,[source.id],capArg);evidence.steps.push({step:'initial_reading',operation:op});
 let bible=await api(`/projects/${project.id}/bible`);evidence.steps.push({step:'bible_after_reading',summary:summarize(bible)});
 log('bible_summary',summarize(bible));
 if(op.status==='succeeded'){
  // Visual direction, then Bible approval (gate G1).
  const intent={target_duration_seconds:null,media_format:'illustrated',creative_freedom:'source_faithful',quality:'medium',resolution:'1080p',aspect_ratio:'16:9',style:{description:'Quiet illustrated realism with weathered glass, soft dust light and restrained colour; verification project.',palette:'Charcoal, brass, faded orange, cold blue',lighting:'Diffuse daylight through broken panes',materials:'Ink line with muted wash'}};
  const proposal=await api(`/projects/${project.id}/intent/proposal`,'POST',{expected_revision_id:null,intent});
  await api(`/projects/${project.id}/intent`,'PUT',{expected_revision_id:null,intent,impact_token:proposal.impact_token});
  let approval=(await api(`/projects/${project.id}/bible/approval`)).approval;log('approval_status_before',approval);
  if(!approval.blockers.length){const approved=await api(`/projects/${project.id}/bible/approve`,'POST',{expected_snapshot_hash:approval.snapshot_hash,acknowledged_open_items:approval.open_items,note:'Verification approval of the Glass Orchard Bible.'});log('bible_approved',approved.approval);evidence.steps.push({step:'bible_approved',approval:approved.approval});}
  // Astra edit proposal on the protagonist.
  const nara=(bible.entities??[]).find(e=>e.entity_kind==='cast'&&/nara/i.test(e.display_name))??(bible.entities??[]).find(e=>e.entity_kind==='cast');
  if(nara){
   const created=await api(`/projects/${project.id}/bible/proposals`,'POST',{entity_id:nara.id,expected_entity_revision_id:nara.revision_id,instruction:'Her coat in 2044 should be deep forest green rather than charcoal. Keep everything else exactly as the source says.',max_cost_usd:0.6});
   log('proposal_started',{proposal_id:created.proposal_id,operation_id:created.operation.id});
   const drafted=await waitForProposal(project.id,created.proposal_id);
   log('proposal_drafted',{status:drafted.status,changes:drafted.changes,impact:drafted.impact,rationale:drafted.proposal?.rationale,caution:drafted.proposal?.caution,cost:drafted.estimated_cost_usd,error:drafted.error_code});
   evidence.steps.push({step:'proposal_drafted',proposal:drafted});
   if(drafted.status==='proposed'&&!drafted.proposal.unchanged){const applied=await api(`/projects/${project.id}/bible/proposals/${drafted.id}/apply`,'POST',{expected_proposal_revision_id:drafted.revision_id,reason:'Verification: apply Astra-drafted coat colour change.'});log('proposal_applied',{revision:applied.entity.revision_id,physical_baseline:applied.entity.dossier?.core_identity?.physical_baseline,states:(applied.entity.dossier?.appearance_states??[]).map(s=>s.label)});evidence.steps.push({step:'proposal_applied',entity:applied.entity});}
   approval=(await api(`/projects/${project.id}/bible/approval`)).approval;log('approval_status_after_edit',{status:approval.status});
  }
 }
 evidence.project_id=project.id;
}
if(scenario==='lantern'){
 const {project}=await api('/projects','POST',{name:'Verification - Lantern Harbor (incremental reading)',description:'Labeled verification story. Two statements read one after the other to exercise incremental reconciliation.'});
 log('project_created',{project_id:project.id});
 const ada=await api(`/projects/${project.id}/sources`,'POST',{title:"Lantern Harbor: Ada's statement",authored_text:await readFile(root+'verification/sources/03-lantern-statement-ada.txt','utf8'),origin:'uploaded_text'});
 const first=await readAndAnalyze(project,[ada.source.id],capArg);evidence.steps.push({step:'initial_reading',operation:first});
 let bible=await api(`/projects/${project.id}/bible`);log('bible_after_first',summarize(bible));evidence.steps.push({step:'bible_after_first',summary:summarize(bible)});
 if(first.status==='succeeded'){
  const fresh=(await api('/projects')).projects.find(p=>p.id===project.id);
  const leon=await api(`/projects/${project.id}/sources`,'POST',{title:"Lantern Harbor: Leon's statement",authored_text:await readFile(root+'verification/sources/04-lantern-statement-leon.txt','utf8'),origin:'uploaded_text'});
  const latest=(await api('/projects')).projects.find(p=>p.id===project.id);
  const second=await readAndAnalyze(latest??fresh,[leon.source.id],capArg);evidence.steps.push({step:'incremental_reading',operation:second});
  bible=await api(`/projects/${project.id}/bible`);log('bible_after_incremental',summarize(bible));evidence.steps.push({step:'bible_after_incremental',summary:summarize(bible)});
 }
 evidence.project_id=project.id;
}
if(scenario==='rename'){
 const projectId=process.argv[4],name=process.argv[5];const project=(await api('/projects')).projects.find(p=>p.id===projectId);if(!project||!name)throw new Error('project id and new name required');
 const {project:renamed}=await api(`/projects/${project.id}`,'PATCH',{name,description:project.description,status:project.status,expected_revision_id:project.revision_id});
 log('project_renamed',{project_id:renamed.id,name:renamed.name});evidence.project_id=renamed.id;
}
if(scenario==='reference'){
 // Stage 3: reference plate behind the Bible approval gate. Root identity plate for one established cast member.
 const projectId=process.argv[4],namePattern=new RegExp(process.argv[5]??'.', 'i');const project=(await api('/projects')).projects.find(p=>p.id===projectId);if(!project)throw new Error('project not found');
 let approval=(await api(`/projects/${project.id}/bible/approval`)).approval;
 if(approval.status!=='approved'){if(approval.blockers.length)throw new Error('approval blocked: '+approval.blockers.join(','));const approved=await api(`/projects/${project.id}/bible/approve`,'POST',{expected_snapshot_hash:approval.snapshot_hash,acknowledged_open_items:approval.open_items,note:'Re-approval before reference generation (verification).'});log('bible_reapproved',approved.approval);}
 const bible=await api(`/projects/${project.id}/bible`);
 const presentation=process.argv[6]??'human',quality=process.argv[7]??'medium',wantedKind=presentation==='object'?'prop':'cast';
 const entity=(bible.entities??[]).find(e=>e.entity_kind===wantedKind&&e.identity_status==='established'&&namePattern.test(e.display_name));if(!entity)throw new Error(`no matching established ${wantedKind}`);
 const d=entity.dossier??{},branch=(d.age_branches??[]).find(b=>/2044|adult/i.test(`${b.label} ${b.life_stage}`))??d.age_branches?.[0];
 const description=[entity.summary,d.core_identity?.physical_baseline,d.core_identity?.physical_description,branch?`${branch.label}: ${branch.appearance}`:'',entity.appearance,...((d.appearance_states??d.states??[]).map(s=>`${s.label}: ${s.description??s.appearance??''}`))].filter(Boolean).join(' ');
 const plan=await api(`/projects/${project.id}/references/plans`,'POST',{entity_id:entity.id,expected_entity_revision_id:entity.revision_id,kind:'root',branch_label:'root',parent_reference_id:null,description:description.slice(0,8000),presentation,quality,max_cost_usd:Number(capArg)});
 log('reference_plan',{plan_id:plan.plan.id,entity:entity.display_name,estimate:plan.plan.pricing_evidence,prompt_chars:plan.plan.prompt.length});
 const approved=await api(`/projects/${project.id}/references/plans/${plan.plan.id}/approve`,'POST',{expected_revision_id:plan.plan.revision_id});
 log('reference_started',{operation_id:approved.operation.id});
 const started=Date.now();let op;
 while(Date.now()-started<15*60_000){const {operations}=await api(`/projects/${project.id}/references`);op=operations.find(o=>o.id===approved.operation.id);if(op&&['succeeded','failed','cancelled','blocked','superseded'].includes(op.status))break;await sleep(5000);}
 log('reference_finished',{status:op?.status,error_code:op?.error_code,result:op?.result});
 const refs=await api(`/projects/${project.id}/references`);const image=refs.references.find(r=>r.id===op?.result?.reference_id);
 log('reference_record',image?{id:image.id,kind:image.kind,width:image.width,height:image.height,content_hash:image.content_hash,has_signed_url:!!image.url,validation:image.validation}:{missing:true});
 if(image){const selected=await api(`/projects/${project.id}/references/${image.id}/select`,'POST',{expected_revision_id:image.revision_id});log('reference_selected',selected);}
 evidence.steps.push({step:'reference_plate',plan:plan.plan,operation:op,reference:image?{...image,url:undefined}:null});
 const [call]=[refs.operations.find(o=>o.id===approved.operation.id)];evidence.steps.push({step:'reference_operation',operation:call});
 evidence.project_id=project.id;
}
if(scenario==='reference-download'){
 const refs=await api(`/projects/${process.argv[4]}/references`);const image=refs.references.find(r=>r.id===process.argv[5])??refs.references[0];if(!image?.url)throw new Error('no signed url');
 const bytes=Buffer.from(await(await fetch(image.url)).arrayBuffer());const out=process.argv[6]??`${process.env.TEMP}/mw2-reference-${image.id}.png`;await writeFile(out,bytes);log('reference_downloaded',{id:image.id,bytes:bytes.length,path:out,content_hash_matches:(await import('node:crypto')).createHash('sha256').update(bytes).digest('hex')===image.content_hash});evidence.project_id=process.argv[4];
}
if(scenario==='meshy-model'){
 // Stage 3: one requested meshy-7 image-to-3d attempt from the selected root plate. A provider rejection is evidence for gate X01, not a substitution.
 const projectId=process.argv[4];const refs=await api(`/projects/${projectId}/references`);const image=refs.references.find(r=>r.selected&&r.kind==='root'&&(!process.argv[5]||r.id===process.argv[5]));if(!image)throw new Error('no selected root reference');
 const plan=await api(`/projects/${projectId}/models/plans`,'POST',{reference_id:image.id,expected_reference_revision_id:image.revision_id,height_meters:Number(process.argv[6]??1.65),max_native_credits:40});
 log('model_plan',{plan_id:plan.plan.id,input:plan.plan.input});
 let approved;try{approved=await api(`/projects/${projectId}/models/plans/${plan.plan.id}/approve`,'POST',{expected_revision_id:plan.plan.revision_id});}catch(error){log('model_approve_failed',{error:String(error.message)});evidence.steps.push({step:'model_approve_failed',error:String(error.message)});}
 if(approved){
  log('model_started',{operation_id:approved.operation.id});const started=Date.now();let op;
  while(Date.now()-started<40*60_000){const reps=await api(`/projects/${projectId}/representations`);op=reps.operations.find(o=>o.id===approved.operation.id);if(op&&['succeeded','failed','cancelled','blocked','superseded'].includes(op.status))break;await sleep(10000);}
  log('model_finished',{status:op?.status,error_code:op?.error_code,result:op?.result});
  const reps=await api(`/projects/${projectId}/representations`);const rep=reps.representations.find(r=>r.id===op?.result?.representation_id);
  log('representation',rep?{id:rep.id,provider_model:rep.provider_model,provider_task_id:rep.provider_task_id,readiness:rep.readiness,bounds:rep.bounds,textures:rep.texture_artifact_ids?.length,has_url:!!rep.url}:{missing:true});
  evidence.steps.push({step:'model_generate',operation:op,representation:rep?{...rep,url:undefined}:null,budget:reps.capability.budget});
 }
 evidence.project_id=projectId;
}
if(scenario==='hero-download'){
 // Download the blockout capture and the derived hero image for one location as evidence.
 const [projectId,entityId,dir]=[process.argv[4],process.argv[5],process.argv[6]??process.env.TEMP];
 const stage=await api(`/projects/${projectId}/locations/${entityId}/stage`);const hero=stage.heroes[0];if(!hero?.url)throw new Error('no hero');
 const heroBytes=Buffer.from(await(await fetch(hero.url)).arrayBuffer());await writeFile(`${dir}/hero-${hero.id}.png`,heroBytes);
 const plan=stage.plans.find(p=>p.input?.kind==='hero');
 log('hero_downloaded',{hero_id:hero.id,bytes:heroBytes.length,size:`${hero.width}x${hero.height}`,selected:hero.selected,blockout_revision:stage.blockout?.revision_id,recipe_rooms:stage.blockout?.recipe?.rooms?.length,recipe_landmarks:stage.blockout?.recipe?.landmarks?.length,plan_estimate:plan?.pricing_evidence?.reserve_recommended_usd,operations:stage.operations.map(o=>({type:o.operation_type,status:o.status,error:o.error_code}))});
 if(!hero.selected){const selected=await api(`/projects/${projectId}/references/${hero.id}/select`,'POST',{expected_revision_id:hero.revision_id});log('hero_selected',selected);}
 evidence.steps.push({step:'location_hero',stage:{...stage,heroes:stage.heroes.map(h=>({...h,url:undefined}))}});evidence.project_id=projectId;
}
if(scenario==='stage-event'){
 // Stage 4: Astra performs one event on the location blockout inside a production.
 const projectId=process.argv[4],titlePattern=new RegExp(process.argv[5]??'.', 'i');
 const project=(await api('/projects')).projects.find(p=>p.id===projectId);if(!project)throw new Error('project not found');
 let productions=(await api(`/projects/${projectId}/productions`)).productions;
 if(!productions.length){await api(`/projects/${projectId}/productions`,'POST',{name:'Verification film',output_mode:'video'});productions=(await api(`/projects/${projectId}/productions`)).productions;}
 const production=productions[0];log('production',{id:production.id,name:production.name});
 const bible=await api(`/projects/${projectId}/bible`);const event=(bible.events??[]).find(e=>titlePattern.test(e.title));if(!event)throw new Error('event not found');
 const packet=await api(`/productions/${production.id}/staging/events/${event.id}/packet`);log('event_packet',{event:event.title,readiness:packet.readiness,anchors:packet.anchors.map(a=>a.key),dialogue:packet.dialogues.length});
 if(packet.readiness.blocked)throw new Error('event not stageable: '+packet.readiness.location);
 const staging=await api(`/productions/${production.id}/staging`);
 const started=await api(`/productions/${production.id}/staging/propose`,'POST',{event_id:event.id,expected_scene_revision_id:staging.scene?.revision_id??null,guidance:process.argv[6]??'',max_cost_usd:Number(capArg)});
 log('staging_started',{operation_id:started.operation.id});
 const begun=Date.now();let plan,lastStatus='';while(Date.now()-begun<10*60_000){const {plans}=await api(`/productions/${production.id}/staging/plans`);plan=plans.find(p=>p.id===started.operation.id);if(plan&&plan.status!==lastStatus){lastStatus=plan.status;log('staging_status',{status:plan.status,observation:plan.result?.observation?.status});}if(plan&&!['queued','running','validating'].includes(plan.status))break;await sleep(5000);}
 log('staging_finished',{status:plan?.status,error:plan?.error_code,cost:plan?.estimated_cost_usd,summary:plan?.result?.summary,camera:plan?.result?.camera,placements:plan?.result?.placements,readiness:plan?.result?.readiness,open_questions:plan?.result?.open_questions,ops:plan?.result?.ops,observation:plan?.result?.observation});
 for(const [label,url] of [['observation',plan?.observation_url],['final-frame',plan?.final_frame_url]]){if(!url)continue;const bytes=Buffer.from(await(await fetch(url)).arrayBuffer());const out=`${process.env.TEMP}/mw2-staging-${label}-${plan.id}.png`;await writeFile(out,bytes);log(`${label}_downloaded`,{bytes:bytes.length,path:out});}
 const after=await api(`/productions/${production.id}/staging`);log('scene_after',{revision:after.scene?.revision_id,nodes:after.scene?.state.nodes.map(n=>`${n.semantic_role}:${n.name}:${n.geometry.kind}`),camera:after.scene?.state.camera});
 evidence.steps.push({step:'stage_event',plan,scene:after.scene});evidence.project_id=projectId;
}
if(scenario==='trial-readonly'){
 // Read-only: the verification account's trial state and its (lack of) promoter access.
 log('trial_state',await api('/account/trial'));
 try{await api('/promotions/links');log('promotions_access','allowed');}catch(e){log('promotions_access',{refused:String(e.message).includes('promotions_permission_required')});}
}
if(scenario==='cover'){
 // Story cover drawn from the approved Bible (gpt-image-2), then shown on the shelf.
 const projectId=process.argv[4];const state=await api(`/projects/${projectId}/cover`);log('cover_state',{current:state.cover?.id??null,blocker:state.plan.blocker,estimate:state.plan.estimate,prompt_preview:state.plan.prompt?.slice(0,400)});
 if(state.plan.blocker)throw new Error('cover blocked: '+state.plan.blocker);
 const started=await api(`/projects/${projectId}/cover/generate`,'POST',{quality:process.argv[5]??'medium',max_cost_usd:Number(capArg),expected_approval_id:state.plan.approval_id});log('cover_started',{operation_id:started.operation.id,estimate:started.estimate});
 const begun=Date.now();let op;while(Date.now()-begun<10*60_000){const next=await api(`/projects/${projectId}/cover`);op=next.operations.find(o=>o.id===started.operation.id);if(op&&!['queued','running'].includes(op.status))break;await sleep(5000);}
 const after=await api(`/projects/${projectId}/cover`);log('cover_finished',{status:op?.status,error:op?.error_code,cost:op?.estimated_cost_usd,cover:after.cover&&{id:after.cover.id,source:after.cover.source,width:after.cover.width,height:after.cover.height}});
 if(after.cover?.url){const bytes=Buffer.from(await(await fetch(after.cover.url)).arrayBuffer());const out=`${process.env.TEMP}/mw2-cover-${after.cover.id}.png`;await writeFile(out,bytes);log('cover_downloaded',{bytes:bytes.length,path:out});}
 const shelf=(await api('/projects')).projects.find(p=>p.id===projectId);log('shelf_projection',{cover_url_present:!!shelf?.cover_url});
 evidence.steps.push({step:'cover',operation:op,cover:after.cover});evidence.project_id=projectId;
}
if(scenario==='comic-page'){
 // Stage 6: one comic page from the captured moment plus the selected identity plate (static branch, no animation).
 const projectId=process.argv[4];const production=(await api(`/projects/${projectId}/productions`)).productions[0];if(!production)throw new Error('no production');
 const staging=await api(`/productions/${production.id}/staging`);const entries=staging.storyboard?.state.entries??[];if(!entries.length)throw new Error('no storyboard entries');
 const refs=await api(`/projects/${projectId}/references`);const plate=refs.references.find(r=>r.selected&&r.kind==='root');
 const plan=await api(`/productions/${production.id}/comic/plans`,'POST',{expected_storyboard_revision_id:staging.storyboard.revision_id,entry_ids:[entries[0].id],reference_ids:plate?[plate.id]:[],direction:'ltr',size:'1024x1536',quality:process.argv[5]??'low',creative_brief:'Single-panel page: Nara has just stepped through the north door of the abandoned greenhouse in 2044 and stops, seeing the empty tin box between the exposed roots of the central orange tree. Late dust light through broken southern panes. Quiet discovery.',max_cost_usd:Number(capArg)});
 log('comic_plan',{plan_id:plan.plan.id,inputs:plan.plan.input_manifest.map(i=>`${i.kind}:${i.label}`),estimate:plan.plan.pricing_evidence.reserve_recommended_usd});
 const approved=await api(`/productions/${production.id}/comic/plans/${plan.plan.id}/approve`,'POST',{expected_revision_id:plan.plan.revision_id,approve_spend:true});
 log('comic_started',{operation_id:approved.operation.id});
 const begun=Date.now();let op;while(Date.now()-begun<15*60_000){const comic=await api(`/productions/${production.id}/comic`);op=(comic.operations??[]).find(o=>o.id===approved.operation.id);if(op&&['succeeded','failed','cancelled','blocked','superseded'].includes(op.status))break;await sleep(6000);}
 log('comic_finished',{status:op?.status,error:op?.error_code,result:op?.result});
 const comic=await api(`/productions/${production.id}/comic`);const page=(comic.pages??[]).find(p=>p.id===op?.result?.page_id)??(comic.pages??[])[0];
 if(page?.url){const bytes=Buffer.from(await(await fetch(page.url)).arrayBuffer());const out=`${process.argv[6]??process.env.TEMP}/comic-page-${page.id}.png`;await writeFile(out,bytes);log('comic_page_downloaded',{page_id:page.id,bytes:bytes.length,path:out});}
 else log('comic_page_missing',{pages:(comic.pages??[]).length,keys:Object.keys(comic)});
 evidence.steps.push({step:'comic_page',plan:plan.plan,operation:op,page:page?{...page,url:undefined}:null});evidence.project_id=projectId;
}
if(scenario==='animatic'){
 // Stage 7 (motion): explicit camera push-in from the saved moment, rendered by the local Chromium/ffmpeg render worker. No provider spend.
 const projectId=process.argv[4];const production=(await api(`/projects/${projectId}/productions`)).productions[0];if(!production)throw new Error('no production');
 const staging=await api(`/productions/${production.id}/staging`);const entry=staging.storyboard?.state.entries[0];if(!entry)throw new Error('no storyboard entry');
 const moment=staging.moments.find(m=>m.revision_id===entry.moment_revision_id);const cam=moment.scene_state.camera;
 const motion=await api(`/productions/${production.id}/motion`);log('motion_capabilities',{renderer_configured:motion.renderer_configured,capabilities:motion.capabilities});
 const forward=[0,0,-1];const end=[cam.position[0]+forward[0]*1.2,cam.position[1]-0.1,cam.position[2]+forward[2]*1.2];
 const plan={schema_version:'1.0',evaluator_version:'msr-motion-1.0.0',storyboard_revision_id:staging.storyboard.revision_id,tracks:[{id:randomUUID(),entry_id:entry.id,target:'camera',instance_id:null,interpolation:'smoothstep',keys:[{tick:0,position:cam.position,quaternion:cam.quaternion},{tick:entry.duration_ticks,position:end,quaternion:cam.quaternion}]}]};
 const saved=await api(`/productions/${production.id}/motion`,'PUT',{expected_revision_id:motion.plan?.revision_id??null,plan});log('motion_saved',{revision:saved.plan.revision_id});
 const started=await api(`/productions/${production.id}/animatics`,'POST',{motion_revision_id:saved.plan.revision_id,expected_storyboard_revision_id:staging.storyboard.revision_id,approve_motion:true});
 log('animatic_started',{operation_id:started.operation.id});
 const begun=Date.now();let op;while(Date.now()-begun<15*60_000){const m=await api(`/productions/${production.id}/motion`);op=m.operations.find(o=>o.id===started.operation.id);if(op&&['succeeded','failed','cancelled','blocked','superseded'].includes(op.status))break;await sleep(5000);}
 const final=await api(`/productions/${production.id}/motion`);const artifact=final.artifacts[0];
 log('animatic_finished',{status:op?.status,error:op?.error_code,checkpoint:op?.checkpoint,artifact:artifact?{id:artifact.id,metadata:artifact.metadata,has_url:!!artifact.url}:null});
 if(artifact?.url){const bytes=Buffer.from(await(await fetch(artifact.url)).arrayBuffer());const out=`${process.argv[5]??process.env.TEMP}/animatic-${artifact.id}.mp4`;await writeFile(out,bytes);log('animatic_downloaded',{bytes:bytes.length,path:out});}
 evidence.steps.push({step:'animatic',operation:op,artifact:artifact?{...artifact,url:undefined}:null});evidence.project_id=projectId;
}
if(scenario==='extend-entry'){
 // Storyboard edit: hold the first entry for N seconds (the video model's live minimum is 4 s). Cues are kept; the animatic is re-rendered separately.
 const projectId=process.argv[4],seconds=Number(process.argv[5]??4);const production=(await api(`/projects/${projectId}/productions`)).productions[0];if(!production)throw new Error('no production');
 const staging=await api(`/productions/${production.id}/staging`);const board=staging.storyboard;if(!board?.state.entries.length)throw new Error('no storyboard entry');
 const entries=board.state.entries.map((entry,index)=>index===0?{...entry,duration_ticks:seconds*24000}:entry);
 const saved=await api(`/productions/${production.id}/storyboard`,'PUT',{expected_revision_id:board.revision_id,storyboard:{...board.state,entries}});
 log('storyboard_extended',{revision:saved.storyboard.revision_id,first_entry_seconds:entries[0].duration_ticks/24000,timing_duration_s:saved.timing.duration_ticks/24000});evidence.steps.push({step:'extend_entry',storyboard:saved.storyboard});evidence.project_id=projectId;
}
if(scenario==='video-plan'){
 // Stage 7 (video): bind every expected appearance across the complete 3 s master and prepare clean segment files. No provider spend.
 const projectId=process.argv[4];const production=(await api(`/projects/${projectId}/productions`)).productions[0];if(!production)throw new Error('no production');
 const state=await api(`/productions/${production.id}/video-plans`);const master=state.masters[0];if(!master||!state.storyboard)throw new Error('master animatic or storyboard missing');
 const bible=await api(`/projects/${projectId}/bible`);const refs=(await api(`/projects/${projectId}/references`)).references.filter(r=>r.selected);
 const coverage=[],span={start_tick:0,end_tick:master.metadata.duration_ticks};
 for(const ref of refs){const entity=(bible.entities??[]).find(e=>e.id===ref.entity_id);if(!entity)continue;coverage.push({entity_id:entity.id,entity_revision_id:entity.revision_id,reference_id:ref.id,reference_revision_id:ref.revision_id,...span,visibility:'visible',person:entity.entity_kind==='cast'?'yes':'no',note:entity.entity_kind==='cast'?'Nara is in frame for the whole interval, having just stepped through the north door; 2044 adult appearance.':entity.entity_kind==='location'?'The ruined greenhouse interior is the setting for the whole interval.':'Empty tin box lying open between the exposed roots of the central orange tree for the whole interval.'});}
 // Props staged as placeholders but carried on Nara's person: off-camera context at this framing, not a claim of absence from the story.
 for(const name of ['brass key','blue ribbon']){const entity=(bible.entities??[]).find(e=>e.entity_kind==='prop'&&e.display_name===name);if(entity&&!coverage.some(c=>c.entity_id===entity.id))coverage.push({entity_id:entity.id,entity_revision_id:entity.revision_id,reference_id:null,reference_revision_id:null,...span,visibility:'offscreen',person:'no',note:`${name} is on Nara's person (key on its ribbon) and not distinctly visible at this framing.`});}
 log('coverage',coverage.map(c=>({entity:(bible.entities??[]).find(e=>e.id===c.entity_id)?.display_name,reference:refs.find(r=>r.id===c.reference_id)?.kind,person:c.person})));
 const created=await api(`/productions/${production.id}/video-plans`,'POST',{master_artifact_id:master.id,master_artifact_revision_id:master.revision_id,expected_storyboard_revision_id:state.storyboard.revision_id,segment_seconds:Number(process.argv[5]??master.metadata.duration_ticks/24000),narrative_direction:'Quiet discovery. Nara has just stepped through the north door of the abandoned greenhouse in 2044 and stops as she sees the empty tin box between the exposed roots of the central orange tree. The camera pushes in slowly, matching the animatic. Late dust light through broken southern panes; no one speaks.',coverage_reviewed:true,coverage_review_note:`Reviewed the complete ${master.metadata.duration_ticks/24000} s master: Nara is present from the first frame, no entrances or exits, no state change, no spoken lines. The greenhouse interior is the only setting; the empty tin box lies between the roots; key and ribbon stay on Nara's person.`,coverage});
 log('video_plan_created',{plan_id:created.plan.id,operation_id:created.operation.id,segments:created.plan.manifest.segments.map(s=>({index:s.index,route:s.route,model:s.model,readiness:s.readiness_issues,sent:s.input_mapping?.sent.map(x=>`${x.input}→${x.field}`),not_sent:s.input_mapping?.not_sent.map(x=>`${x.input}:${x.reason}`)}))});
 const begun=Date.now();let op;while(Date.now()-begun<10*60_000){const next=await api(`/productions/${production.id}/video-plans`);op=next.operations.find(o=>o.id===created.operation.id);if(op&&!['queued','running'].includes(op.status))break;await sleep(4000);}
 const after=await api(`/productions/${production.id}/video-plans`);log('segments_prepared',{status:op?.status,error:op?.error_code,result:op?.result,segments:after.segments.map(s=>({id:s.id,index:s.segment_index,duration_s:s.manifest.duration_ticks/24000,readiness:s.readiness_issues,has_url:!!s.url}))});
 evidence.steps.push({step:'video_plan',plan:created.plan,operation:op,segments:after.segments.map(s=>({...s,url:undefined}))});evidence.project_id=projectId;
}
if(scenario==='video-generate'){
 // Stage 7 (video): ONE sequential clip from the first segment on the owner-chosen bytedance/seedance-2.0-fast (lowest resolution, small explicit allowance). Real provider call; outcome recorded as-is.
 const projectId=process.argv[4],dir=process.argv[5]??process.env.TEMP;const production=(await api(`/projects/${projectId}/productions`)).productions[0];if(!production)throw new Error('no production');
 const state=await api(`/productions/${production.id}/video-plans`);const segment=state.segments.find(s=>s.segment_index===0&&s.readiness_issues.length===0&&s.manifest.route==='seedance');if(!segment)throw new Error('no ready first segment');
 const budget=state.capabilities.budget;log('allowance_before',{authorized:budget.authorized_usd,spent:budget.spent_usd,held:budget.held_usd,model:state.capabilities.seedance.exact_slug,version:state.capabilities.seedance.version});
 const mapping=segment.manifest.input_mapping;
 const started=await api(`/productions/${production.id}/video-segments/${segment.id}/dispatch`,'POST',{expected_segment_revision_id:segment.revision_id,max_cost_usd:Number(capArg),resolution:'480p',acknowledged_unsent_inputs:mapping.not_sent.map(x=>x.input)});
 log('video_generation_started',{operation_id:started.operation.id,model:started.model,estimate_usd:started.estimate_usd,usd_per_output_second:started.usd_per_output_second,inputs_sent:started.inputs_sent?.map(x=>`${x.input}→${x.field}`),inputs_not_sent:started.inputs_not_sent?.map(x=>`${x.input}:${x.reason}`),already_dispatched:started.already_dispatched??false});
 const begun=Date.now();let op,lastStatus='';while(Date.now()-begun<30*60_000){const next=await api(`/productions/${production.id}/video-plans`);op=next.operations.find(o=>o.id===started.operation.id);const call=op?.provider_calls?.[0];const status=`${op?.status}:${call?.status}:${call?.prediction?.status??''}`;if(status!==lastStatus){log('video_generation_progress',{status,prediction_id:call?.provider_response_id});lastStatus=status;}if(op&&!['queued','running'].includes(op.status))break;await sleep(6000);}
 const after=await api(`/productions/${production.id}/video-plans`);const call=op?.provider_calls?.[0];
 log('video_generation_finished',{status:op?.status,error:op?.error_code,result:op?.result,provider_call:call&&{stage:call.stage,status:call.status,prediction_id:call.provider_response_id,estimated_cost_usd:call.estimated_cost_usd,actual_cost_usd:call.actual_cost_usd,pricing_evidence:call.pricing_evidence,rejection:call.rejection,prediction:call.prediction&&{status:call.prediction.status,version:call.prediction.version,metrics:call.prediction.metrics,error:call.prediction.error}}});
 const output=after.outputs.find(o=>o.id===op?.result?.output_id);
 if(output){log('clip_record',{id:output.id,mode:output.mode,width:output.metadata?.width,height:output.metadata?.height,duration_s:Number(output.metadata?.duration_ticks)/24000,has_audio:output.metadata?.has_audio,video_codec:output.metadata?.video_codec,audio_codec:output.metadata?.audio_codec,content_hash:output.content_hash,byte_length:output.byte_length,validation:output.validation,inputs_sent:output.provenance?.inputs_sent,inputs_not_sent:output.provenance?.inputs_not_sent,review:output.review});
  if(output.url){const bytes=Buffer.from(await(await fetch(output.url)).arrayBuffer());const out=`${dir}/seedance-clip-${output.id}.mp4`;await writeFile(out,bytes);log('clip_downloaded',{bytes:bytes.length,path:out,content_hash_matches:(await import('node:crypto')).createHash('sha256').update(bytes).digest('hex')===output.content_hash});}}
 log('allowance_after',after.capabilities.budget);
 evidence.steps.push({step:'video_generate',operation:op,output:output?{...output,url:undefined}:null,budget_after:after.capabilities.budget});evidence.project_id=projectId;
}
if(scenario==='meshy-probe'){
 // Read-only Meshy account probe (balance); no paid task is created.
 const reps=await api(`/projects/${process.argv[4]}/representations`);log('meshy_capability',reps.capability);evidence.steps.push({step:'meshy_capability',capability:reps.capability});evidence.project_id=process.argv[4];
}
if(scenario==='incremental'){
 // Re-read only the sources of an existing project that no completed reading has covered yet.
 const projectId=process.argv[4];const project=(await api('/projects')).projects.find(p=>p.id===projectId);if(!project)throw new Error('project not found');
 const sources=(await api(`/projects/${project.id}/sources`)).sources;
 const probe=await api(`/projects/${project.id}/analysis-plan`,'POST',{source_ids:sources.map(s=>s.id),expected_project_revision_id:project.revision_id,max_cost_usd:Number(capArg),model:(await api('/capabilities')).knowledge.model});
 const pending=sources.filter(s=>!probe.already_analyzed_source_ids.includes(s.id));log('pending_sources',{titles:pending.map(s=>s.title)});
 if(!pending.length)throw new Error('nothing new to read');
 const op=await readAndAnalyze(project,pending.map(s=>s.id),capArg);evidence.steps.push({step:'incremental_reading',operation:op});
 const bible=await api(`/projects/${project.id}/bible`);log('bible_after_incremental',summarize(bible));evidence.steps.push({step:'bible_after_incremental',summary:summarize(bible)});
 evidence.project_id=project.id;
}
evidence.finished_at=new Date().toISOString();
const out=`C:/Users/Nikoles/AppData/Local/Temp/mw2-live-${scenario}-${Date.now()}.json`;await writeFile(out,JSON.stringify(evidence,null,2));log('evidence_written',{path:out,project_id:evidence.project_id});
