import { z } from 'zod';
import { OpaqueId } from './ids.js';

const evidence=z.object({source_id:OpaqueId,source_revision_id:OpaqueId,quote:z.string().min(1).max(4000)}).strict();
export const EntityDraftSchema=z.object({
 key:z.string().min(1).max(64),entity_kind:z.enum(['cast','location','prop','vehicle','animal','other']),
 identity_status:z.enum(['established','unresolved']),
 display_name:z.string().min(1).max(160),aliases:z.array(z.string().max(160)).max(30),summary:z.string().max(10000),
 appearance:z.string().max(10000),psychology:z.string().max(10000),voice:z.string().max(10000),
 evidence:z.array(evidence).min(1).max(30),
}).strict();
export const EventDraftSchema=z.object({
 key:z.string().min(1).max(64),title:z.string().min(1).max(200),description:z.string().max(10000),
 participant_keys:z.array(z.string()).max(100),location_key:z.string().nullable(),
 time_description:z.string().max(2000),time_certainty:z.enum(['established','inferred','unknown']),
 evidence:z.array(evidence).min(1).max(30),
}).strict();
export const KnowledgeEmitSchema=z.object({
 entities:z.array(EntityDraftSchema).max(200),events:z.array(EventDraftSchema).max(300),
 claims:z.array(z.object({entity_key:z.string(),predicate:z.string().min(1).max(160),value:z.string().max(10000),certainty:z.enum(['established','inferred','disputed','unknown']),evidence:z.array(evidence).min(1).max(30)}).strict()).max(1000),
 conflicts:z.array(z.object({kind:z.enum(['contradiction','uncertainty']),description:z.string().min(1).max(10000),entity_keys:z.array(z.string()).max(30),evidence:z.array(evidence).min(1).max(30)}).strict()).max(200),
 relationships:z.array(z.object({from_key:z.string(),to_key:z.string(),relationship_type:z.string().min(1).max(160),description:z.string().max(10000),evidence:z.array(evidence).min(1).max(30)}).strict()).max(500),
}).strict();
export const DialogueEmitSchema=z.object({dialogues:z.array(z.object({
 speaker_kind:z.enum(['cast','narrator','unknown']),speaker_entity_id:OpaqueId.nullable(),event_id:OpaqueId.nullable(),
 text:z.string().min(1).max(10000),language:z.string().min(2).max(40),delivery_intent:z.string().max(2000),
 evidence:z.array(evidence).min(1).max(30),
}).strict()).max(1000)}).strict();
export const AnalyzeSourceSchema=z.object({
 source_ids:z.array(OpaqueId).min(1).max(20),expected_project_revision_id:OpaqueId,
 max_cost_usd:z.number().positive().max(1000),model:z.string().min(1).max(120),
 retry_of_operation_id:OpaqueId.optional(),reuse_notes_from_operation_id:OpaqueId.optional(),expected_manifest_hash:z.string().regex(/^[a-f0-9]{64}$/).optional(),
}).strict();
export const ResolveConflictSchema=z.object({
 expected_revision_id:OpaqueId,resolution:z.string().trim().min(1).max(10000),
}).strict();
export function inventedUnresolvedIdentity(name:string){
 const n=name.trim().toLowerCase();
 return /^(unknown|unnamed|unidentified|unseen)\b/.test(n)
  || /\bunknown (speaker|voice|figure|person|opener|writer|note writer|box opener)\b/.test(n)
  || n.includes('unknown box opener')
  || n.includes('unknown note writer');
}
export type KnowledgeEmit=z.infer<typeof KnowledgeEmitSchema>;
export type SourceEvidence={id:string;revision_id:string;authored_text:string};

export function validateKnowledgeEvidence(payload:KnowledgeEmit,sources:SourceEvidence[]):string[]{
 const errors:string[]=[];const keys=new Set(payload.entities.map(e=>e.key));
 if(keys.size!==payload.entities.length)errors.push('duplicate_entity_key');
 if(new Set(payload.events.map(e=>e.key)).size!==payload.events.length)errors.push('duplicate_event_key');
 for(const entity of payload.entities)if(inventedUnresolvedIdentity(entity.display_name))errors.push('invented_unresolved_identity_refused');
 for(const item of [...payload.entities,...payload.events,...payload.claims,...payload.conflicts,...payload.relationships]){
  for(const anchor of item.evidence){
   const source=sources.find(s=>s.id===anchor.source_id&&s.revision_id===anchor.source_revision_id);
   if(!source||!source.authored_text.includes(anchor.quote))errors.push('invalid_source_quote');
  }
 }
 for(const event of payload.events){
  if(event.participant_keys.some(key=>!keys.has(key)))errors.push('unresolved_participant');
  if(event.location_key&&!payload.entities.some(e=>e.key===event.location_key&&e.entity_kind==='location'))errors.push('unresolved_location');
 }
 for(const claim of payload.claims)if(!keys.has(claim.entity_key))errors.push('unresolved_claim_subject');
 for(const conflict of payload.conflicts)if(conflict.entity_keys.some(key=>!keys.has(key)))errors.push('unresolved_conflict_subject');
 for(const rel of payload.relationships)if(!keys.has(rel.from_key)||!keys.has(rel.to_key))errors.push('unresolved_relationship');
 return [...new Set(errors)];
}
