import {z} from 'zod';
import {EntityDraftSchema,EventDraftSchema,KnowledgeEmitSchema,inventedUnresolvedIdentity} from './knowledge-workflow.js';

export const KnowledgeAnchorSchema=z.object({anchor_id:z.string().min(1).max(160),quote:z.string().min(1).max(2000)}).strict();
const evidence=z.array(KnowledgeAnchorSchema).min(1).max(12);
export const KnowledgeIdentityEmitSchema=z.object({
 entities:z.array(EntityDraftSchema.extend({evidence})).max(200),
}).strict();
export const KnowledgeSectionEmitSchema=z.object({
 events:z.array(EventDraftSchema.extend({evidence,section_ids:z.array(z.string()).min(1).max(30)})).max(80),
 claims:z.array(KnowledgeEmitSchema.shape.claims.element.extend({evidence,applies_to_event_keys:z.array(z.string()).max(30),time_description:z.string().max(1000)})).max(200),
 relationships:z.array(KnowledgeEmitSchema.shape.relationships.element.extend({evidence,applies_to_event_keys:z.array(z.string()).max(30),certainty:z.enum(['established','inferred','disputed','unknown']),time_description:z.string().max(1000)})).max(100),
 conflicts:z.array(KnowledgeEmitSchema.shape.conflicts.element.extend({evidence})).max(80),
 coverage:z.array(z.object({section_id:z.string(),event_keys:z.array(z.string()).max(80),classification:z.enum(['story','metadata','background']),reason:z.string().min(1).max(600)}).strict()).max(100),
}).strict();
export const KnowledgeDialogueBindingsSchema=z.object({
 candidates:z.array(z.object({
  candidate_id:z.string().min(1).max(160),classification:z.enum(['speech','reported_speech','not_speech','uncertain']),
  speaker_kind:z.enum(['cast','narrator','unknown']),speaker_entity_id:z.string().uuid().nullable(),event_id:z.string().uuid().nullable(),
  language:z.string().min(2).max(40),delivery_intent:z.string().max(400),reason:z.string().max(500),
 }).strict()).max(64),
}).strict();
export type KnowledgeIdentityEmit=z.infer<typeof KnowledgeIdentityEmitSchema>;
export type KnowledgeSectionEmit=z.infer<typeof KnowledgeSectionEmitSchema>;
export type KnowledgeDialogueBindings=z.infer<typeof KnowledgeDialogueBindingsSchema>;
export type KnowledgeAnchor=z.infer<typeof KnowledgeAnchorSchema>;
export type KnowledgeV3Anchor={id:string;source_id:string;source_revision_id:string;start:number;end:number;text:string};

export function resolveKnowledgeAnchor(evidence:KnowledgeAnchor,anchors:readonly KnowledgeV3Anchor[]){
 const anchor=anchors.find(a=>a.id===evidence.anchor_id);
 if(!anchor)throw new Error('knowledge_anchor_unknown');
 const offset=anchor.text.indexOf(evidence.quote);
 if(offset<0)throw new Error('invalid_source_quote');
 // If a quote repeats in this bounded anchor, retain every exact occurrence rather than choosing an invented one.
 const occurrences:number[]=[];let next=offset;
 while(next>=0){occurrences.push(anchor.start+next);next=anchor.text.indexOf(evidence.quote,next+1);}
 return {source_id:anchor.source_id,source_revision_id:anchor.source_revision_id,quote:evidence.quote,anchor_id:anchor.id,source_start:anchor.start,source_end:anchor.end,quote_occurrences:occurrences};
}
export function validateKnowledgeIdentities(payload:KnowledgeIdentityEmit,anchors:readonly KnowledgeV3Anchor[]):string[]{
 const errors:string[]=[];
 if(new Set(payload.entities.map(e=>e.key)).size!==payload.entities.length)errors.push('duplicate_entity_key');
 for(const entity of payload.entities){
  if(entity.entity_kind==='cast'&&entity.identity_status==='established'&&inventedUnresolvedIdentity(entity.display_name))errors.push('unknown_speaker_cannot_bind_as_established_cast');
  for(const evidence of entity.evidence)try{resolveKnowledgeAnchor(evidence,anchors);}catch(e){errors.push((e as Error).message);}
 }
 return [...new Set(errors)];
}
export function validateKnowledgeSection(payload:KnowledgeSectionEmit,identities:KnowledgeIdentityEmit,anchors:readonly KnowledgeV3Anchor[],sectionIds:readonly string[],sectionRanges?:readonly {id:string;source_id:string;source_revision_id:string;start:number;end:number}[]):string[]{
 const errors:string[]=[],entityKeys=new Set(identities.entities.map(e=>e.key)),events=new Set(payload.events.map(e=>e.key)),sections=new Set(sectionIds);
 if(events.size!==payload.events.length)errors.push('duplicate_event_key');
 const covered=payload.coverage.map(c=>c.section_id);
 if(new Set(covered).size!==covered.length||covered.length!==sections.size||covered.some(id=>!sections.has(id)))errors.push('section_coverage_incomplete');
 for(const c of payload.coverage){if(c.event_keys.some(k=>!events.has(k)))errors.push('coverage_event_unknown');if(c.classification==='story'&&!c.event_keys.length)errors.push('story_section_requires_event');if(c.event_keys.some(key=>!payload.events.some(e=>e.key===key&&e.section_ids.includes(c.section_id))))errors.push('coverage_event_section_mismatch');if(!c.reason.trim())errors.push('coverage_reason_required');}
 for(const event of payload.events){
  if(event.participant_keys.some(k=>!entityKeys.has(k)))errors.push('unresolved_participant');
  if(event.location_key&&!identities.entities.some(e=>e.key===event.location_key&&e.entity_kind==='location'))errors.push('unresolved_location');
  if(event.section_ids.some(id=>!sections.has(id)))errors.push('event_section_unknown');
  if(!event.section_ids.every(id=>payload.coverage.some(c=>c.section_id===id&&c.event_keys.includes(event.key))))errors.push('event_coverage_mismatch');
  if(sectionRanges)for(const id of event.section_ids){const section=sectionRanges.find(s=>s.id===id);if(!section||!event.evidence.some(item=>{try{const resolved=resolveKnowledgeAnchor(item,anchors);return resolved.source_id===section.source_id&&resolved.source_revision_id===section.source_revision_id&&resolved.quote_occurrences.some(start=>start<section.end&&start+item.quote.length>section.start);}catch{return false;}}))errors.push('event_section_evidence_missing');}
 }
 for(const claim of payload.claims){if(!entityKeys.has(claim.entity_key))errors.push('unresolved_claim_subject');if(claim.applies_to_event_keys.some(k=>!events.has(k)))errors.push('claim_event_unknown');}
 for(const rel of payload.relationships){if(!entityKeys.has(rel.from_key)||!entityKeys.has(rel.to_key))errors.push('unresolved_relationship');if(rel.applies_to_event_keys.some(k=>!events.has(k)))errors.push('relationship_event_unknown');}
 for(const conflict of payload.conflicts)if(conflict.entity_keys.some(k=>!entityKeys.has(k)))errors.push('unresolved_conflict_subject');
 for(const row of [...payload.events,...payload.claims,...payload.relationships,...payload.conflicts])for(const e of row.evidence)try{resolveKnowledgeAnchor(e,anchors);}catch(error){errors.push((error as Error).message);}
 return [...new Set(errors)];
}
export function validateDialogueCandidateCoverage(payload:KnowledgeDialogueBindings,candidateIds:readonly string[],entities:readonly {id:string;identity_status:string;entity_kind:string}[],eventIds:readonly string[]):string[]{
 const errors:string[]=[],expected=new Set(candidateIds),received=new Set(payload.candidates.map(c=>c.candidate_id));
 if(received.size!==payload.candidates.length||received.size!==expected.size||[...received].some(id=>!expected.has(id)))errors.push('dialogue_candidate_coverage_incomplete');
 for(const candidate of payload.candidates){
  if(candidate.speaker_kind==='cast'?!entities.some(e=>e.id===candidate.speaker_entity_id&&e.identity_status==='established'&&e.entity_kind==='cast'):candidate.speaker_entity_id!==null)errors.push('dialogue_speaker_invalid');
  if(candidate.event_id&&!eventIds.includes(candidate.event_id))errors.push('dialogue_event_invalid');
  if(candidate.classification==='not_speech'&&(!candidate.reason||candidate.speaker_entity_id||candidate.event_id||candidate.speaker_kind!=='unknown'))errors.push('excluded_candidate_requires_reason');
 }
 return [...new Set(errors)];
}
