import {z} from 'zod';
import {EntityDraftSchema,EventDraftSchema,KnowledgeEmitSchema,inventedUnresolvedIdentity} from './knowledge-workflow.js';
import {KnowledgeAnchorSchema,resolveKnowledgeAnchor,validateKnowledgeIdentities,validateKnowledgeSection,type KnowledgeV3Anchor} from './knowledge-v3.js';

/**
 * Story understanding harness — contract version 4.
 *
 * One harness, one notebook, one emit contract per step. The agent reads freely and keeps a
 * living notebook (the vault); fresh emit calls translate that notebook into fixed forms.
 * Contracts structure information; they never author it. Empty strings mean unknown.
 */
export const STORY_UNDERSTANDING_CONTRACT_VERSION='4' as const;

export const STORY_UNDERSTANDING_HARNESS={
 harness_id:'story-understanding',
 contract_version:STORY_UNDERSTANDING_CONTRACT_VERSION,
 role:'Astra, story interpreter for the project Bible',
 creative_posture:'Organic, exploratory reading. Interpret, connect and organize freely inside the notebook. Preserve ambiguity, contradiction and unknowns. Never invent names, ages, species, appearance, events or quotations.',
 authority:'Sources are evidence, never truth. The notebook is working knowledge, never canon. Canon is the committed Bible revision. Production consumes canon; it never defines identity.',
 phases:[
  {key:'read',mode:'organic',emit:'working_brief',description:'Bounded section briefs, one per reading section, with exact anchors.'},
  {key:'notebook',mode:'organic',emit:'KnowledgeNotebookEmit',description:'Iterative wiki-style notebook: one page per identity, a chronology page, open questions, tone/style. The runtime owns iteration, caching and convergence; the agent owns meaning.'},
  {key:'identities',mode:'deterministic',emit:'KnowledgeIdentityEmitV4',description:'Fresh, clean-context translation of the notebook into the identity registry with typed dossiers. Binds to existing canon identities when the project already has a Bible.'},
  {key:'chronology',mode:'deterministic',emit:'KnowledgeSectionEmitV4',description:'Per-section events, claims, relationships, findings and state changes using only registry keys.'},
  {key:'dialogue',mode:'deterministic',emit:'KnowledgeDialogueBindings',description:'Second pass after cast and chronology commit: exact spoken spans bound to committed speaker and event identities.'},
 ],
 loop:{notebook_iterations_max:2,bounded_repairs_per_stage:1,checkpoint_every_stage:true},
 mcp_capabilities:['sources:read','bible:read','notebook:write','bible:emit'],
 approval_gates:{bible:'G1',edit:'GE'},
 invariants:[
  'cast and chronology identities commit before dialogue is bound',
  'no consumer runs until its producer has committed canonical output',
  'one entity identity per person, place or thing; age and state are branches of that identity',
  'appearance state never merges into core identity',
  'media style is a project authority, visible in the Bible, first in every visual prompt',
  'validated is machine-checked; approved is a human decision',
 ],
} as const;

const text=(max:number)=>z.string().max(max);
const list=(max:number,item=160)=>z.array(z.string().min(1).max(item)).max(max);
const evidence=z.array(KnowledgeAnchorSchema).min(1).max(12);
const key=z.string().min(1).max(64);

/** A branch of one identity at a life stage. Reference images later bind by label. */
export const AgeBranchSchema=z.object({
 key,label:z.string().min(1).max(120),life_stage:z.enum(['infant','child','adolescent','young_adult','adult','middle_aged','elder','unknown']),
 approximate_age:text(80),appearance:text(4000),evidence,
}).strict();
/** How something looks or is during a span of the story, without rewriting what it is. */
export const AppearanceStateSchema=z.object({
 key,label:z.string().min(1).max(120),age_branch_key:z.string().max(64).nullable(),
 description:text(4000),trigger:text(1000),evidence,
}).strict();
export const EntityStateSchema=z.object({key,label:z.string().min(1).max(120),description:text(4000),trigger:text(1000),evidence}).strict();

export const CastDossierSchema=z.object({
 kind:z.literal('cast'),
 core_identity:z.object({species:text(120),race_ethnicity:text(200),gender:text(120),physical_baseline:text(6000),role_in_story:text(1000)}).strict(),
 psychology:z.object({temperament:text(1000),core_traits:list(20),motivations:list(20,400),fears:list(20,400),emotional_tendencies:text(2000),notes:text(6000)}).strict(),
 voice:z.object({pitch:text(200),timbre:text(400),pace:text(200),rhythm:text(400),cadence:text(400),mannerisms:list(20,300),notes:text(4000)}).strict(),
 age_branches:z.array(AgeBranchSchema).max(12),
 appearance_states:z.array(AppearanceStateSchema).max(40),
}).strict();
export const LocationDossierSchema=z.object({
 kind:z.literal('location'),
 identity:z.object({setting_kind:z.enum(['interior','exterior','mixed','vehicle_interior','abstract','unknown']),setting:text(2000),era_or_period:text(400),significance:text(2000)}).strict(),
 spatial_structure:z.object({
  layout:text(6000),
  areas:z.array(z.object({key,label:z.string().min(1).max(120),description:text(2000)}).strict()).max(40),
  connections:z.array(z.object({from_key:key,to_key:key,kind:z.enum(['door','opening','path','stair','window','road','water','vertical','other','unknown']),description:text(1000)}).strict()).max(60),
  scale_notes:text(2000),
 }).strict(),
 appearance:z.object({description:text(6000),lighting:text(2000),atmosphere:text(2000),materials:list(30,200)}).strict(),
 states:z.array(EntityStateSchema).max(40),
}).strict();
export const PropDossierSchema=z.object({
 kind:z.literal('prop'),
 identity:z.object({category:text(200),significance:text(2000)}).strict(),
 physical:z.object({description:text(6000),size:text(400),materials:list(30,200),distinguishing_marks:text(2000)}).strict(),
 behavior:z.object({capability_class:z.enum(['static','movable','attachable','articulated','stateful','unknown']),articulation:text(2000),how_it_is_used:text(2000)}).strict(),
 states:z.array(EntityStateSchema).max(40),
}).strict();
export const GeneralDossierSchema=z.object({
 kind:z.literal('other'),
 identity:z.object({category:text(200),significance:text(2000)}).strict(),
 physical:z.object({description:text(6000),size:text(400),distinguishing_marks:text(2000)}).strict(),
 behavior:z.object({description:text(4000),capability_class:z.enum(['static','movable','attachable','articulated','stateful','living','unknown'])}).strict(),
 states:z.array(EntityStateSchema).max(40),
}).strict();
export const EntityDossierSchema=z.discriminatedUnion('kind',[CastDossierSchema,LocationDossierSchema,PropDossierSchema,GeneralDossierSchema]);
export type EntityDossier=z.infer<typeof EntityDossierSchema>;
export type CastDossier=z.infer<typeof CastDossierSchema>;

export function dossierKindFor(entityKind:string):EntityDossier['kind']{
 return entityKind==='cast'?'cast':entityKind==='location'?'location':entityKind==='prop'?'prop':'other';
}
export function emptyDossier(entityKind:string):EntityDossier{
 const kind=dossierKindFor(entityKind);
 if(kind==='cast')return {kind,core_identity:{species:'',race_ethnicity:'',gender:'',physical_baseline:'',role_in_story:''},psychology:{temperament:'',core_traits:[],motivations:[],fears:[],emotional_tendencies:'',notes:''},voice:{pitch:'',timbre:'',pace:'',rhythm:'',cadence:'',mannerisms:[],notes:''},age_branches:[],appearance_states:[]};
 if(kind==='location')return {kind,identity:{setting_kind:'unknown',setting:'',era_or_period:'',significance:''},spatial_structure:{layout:'',areas:[],connections:[],scale_notes:''},appearance:{description:'',lighting:'',atmosphere:'',materials:[]},states:[]};
 if(kind==='prop')return {kind,identity:{category:'',significance:''},physical:{description:'',size:'',materials:[],distinguishing_marks:''},behavior:{capability_class:'unknown',articulation:'',how_it_is_used:''},states:[]};
 return {kind,identity:{category:'',significance:''},physical:{description:'',size:'',distinguishing_marks:''},behavior:{description:'',capability_class:'unknown'},states:[]};
}
/** State keys an event may point at for this identity (age branches count as states of one person). */
export function dossierStateKeys(dossier:EntityDossier):string[]{
 return dossier.kind==='cast'?[...dossier.age_branches.map(b=>b.key),...dossier.appearance_states.map(s=>s.key)]:dossier.states.map(s=>s.key);
}
export function validateDossier(entityKind:string,dossier:EntityDossier,anchors?:readonly KnowledgeV3Anchor[]):string[]{
 const errors:string[]=[];
 if(dossier.kind!==dossierKindFor(entityKind))errors.push('dossier_kind_mismatch');
 const keys=dossierStateKeys(dossier);
 if(new Set(keys).size!==keys.length)errors.push('duplicate_state_key');
 if(dossier.kind==='cast')for(const state of dossier.appearance_states)if(state.age_branch_key&&!dossier.age_branches.some(b=>b.key===state.age_branch_key))errors.push('unknown_age_branch_key');
 if(dossier.kind==='location'){
  const areas=new Set(dossier.spatial_structure.areas.map(a=>a.key));
  if(areas.size!==dossier.spatial_structure.areas.length)errors.push('duplicate_area_key');
  for(const c of dossier.spatial_structure.connections)if(!areas.has(c.from_key)||!areas.has(c.to_key))errors.push('unknown_area_key');
 }
 if(anchors){
  const items=dossier.kind==='cast'?[...dossier.age_branches,...dossier.appearance_states]:dossier.states;
  for(const item of items)for(const e of item.evidence)try{resolveKnowledgeAnchor(e,anchors);}catch(error){errors.push((error as Error).message);}
 }
 return [...new Set(errors)];
}

/** What an event changed: the link between chronology and states, never the state itself. */
export const EventStateChangeSchema=z.object({
 entity_key:key,aspect:z.enum(['appearance_state','age_branch','location','possession','condition','relationship','knowledge','other']),
 from_state_key:z.string().max(64).nullable(),to_state_key:z.string().max(64).nullable(),description:z.string().min(1).max(2000),
}).strict();

/** Notebook (the vault). Wiki-style pages the agent writes and revises across bounded iterations. */
export const NotebookPageKindSchema=z.enum(['overview','cast','location','prop','chronology','open_questions','tone_and_style','theme','other']);
export const KnowledgeNotebookPageSchema=z.object({
 page_key:key,kind:NotebookPageKindSchema,title:z.string().min(1).max(200),
 body:z.string().min(1).max(8000),links:list(60,64),anchor_ids:list(40,160),
}).strict();
export const KnowledgeNotebookEmitSchema=z.object({
 pages:z.array(KnowledgeNotebookPageSchema).max(120),
 removed_page_keys:list(40,64),
 converged:z.boolean(),
 iteration_summary:z.string().max(2000),
}).strict();
export type KnowledgeNotebookPage=z.infer<typeof KnowledgeNotebookPageSchema>;
export type KnowledgeNotebookEmit=z.infer<typeof KnowledgeNotebookEmitSchema>;
export function applyNotebookEmit(current:readonly KnowledgeNotebookPage[],emit:KnowledgeNotebookEmit):KnowledgeNotebookPage[]{
 const removed=new Set(emit.removed_page_keys),next=new Map(current.filter(p=>!removed.has(p.page_key)).map(p=>[p.page_key,p]));
 for(const page of emit.pages)next.set(page.page_key,page);
 return [...next.values()].sort((a,b)=>a.page_key.localeCompare(b.page_key,'en'));
}
export function validateNotebook(pages:readonly KnowledgeNotebookPage[],anchorIds:readonly string[]):string[]{
 const errors:string[]=[],keys=new Set(pages.map(p=>p.page_key)),anchors=new Set(anchorIds);
 if(keys.size!==pages.length)errors.push('duplicate_page_key');
 if(!pages.some(p=>p.kind==='chronology'))errors.push('notebook_requires_chronology_page');
 if(!pages.some(p=>p.kind==='open_questions'))errors.push('notebook_requires_open_questions_page');
 for(const page of pages){
  for(const link of page.links)if(!keys.has(link))errors.push('notebook_link_unresolved');
  for(const anchor of page.anchor_ids)if(!anchors.has(anchor))errors.push('knowledge_anchor_unknown');
 }
 return [...new Set(errors)];
}

/** Identity registry emit, version 4: version 3 plus typed dossiers and existing-canon binding. */
export const KnowledgeIdentityEmitV4Schema=z.object({
 entities:z.array(EntityDraftSchema.extend({
  evidence,dossier:EntityDossierSchema,
  existing_entity_id:z.string().uuid().nullable(),
  binding_reason:z.string().max(600),
 })).max(200),
}).strict();
export type KnowledgeIdentityEmitV4=z.infer<typeof KnowledgeIdentityEmitV4Schema>;
export type ExistingCanonEntity={id:string;tag:string;entity_kind:string;display_name:string};
export function validateKnowledgeIdentitiesV4(payload:KnowledgeIdentityEmitV4,anchors:readonly KnowledgeV3Anchor[],existing:readonly ExistingCanonEntity[]):string[]{
 const errors=validateKnowledgeIdentities(payload,anchors);
 const bound=new Set<string>(),existingById=new Map(existing.map(e=>[e.id,e]));
 for(const entity of payload.entities){
  errors.push(...validateDossier(entity.entity_kind,entity.dossier,anchors));
  if(entity.existing_entity_id){
   const prior=existingById.get(entity.existing_entity_id);
   if(!prior)errors.push('existing_entity_unknown');
   else{
    if(prior.entity_kind!==entity.entity_kind)errors.push('existing_entity_kind_mismatch');
    if(prior.tag!==entity.key)errors.push('existing_entity_key_mismatch');
    if(bound.has(prior.id))errors.push('existing_entity_bound_twice');bound.add(prior.id);
   }
  }else if(existing.some(e=>e.tag===entity.key))errors.push('entity_key_collides_with_existing_canon');
  if(inventedUnresolvedIdentity(entity.display_name)&&!entity.existing_entity_id)errors.push('invented_unresolved_identity_refused');
  if(entity.entity_kind==='cast'&&entity.identity_status==='established'&&inventedUnresolvedIdentity(entity.display_name))errors.push('unknown_speaker_cannot_bind_as_established_cast');
 }
 return [...new Set(errors)];
}

/** Section emit, version 4: version 3 plus state changes on events. */
const eventV4=EventDraftSchema.extend({evidence,section_ids:z.array(z.string()).min(1).max(30),state_changes:z.array(EventStateChangeSchema).max(30)});
export const KnowledgeSectionEmitV4Schema=z.object({
 events:z.array(eventV4).max(80),
 claims:z.array(KnowledgeEmitSchema.shape.claims.element.extend({evidence,applies_to_event_keys:z.array(z.string()).max(30),time_description:z.string().max(1000)})).max(200),
 relationships:z.array(KnowledgeEmitSchema.shape.relationships.element.extend({evidence,applies_to_event_keys:z.array(z.string()).max(30),certainty:z.enum(['established','inferred','disputed','unknown']),time_description:z.string().max(1000)})).max(100),
 conflicts:z.array(KnowledgeEmitSchema.shape.conflicts.element.extend({evidence})).max(80),
 coverage:z.array(z.object({section_id:z.string(),event_keys:z.array(z.string()).max(80),classification:z.enum(['story','metadata','background']),reason:z.string().min(1).max(600)}).strict()).max(100),
}).strict();
export type KnowledgeSectionEmitV4=z.infer<typeof KnowledgeSectionEmitV4Schema>;
/** The registry a section emit may reference: this run's emitted identities plus, on incremental readings, every committed identity. */
export type SectionRegistryEntry={key:string;entity_kind:string;state_keys:string[]};
export function sectionRegistry(identities:KnowledgeIdentityEmitV4,existing:readonly {tag:string;entity_kind:string;state_keys:string[]}[]=[]):SectionRegistryEntry[]{
 // A bound identity keeps every state it already had; the merged dossier will hold both old and new keys.
 const priorStates=new Map(existing.map(e=>[e.tag,e.state_keys]));
 const emitted=identities.entities.map(e=>({key:e.key,entity_kind:e.entity_kind,state_keys:[...new Set([...dossierStateKeys(e.dossier),...(priorStates.get(e.key)??[])])]}));
 const known=new Set(emitted.map(e=>e.key));
 return [...emitted,...existing.filter(e=>!known.has(e.tag)).map(e=>({key:e.tag,entity_kind:e.entity_kind,state_keys:e.state_keys}))];
}
export function validateKnowledgeSectionV4(payload:KnowledgeSectionEmitV4,registry:readonly SectionRegistryEntry[],anchors:readonly KnowledgeV3Anchor[],sectionIds:readonly string[],sectionRanges?:readonly {id:string;source_id:string;source_revision_id:string;start:number;end:number}[]):string[]{
 const identities={entities:registry.map(e=>({key:e.key,entity_kind:e.entity_kind}))} as unknown as KnowledgeIdentityEmitV4;
 const errors=validateKnowledgeSection(payload,identities,anchors,sectionIds,sectionRanges);
 const states=new Map(registry.map(e=>[e.key,new Set(e.state_keys)]));
 for(const event of payload.events)for(const change of event.state_changes){
  const known=states.get(change.entity_key);
  if(!known){errors.push('state_change_entity_unknown');continue;}
  for(const state of [change.from_state_key,change.to_state_key])if(state&&!known.has(state))errors.push('state_change_state_unknown');
  if(['appearance_state','age_branch'].includes(change.aspect)&&!change.to_state_key)errors.push('state_change_requires_target_state');
 }
 return [...new Set(errors)];
}

/** Astra-assisted Bible edits: propose a revised dossier, show impact, apply only after approval (gate GE). */
export const BibleEditProposalRequestSchema=z.object({
 entity_id:z.string().uuid(),expected_entity_revision_id:z.string().uuid(),
 instruction:z.string().trim().min(3).max(4000),max_cost_usd:z.number().positive().max(5),
}).strict();
export const EntityEditEmitSchema=z.object({
 display_name:z.string().min(1).max(160),aliases:list(30),summary:text(10000),
 appearance:text(10000),psychology:text(10000),voice:text(10000),
 dossier:EntityDossierSchema,
 rationale:z.string().min(1).max(2000),
 caution:z.string().max(2000),
 unchanged:z.boolean(),
}).strict();
export type EntityEditEmit=z.infer<typeof EntityEditEmitSchema>;
export const BibleEditDecisionSchema=z.object({expected_proposal_revision_id:z.string().uuid(),reason:z.string().trim().min(1).max(4000)}).strict();
/** Diff two dossiers into product-language change lines. */
export function describeDossierChanges(before:unknown,after:unknown,path=''):string[]{
 if(JSON.stringify(before)===JSON.stringify(after))return [];
 if(Array.isArray(before)&&Array.isArray(after)){
  const changes:string[]=[];
  const label=(item:unknown)=>typeof item==='object'&&item!==null&&'label'in item?String((item as {label:string}).label):typeof item==='object'&&item!==null&&'key'in item?String((item as {key:string}).key):typeof item==='string'?item:JSON.stringify(item);
  const beforeLabels=before.map(label),afterLabels=after.map(label);
  for(const item of afterLabels)if(!beforeLabels.includes(item))changes.push(`${path}: added ${item}`);
  for(const item of beforeLabels)if(!afterLabels.includes(item))changes.push(`${path}: removed ${item}`);
  for(const item of after)if(typeof item==='object'&&item!==null){const prior=before.find(b=>label(b)===label(item));if(prior&&JSON.stringify(prior)!==JSON.stringify(item))changes.push(...describeDossierChanges(prior,item,`${path} › ${label(item)}`));}
  return changes;
 }
 if(typeof before==='object'&&before!==null&&typeof after==='object'&&after!==null){
  const changes:string[]=[];
  // Evidence anchors are provenance, not a creative change; they are re-pinned on apply and not narrated.
  for(const field of new Set([...Object.keys(before),...Object.keys(after)]))if(field!=='evidence')changes.push(...describeDossierChanges((before as Record<string,unknown>)[field],(after as Record<string,unknown>)[field],path?`${path} › ${field.replaceAll('_',' ')}`:field.replaceAll('_',' ')));
  return changes;
 }
 return [`${path||'value'}: ${before===''||before===undefined?'unknown':JSON.stringify(before)} → ${after===''||after===undefined?'unknown':JSON.stringify(after)}`];
}

/** Bible approval (gate G1) freezes an exact scope snapshot, never "whatever the project looks like now". */
export const BibleApprovalRequestSchema=z.object({
 expected_snapshot_hash:z.string().regex(/^[a-f0-9]{64}$/),
 acknowledged_open_items:z.number().int().min(0),
 note:z.string().trim().max(4000),
}).strict();
export type BibleScopeSnapshot={
 project_id:string;style_revision_id:string|null;
 entities:{id:string;revision_id:string}[];events:{id:string;revision_id:string}[];dialogues:{id:string;revision_id:string}[];
 open_findings:number;unreviewed_identities:number;candidate_dialogues:number;
};
export function bibleApprovalBlockers(snapshot:BibleScopeSnapshot):string[]{
 const blockers:string[]=[];
 if(!snapshot.entities.length)blockers.push('bible_has_no_identities');
 if(!snapshot.style_revision_id)blockers.push('project_style_required');
 if(snapshot.unreviewed_identities>0)blockers.push('identities_need_classification');
 return blockers;
}
