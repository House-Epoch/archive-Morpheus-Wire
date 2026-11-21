import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {emptyDossier,sectionRegistry,validateKnowledgeSectionV4,type KnowledgeIdentityEmitV4,type KnowledgeSectionEmitV4} from '@morpheus-wire/contracts';
import {createMutationService,DomainError} from './core.js';
import {registerKnowledgeRoutes} from './knowledge.js';
import {prepareKnowledgeV3,knowledgeHash} from './knowledge-v3-plan.js';
import {prepareStoryUnderstanding} from './story-understanding-plan.js';
import {StoryUnderstandingRunner,mergeDossier,loadExistingCanon} from './story-understanding.js';
import {bibleApprovalStatus,repinEvidence} from './bible.js';
// Isolated embedded PostgreSQL. No storage, no provider dispatch, no application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()}),user=randomUUID();let owner:string;const originalKey=process.env.OPENAI_API_KEY;
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
const TEXT='INT. ORCHARD - DUSK\n\nMara Quill walks the glass orchard. Her grey coat is torn at the sleeve.\n\nMARA\nExact words.\n';
beforeAll(async()=>{process.env.OPENAI_API_KEY='unused-embedded-no-provider-dispatch';await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));await embedded.query('insert into auth.users values($1)',[user]);owner=(await one("insert into accounts(user_id,display_name) values($1,'Embedded story owner') returning id",[user])).id;await embedded.query("insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note) values($1,100,'Embedded test only')",[owner]);app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));registerKnowledgeRoutes(app,{db,actor:()=>user,account:async()=>({id:owner,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{if(originalKey===undefined)delete process.env.OPENAI_API_KEY;else process.env.OPENAI_API_KEY=originalKey;await app.close();await embedded.close();});
async function fixture(text=TEXT){const project=await one("insert into projects(account_id,name) values($1,'Embedded story') returning *",[owner]),source=await one("insert into sources(account_id,project_id,title,authored_text,content_hash) values($1,$2,'Unit pages',$3,repeat('a',64)) returning *",[owner,project.id,text]);return {project,source,input:{source_ids:[source.id],expected_project_revision_id:project.revision_id,model:'gpt-5.4',max_cost_usd:4.5}};}
async function post(projectId:string,path:string,input:object,key=randomUUID()){return app.inject({method:'POST',url:`/projects/${projectId}/${path}`,headers:{'idempotency-key':key},payload:input});}
async function queued(f:Awaited<ReturnType<typeof fixture>>){const plan=(await post(f.project.id,'analysis-plan',f.input)).json(),response=await post(f.project.id,'analyze',{...f.input,expected_manifest_hash:plan.manifest_hash});expect(response.statusCode,response.body).toBe(200);return {plan,op:response.json().operation.id as string,run:response.json().knowledge_run_id as string};}
function runner(f:Awaited<ReturnType<typeof fixture>>,op:string,run:string){return new StoryUnderstandingRunner({db,accountId:owner,operationId:op,model:'gpt-5.4',maxCost:4.5,fence:async()=>{}},{id:randomUUID(),account_id:owner,operation_id:op,lease_token:randomUUID()},{project_id:f.project.id,knowledge_run_id:run,actor_user_id:user,source_refs:[{id:f.source.id,revision_id:f.source.revision_id}]},()=>{});}
const anchor=(quote:string)=>[{anchor_id:'c0001',quote}];
function mara(existing:string|null=null):KnowledgeIdentityEmitV4['entities'][number]{const dossier=emptyDossier('cast');if(dossier.kind!=='cast')throw new Error('unreachable');return {key:'mara',entity_kind:'cast',identity_status:'established',display_name:'Mara Quill',aliases:[],summary:'Walks the orchard.',appearance:'',psychology:'',voice:'',evidence:anchor('Mara Quill'),existing_entity_id:existing,binding_reason:existing?'Same person as the committed identity.':'',dossier:{...dossier,core_identity:{...dossier.core_identity,physical_baseline:'grey coat'},age_branches:[{key:'adult',label:'Adult',life_stage:'adult',approximate_age:'',appearance:'grey coat',evidence:anchor('grey coat')}],appearance_states:[{key:'torn_sleeve',label:'Torn sleeve',age_branch_key:'adult',description:'coat torn at the sleeve',trigger:'',evidence:anchor('torn at the sleeve')}]}};}
function orchard():KnowledgeIdentityEmitV4['entities'][number]{const dossier=emptyDossier('location');if(dossier.kind!=='location')throw new Error('unreachable');return {key:'orchard',entity_kind:'location',identity_status:'established',display_name:'Glass orchard',aliases:[],summary:'',appearance:'',psychology:'',voice:'',evidence:anchor('glass orchard'),existing_entity_id:null,binding_reason:'',dossier:{...dossier,identity:{...dossier.identity,setting_kind:'exterior'},spatial_structure:{...dossier.spatial_structure,areas:[{key:'rows',label:'Orchard rows',description:''}]}}};}
function section(sectionIds:string[]):KnowledgeSectionEmitV4{return {events:[{key:'e1',title:'Mara walks the orchard',description:'Her sleeve is torn.',participant_keys:['mara'],location_key:'orchard',time_description:'dusk',time_certainty:'established',evidence:anchor('Mara Quill walks the glass orchard.'),section_ids:sectionIds,state_changes:[{entity_key:'mara',aspect:'appearance_state',from_state_key:null,to_state_key:'torn_sleeve',description:'The coat is torn at the sleeve.'}]}],claims:[{entity_key:'mara',predicate:'coat',value:'grey, torn at the sleeve',certainty:'established',evidence:anchor('Her grey coat is torn at the sleeve.'),applies_to_event_keys:['e1'],time_description:'dusk'}],relationships:[],conflicts:[],coverage:sectionIds.map(id=>({section_id:id,event_keys:['e1'],classification:'story' as const,reason:'Scene.'}))};}

describe('story understanding runner and Bible authority',()=>{
 it('plans version 4 with notebook iterations, initial mode and no prior canon',async()=>{
  const f=await fixture(),{plan}=await queued(f);
  expect(plan.contract_version).toBe('4');expect(plan.mode).toBe('initial');expect(plan.existing_identities).toBe(0);expect(plan.notebook.iterations_max).toBe(2);
  const base=prepareKnowledgeV3([f.source as any]);expect(plan.plan.normal_calls).toBe(base.plan.normal_calls+2);
  expect(plan.manifest_hash).toBe(knowledgeHash(prepareStoryUnderstanding(base,[],0)));
  expect((await one('select mode,contract_version from knowledge_runs where operation_id=$1',[plan&&(await one('select id from operations where project_id=$1',[f.project.id])).id])).mode).toBe('initial');
 });
 it('commits typed dossiers and state changes, then binds an incremental run to the existing identity without duplicating it',async()=>{
  const f=await fixture(),first=await queued(f),r=runner(f,first.op,first.run);await(r as any).prepareManifest([f.source]);
  const manifest=(r as any).manifestV4,chunk=manifest.chunks[0];
  const map=await r.commitCanonV4({entities:[mara(),orchard()]},[{chunk,emit:section(chunk.section_ids)}],manifest);
  expect(Object.keys(map.entities)).toEqual(['mara','orchard']);expect(map.bound_existing).toEqual([]);
  const stored=await one('select dossier,canon_origin,identity_status from entities where id=$1',[map.entities.mara]);
  expect(stored.canon_origin).toBe('analysis');expect(stored.dossier.kind).toBe('cast');expect(stored.dossier.appearance_states[0].key).toBe('torn_sleeve');
  expect(stored.dossier.appearance_states[0].evidence[0].source_id).toBe(f.source.id);
  const event=await one('select state_changes,sequence_index from events where id=$1',[map.events[`${chunk.id}.e1`]]);
  expect(event.state_changes[0].entity_id).toBe(map.entities.mara);expect(event.state_changes[0].to_state_key).toBe('torn_sleeve');expect(event.sequence_index).toBe(0);
  // Same run again is a no-op replay from the checkpoint.
  expect((await r.commitCanonV4({entities:[mara(),orchard()]},[{chunk,emit:section(chunk.section_ids)}],manifest)).entities.mara).toBe(map.entities.mara);
  await embedded.query("update operations set status='succeeded' where id=$1",[first.op]);await embedded.query("update knowledge_runs set status='completed' where id=$1",[first.run]);
  // A second source in the same story: the plan turns incremental and refuses to re-read the analyzed source.
  const again=(await post(f.project.id,'analysis-plan',f.input)).json();expect(again.eligibility.reason).toBe('source_already_analyzed');
  const second=await one("insert into sources(account_id,project_id,title,authored_text,content_hash) values($1,$2,'Later pages','INT. ORCHARD - NIGHT\n\nMara Quill returns. The coat is mended now.\n',repeat('b',64)) returning *",[owner,f.project.id]);
  const plan2=(await post(f.project.id,'analysis-plan',{...f.input,source_ids:[second.id]})).json();expect(plan2.mode).toBe('incremental');expect(plan2.existing_identities).toBe(2);expect(plan2.eligibility.allowed).toBe(true);
  const approve=await post(f.project.id,'analyze',{...f.input,source_ids:[second.id],expected_manifest_hash:plan2.manifest_hash});expect(approve.statusCode,approve.body).toBe(200);
  const r2=new StoryUnderstandingRunner({db,accountId:owner,operationId:approve.json().operation.id,model:'gpt-5.4',maxCost:4.5,fence:async()=>{}},{id:randomUUID(),account_id:owner,operation_id:approve.json().operation.id,lease_token:randomUUID()},{project_id:f.project.id,knowledge_run_id:approve.json().knowledge_run_id,actor_user_id:user,source_refs:[{id:second.id,revision_id:second.revision_id}]},()=>{});
  await(r2 as any).prepareManifest([second]);const m2=(r2 as any).manifestV4,c2=m2.chunks[0];
  expect(m2.mode).toBe('incremental');expect(m2.existing_canon.map((e:any)=>e.tag).sort()).toEqual(['mara','orchard']);
  const bound=mara(map.entities.mara);if(bound.dossier.kind!=='cast')throw new Error('unreachable');
  bound.evidence=[{anchor_id:'c0001',quote:'Mara Quill returns.'}];bound.dossier.age_branches=[];bound.dossier.appearance_states=[{key:'mended_coat',label:'Mended coat',age_branch_key:null,description:'coat mended',trigger:'',evidence:[{anchor_id:'c0001',quote:'The coat is mended now.'}]}];bound.summary='';
  // The new event happens at the orchard committed by the first reading, which this run does not re-emit.
  const emit2:KnowledgeSectionEmitV4={events:[{key:'e1',title:'Mara returns',description:'',participant_keys:['mara'],location_key:'orchard',time_description:'night',time_certainty:'established',evidence:[{anchor_id:'c0001',quote:'Mara Quill returns.'}],section_ids:c2.section_ids,state_changes:[{entity_key:'mara',aspect:'appearance_state',from_state_key:'torn_sleeve',to_state_key:'mended_coat',description:'The coat is mended.'}]}],claims:[],relationships:[],conflicts:[],coverage:c2.section_ids.map((id:string)=>({section_id:id,event_keys:['e1'],classification:'story' as const,reason:'Scene.'}))};
  expect(validateKnowledgeSectionV4(emit2,sectionRegistry({entities:[bound]}),[c2],c2.section_ids)).toContain('unresolved_location');
  expect(validateKnowledgeSectionV4(emit2,sectionRegistry({entities:[bound]},m2.existing_canon),[c2],c2.section_ids)).toEqual([]);
  const map2=await r2.commitCanonV4({entities:[bound]},[{chunk:c2,emit:emit2}],m2);
  expect(map2.entities.mara).toBe(map.entities.mara);expect(map2.entities.orchard).toBe(map.entities.orchard);expect(map2.bound_existing).toEqual([map.entities.mara]);
  expect((await one('select location_entity_id from events where id=$1',[map2.events[`${c2.id}.e1`]])).location_entity_id).toBe(map.entities.orchard);
  const merged=await one('select dossier,summary,canon_origin,revision_id from entities where id=$1',[map.entities.mara]);
  expect(merged.summary).toBe('Walks the orchard.');expect(merged.canon_origin).toBe('incremental_analysis');
  expect(merged.dossier.appearance_states.map((s:any)=>s.key).sort()).toEqual(['mended_coat','torn_sleeve']);expect(merged.dossier.age_branches).toHaveLength(1);
  expect((await one('select count(*)::int n from entities where project_id=$1',[f.project.id])).n).toBe(2);
  expect((await one('select sequence_index from events where id=$1',[map2.events[`${c2.id}.e1`]])).sequence_index).toBe(1);
  expect((await one('select count(*)::int n from mw2_private.canon_revisions where record_id=$1',[map.entities.mara])).n).toBe(2);
  expect((await loadExistingCanon(db,owner,f.project.id)).find(e=>e.tag==='mara')?.state_keys.sort()).toEqual(['adult','mended_coat','torn_sleeve']);
 });
 it('re-pins compact proposal anchors to the resolved source evidence already in canon',()=>{
  const prior=mara().dossier;if(prior.kind!=='cast')throw new Error('unreachable');
  const resolved={anchor_id:'c0001',quote:'grey coat',source_id:'s',source_revision_id:'r',source_start:0,source_end:60,quote_occurrences:[10]};
  const pinned={...prior,age_branches:[{...prior.age_branches[0]!,evidence:[resolved]}]};
  const next={...prior,age_branches:[{...prior.age_branches[0]!,appearance:'red coat',evidence:[{anchor_id:'c0001',quote:'grey coat'}]}],appearance_states:[{key:'new_state',label:'New',age_branch_key:'adult',description:'',trigger:'',evidence:[{anchor_id:'c0001',quote:'grey coat'},{anchor_id:'c0001',quote:'unknown quote'}]}]};
  const out=repinEvidence(pinned,next,[]);if(out.kind!=='cast')throw new Error('unreachable');
  expect(out.age_branches[0]!.appearance).toBe('red coat');expect(out.age_branches[0]!.evidence[0]).toEqual(resolved);
  expect(out.appearance_states[0]!.evidence[0]).toEqual(resolved);expect(out.appearance_states[0]!.evidence[1]).toEqual({anchor_id:'c0001',quote:'unknown quote'});
 });
 it('merges dossiers without blanking known facts',()=>{
  const prior=emptyDossier('prop'),next=emptyDossier('prop');if(prior.kind!=='prop'||next.kind!=='prop')throw new Error('unreachable');
  prior.physical.description='Brass lantern';prior.behavior.capability_class='attachable';prior.states=[{key:'lit',label:'Lit',description:'',trigger:'',evidence:[]}];
  next.physical.size='hand-sized';next.states=[{key:'lit',label:'Lit',description:'flame visible',trigger:'',evidence:[]},{key:'dark',label:'Dark',description:'',trigger:'',evidence:[]}];
  const merged=mergeDossier(prior,next);if(merged.kind!=='prop')throw new Error('unreachable');
  expect(merged.physical.description).toBe('Brass lantern');expect(merged.physical.size).toBe('hand-sized');expect(merged.behavior.capability_class).toBe('attachable');
  expect(merged.states.map(s=>s.key)).toEqual(['lit','dark']);expect(merged.states[0]!.description).toBe('flame visible');
 });
 it('persists notebook iterations immutably and exposes only the latest through the Bible read',async()=>{
  const f=await fixture(),{run}=await queued(f);
  for(const iteration of [1,2])await embedded.query("insert into knowledge_notebook_pages(account_id,project_id,knowledge_run_id,iteration,page_key,kind,title,body,links,anchor_ids,content_hash) values($1,$2,$3,$4,'mara','cast','Mara Quill',$5,'[\"chronology\"]','[\"c0001\"]',repeat('f',64))",[owner,f.project.id,run,iteration,`Iteration ${iteration}`]);
  await expect(embedded.query("update knowledge_notebook_pages set body='x' where knowledge_run_id=$1",[run])).rejects.toThrow();
  const bible=(await app.inject(`/projects/${f.project.id}/bible`)).json();
  expect(bible.knowledge_notebook_pages).toHaveLength(1);expect(bible.knowledge_notebook_pages[0].body).toBe('Iteration 2');expect(bible.bible_approval.status).toBe('none');
 });
 it('approves an exact Bible scope, then turns stale after any canon revision and gates references',async()=>{
  const f=await fixture(),{op,run}=await queued(f),r=runner(f,op,run);await(r as any).prepareManifest([f.source]);const manifest=(r as any).manifestV4,chunk=manifest.chunks[0];
  const map=await r.commitCanonV4({entities:[mara(),orchard()]},[{chunk,emit:section(chunk.section_ids)}],manifest);
  await embedded.query("update operations set status='succeeded' where id=$1",[op]);
  let status=await bibleApprovalStatus(db,owner,f.project.id);expect(status.blockers).toEqual(['project_style_required']);
  await embedded.query("insert into project_intents(account_id,project_id,intent,resolved_style_prefix) values($1,$2,'{}','Animated feature.')",[owner,f.project.id]);
  status=await bibleApprovalStatus(db,owner,f.project.id);expect(status.blockers).toEqual([]);expect(status.status).toBe('none');
  expect((await post(f.project.id,'bible/approve',{expected_snapshot_hash:'0'.repeat(64),acknowledged_open_items:status.open_items,note:''})).json().error).toBe('bible_scope_changed');
  expect((await post(f.project.id,'bible/approve',{expected_snapshot_hash:status.snapshot_hash,acknowledged_open_items:status.open_items+1,note:''})).json().error).toBe('open_items_changed');
  const approved=await post(f.project.id,'bible/approve',{expected_snapshot_hash:status.snapshot_hash,acknowledged_open_items:status.open_items,note:'Unit approval'});expect(approved.statusCode,approved.body).toBe(200);
  expect((await bibleApprovalStatus(db,owner,f.project.id)).status).toBe('approved');
  const entity=await one('select revision_id from entities where id=$1',[map.entities.mara]);
  const review=await post(f.project.id,`entities/${map.entities.mara}/review`,{expected_revision_id:entity.revision_id,reason:'Unit correction',display_name:'Mara Quill',identity_status:'established',summary:'Corrected.',appearance:'',psychology:'',voice:'',dossier:{...mara().dossier,appearance_states:[]}});
  expect(review.statusCode,review.body).toBe(200);expect(review.json().record.dossier.appearance_states).toEqual([]);expect(review.json().record.canon_origin).toBe('review');
  expect((await bibleApprovalStatus(db,owner,f.project.id)).status).toBe('stale');
  const plan=await post(f.project.id,'references/plans',{entity_id:map.entities.mara,expected_entity_revision_id:review.json().record.revision_id,kind:'root',branch_label:'root',presentation:'human',description:'Unit',quality:'medium',max_cost_usd:1,parent_reference_id:null});
  expect(plan.json().error).toBe('bible_approval_required');
 });
 it('queues an Astra edit proposal with a reservation and applies it only through an explicit decision',async()=>{
  const f=await fixture(),{op,run}=await queued(f),r=runner(f,op,run);await(r as any).prepareManifest([f.source]);const manifest=(r as any).manifestV4,chunk=manifest.chunks[0];
  const map=await r.commitCanonV4({entities:[mara(),orchard()]},[{chunk,emit:section(chunk.section_ids)}],manifest);
  await embedded.query("update operations set status='succeeded' where id=$1",[op]);
  const entity=await one('select * from entities where id=$1',[map.entities.mara]);
  const key=randomUUID(),request={entity_id:entity.id,expected_entity_revision_id:entity.revision_id,instruction:'Make her coat red instead of grey.',max_cost_usd:0.5};
  const created=await post(f.project.id,'bible/proposals',request,key);expect(created.statusCode,created.body).toBe(200);
  expect((await post(f.project.id,'bible/proposals',request,key)).json().proposal_id).toBe(created.json().proposal_id);
  expect((await post(f.project.id,'bible/proposals',request)).json().error).toBe('proposal_already_pending');
  expect(Number((await one('select held_usd from mw2_private.provider_reservations where operation_id=$1',[created.json().operation.id])).held_usd)).toBe(0.5);
  expect((await one("select kind from mw2_private.jobs where operation_id=$1",[created.json().operation.id])).kind).toBe('bible.propose_edit');
  const proposal=await one('select * from bible_edit_proposals where id=$1',[created.json().proposal_id]);expect(proposal.status).toBe('drafting');
  expect((await post(f.project.id,`bible/proposals/${proposal.id}/apply`,{expected_proposal_revision_id:proposal.revision_id,reason:'Too early'})).json().error).toBe('proposal_not_open');
  // Only the worker may move a proposal to proposed; simulate its committed result without any provider call.
  const base=mara().dossier;if(base.kind!=='cast')throw new Error('unreachable');
  const revised={display_name:'Mara Quill',aliases:[],summary:'Walks the orchard.',appearance:'',psychology:'',voice:'',dossier:{...base,core_identity:{...base.core_identity,physical_baseline:'red coat'}},rationale:'Colour changed as instructed.',caution:'References need regeneration.',unchanged:false};
  await embedded.query("update bible_edit_proposals set status='proposed',proposal=$2,changes='[\"core identity › physical baseline: grey coat → red coat\"]',impact='{\"reference_images\":0}' where id=$1",[proposal.id,JSON.stringify(revised)]);
  const applied=await post(f.project.id,`bible/proposals/${proposal.id}/apply`,{expected_proposal_revision_id:proposal.revision_id,reason:'Approved red coat'});
  expect(applied.statusCode,applied.body).toBe(200);expect(applied.json().entity.dossier.core_identity.physical_baseline).toBe('red coat');expect(applied.json().entity.canon_origin).toBe('edit_proposal');
  expect(applied.json().entity.revision_id).not.toBe(entity.revision_id);
  expect((await one('select status,applied_entity_revision_id from bible_edit_proposals where id=$1',[proposal.id])).applied_entity_revision_id).toBe(applied.json().entity.revision_id);
  expect((await one("select count(*)::int n from canon_reviews where record_id=$1 and record_type='Entity'",[entity.id])).n).toBe(1);
  expect((await one('select count(*)::int n from mw2_private.canon_revisions where record_id=$1',[entity.id])).n).toBe(2);
  expect((await post(f.project.id,`bible/proposals/${proposal.id}/reject`,{expected_proposal_revision_id:proposal.revision_id,reason:'stale'})).json().error).toBe('revision_conflict_or_unavailable');
 });
});
