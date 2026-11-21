import {describe,expect,it} from 'vitest';
import {
 STORY_UNDERSTANDING_HARNESS,KnowledgeIdentityEmitV4Schema,KnowledgeSectionEmitV4Schema,KnowledgeNotebookEmitSchema,
 applyNotebookEmit,validateNotebook,validateKnowledgeIdentitiesV4,validateKnowledgeSectionV4,validateDossier,emptyDossier,sectionRegistry,
 dossierStateKeys,describeDossierChanges,bibleApprovalBlockers,type KnowledgeNotebookPage,
} from './story-understanding.js';
import {operationDefinition,recordDefinition,topologicalRecordOrder} from './index.js';

// Isolated unit fixtures only. Never application data.
const anchors=[{id:'c0001',source_id:'11111111-1111-4111-8111-111111111111',source_revision_id:'22222222-2222-4222-8222-222222222222',start:0,end:60,text:'Mara Quill walked the orchard at dusk. Her grey coat was torn.'}];
const quote=(text:string)=>[{anchor_id:'c0001',quote:text}];
function cast(overrides:Partial<ReturnType<typeof emptyDossier>>={}){
 const dossier=emptyDossier('cast');
 if(dossier.kind!=='cast')throw new Error('unreachable');
 return {...dossier,age_branches:[{key:'adult',label:'Adult',life_stage:'adult' as const,approximate_age:'',appearance:'grey coat',evidence:quote('grey coat')}],appearance_states:[{key:'torn_coat',label:'Torn coat',age_branch_key:'adult',description:'coat torn',trigger:'',evidence:quote('Her grey coat was torn.')}],...overrides};
}
const identity=(existing_entity_id:string|null=null,key='mara')=>({key,entity_kind:'cast' as const,identity_status:'established' as const,display_name:'Mara Quill',aliases:[],summary:'Orchard keeper.',appearance:'',psychology:'',voice:'',evidence:quote('Mara Quill'),dossier:cast(),existing_entity_id,binding_reason:''});

describe('story understanding contracts',()=>{
 it('declares the harness as one loop with fixed emit forms and dialogue after chronology',()=>{
  const phases=STORY_UNDERSTANDING_HARNESS.phases.map(p=>p.key);
  expect(phases.indexOf('dialogue')).toBeGreaterThan(phases.indexOf('chronology'));
  expect(phases.indexOf('chronology')).toBeGreaterThan(phases.indexOf('identities'));
  expect(STORY_UNDERSTANDING_HARNESS.phases.find(p=>p.key==='notebook')?.mode).toBe('organic');
  expect(STORY_UNDERSTANDING_HARNESS.phases.find(p=>p.key==='identities')?.mode).toBe('deterministic');
  expect(operationDefinition('bible.apply_edit')?.approval).toBe('GE');
  expect(operationDefinition('bible.approve')?.approval).toBe('G1');
  expect(recordDefinition('KnowledgeNotebookPage')?.invariants).toContain('notebook is working knowledge, never canon');
  expect(topologicalRecordOrder()).toContain('BibleApproval');
 });
 it('keeps appearance state separate from core identity and validates dossier keys',()=>{
  const dossier=cast();
  expect(dossierStateKeys(dossier)).toEqual(['adult','torn_coat']);
  expect(validateDossier('cast',dossier,anchors)).toEqual([]);
  expect(validateDossier('location',dossier)).toContain('dossier_kind_mismatch');
  expect(validateDossier('cast',cast({appearance_states:[{key:'x',label:'X',age_branch_key:'child',description:'',trigger:'',evidence:quote('Mara')}]}),anchors)).toContain('unknown_age_branch_key');
  expect(validateDossier('cast',cast({appearance_states:[{key:'adult',label:'Dup',age_branch_key:null,description:'',trigger:'',evidence:quote('Mara')}]}),anchors)).toContain('duplicate_state_key');
  expect(validateDossier('cast',cast({appearance_states:[{key:'y',label:'Y',age_branch_key:null,description:'',trigger:'',evidence:[{anchor_id:'c0001',quote:'not in source'}]}]}),anchors)).toContain('invalid_source_quote');
  const location=emptyDossier('location');
  if(location.kind!=='location')throw new Error('unreachable');
  expect(validateDossier('location',{...location,spatial_structure:{...location.spatial_structure,areas:[{key:'hall',label:'Hall',description:''}],connections:[{from_key:'hall',to_key:'yard',kind:'door',description:''}]}})).toContain('unknown_area_key');
 });
 it('binds identities to existing canon only by exact id, kind and key',()=>{
  const existing=[{id:'33333333-3333-4333-8333-333333333333',tag:'mara',entity_kind:'cast',display_name:'Mara Quill'}];
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[identity(existing[0]!.id)]}),anchors,existing)).toEqual([]);
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[identity(null)]}),anchors,existing)).toContain('entity_key_collides_with_existing_canon');
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[identity(existing[0]!.id,'quill')]}),anchors,existing)).toContain('existing_entity_key_mismatch');
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[identity('44444444-4444-4444-8444-444444444444')]}),anchors,existing)).toContain('existing_entity_unknown');
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[identity(existing[0]!.id),identity(existing[0]!.id,'mara')]}),anchors,existing)).toContain('existing_entity_bound_twice');
  const unknown={...identity(null),key:'box_opener',display_name:'Unknown box opener'};
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[unknown]}),anchors,[])).toEqual(expect.arrayContaining(['invented_unresolved_identity_refused','unknown_speaker_cannot_bind_as_established_cast']));
  const unresolvedInvented={...unknown,identity_status:'unresolved' as const,display_name:'Unknown note writer'};
  expect(validateKnowledgeIdentitiesV4(KnowledgeIdentityEmitV4Schema.parse({entities:[unresolvedInvented]}),anchors,[])).toContain('invented_unresolved_identity_refused');
 });
 it('requires state changes to point at declared states of the changed identity',()=>{
  const identities=KnowledgeIdentityEmitV4Schema.parse({entities:[identity()]});
  const section=(state_changes:unknown[])=>KnowledgeSectionEmitV4Schema.parse({events:[{key:'e1',title:'Coat torn',description:'',participant_keys:['mara'],location_key:null,time_description:'',time_certainty:'unknown',evidence:quote('Her grey coat was torn.'),section_ids:['s0001'],state_changes}],claims:[],relationships:[],conflicts:[],coverage:[{section_id:'s0001',event_keys:['e1'],classification:'story',reason:'Story section.'}]});
  const ranges=[{id:'s0001',source_id:anchors[0]!.source_id,source_revision_id:anchors[0]!.source_revision_id,start:0,end:60}];
  const registry=sectionRegistry(identities);
  expect(validateKnowledgeSectionV4(section([{entity_key:'mara',aspect:'appearance_state',from_state_key:null,to_state_key:'torn_coat',description:'The coat tears.'}]),registry,anchors,['s0001'],ranges)).toEqual([]);
  expect(validateKnowledgeSectionV4(section([{entity_key:'mara',aspect:'appearance_state',from_state_key:null,to_state_key:'red_hair',description:'Invented.'}]),registry,anchors,['s0001'],ranges)).toContain('state_change_state_unknown');
  expect(validateKnowledgeSectionV4(section([{entity_key:'ghost',aspect:'condition',from_state_key:null,to_state_key:null,description:'Unknown identity.'}]),registry,anchors,['s0001'],ranges)).toContain('state_change_entity_unknown');
  expect(validateKnowledgeSectionV4(section([{entity_key:'mara',aspect:'appearance_state',from_state_key:null,to_state_key:null,description:'No target.'}]),registry,anchors,['s0001'],ranges)).toContain('state_change_requires_target_state');
  // Incremental reading: an event may take place at a location committed by an earlier reading even if this run did not re-emit it.
  const orchardEvent=KnowledgeSectionEmitV4Schema.parse({events:[{key:'e1',title:'At the orchard',description:'',participant_keys:['mara'],location_key:'orchard',time_description:'',time_certainty:'unknown',evidence:quote('walked the orchard'),section_ids:['s0001'],state_changes:[{entity_key:'orchard',aspect:'condition',from_state_key:null,to_state_key:'dusk',description:'Dusk falls.'}]}],claims:[],relationships:[],conflicts:[],coverage:[{section_id:'s0001',event_keys:['e1'],classification:'story',reason:'Story section.'}]});
  expect(validateKnowledgeSectionV4(orchardEvent,registry,anchors,['s0001'],ranges)).toEqual(expect.arrayContaining(['unresolved_location','state_change_entity_unknown']));
  expect(validateKnowledgeSectionV4(orchardEvent,sectionRegistry(identities,[{tag:'orchard',entity_kind:'location',state_keys:['dusk']}]),anchors,['s0001'],ranges)).toEqual([]);
 });
 it('applies notebook iterations as page replacement with resolvable links',()=>{
  const first=KnowledgeNotebookEmitSchema.parse({pages:[{page_key:'mara',kind:'cast',title:'Mara Quill',body:'Keeper. See [[chronology]].',links:['chronology'],anchor_ids:['c0001']},{page_key:'chronology',kind:'chronology',title:'Chronology',body:'1. Dusk walk.',links:[],anchor_ids:['c0001']},{page_key:'questions',kind:'open_questions',title:'Open questions',body:'Why torn?',links:['mara'],anchor_ids:[]}],removed_page_keys:[],converged:false,iteration_summary:'First pass.'});
  const pages=applyNotebookEmit([],first);
  expect(pages.map(p=>p.page_key)).toEqual(['chronology','mara','questions']);
  expect(validateNotebook(pages,['c0001'])).toEqual([]);
  const second=KnowledgeNotebookEmitSchema.parse({pages:[{page_key:'mara',kind:'cast',title:'Mara Quill',body:'Revised.',links:['orchard'],anchor_ids:['c0002']}],removed_page_keys:['questions'],converged:true,iteration_summary:'Second pass.'});
  const revised:KnowledgeNotebookPage[]=applyNotebookEmit(pages,second);
  expect(revised.find(p=>p.page_key==='mara')?.body).toBe('Revised.');
  expect(validateNotebook(revised,['c0001'])).toEqual(expect.arrayContaining(['notebook_link_unresolved','knowledge_anchor_unknown','notebook_requires_open_questions_page']));
 });
 it('describes dossier changes in product language and blocks approval without style or classified identities',()=>{
  const before=cast(),after=cast({core_identity:{species:'',race_ethnicity:'',gender:'',physical_baseline:'red hair',role_in_story:''},appearance_states:[]});
  const changes=describeDossierChanges(before,after);
  expect(changes.some(c=>c.includes('physical baseline')&&c.includes('red hair'))).toBe(true);
  expect(changes.some(c=>c.includes('removed Torn coat'))).toBe(true);
  expect(describeDossierChanges(before,before)).toEqual([]);
  expect(bibleApprovalBlockers({project_id:'p',style_revision_id:null,entities:[],events:[],dialogues:[],open_findings:2,unreviewed_identities:1,candidate_dialogues:0})).toEqual(['bible_has_no_identities','project_style_required','identities_need_classification']);
  expect(bibleApprovalBlockers({project_id:'p',style_revision_id:'s',entities:[{id:'e',revision_id:'r'}],events:[],dialogues:[],open_findings:2,unreviewed_identities:0,candidate_dialogues:3})).toEqual([]);
 });
});
