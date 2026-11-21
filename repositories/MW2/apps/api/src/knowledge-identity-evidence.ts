import {resolveKnowledgeAnchor,type KnowledgeIdentityEmit} from '@morpheus-wire/contracts';
import type {V3Manifest} from './knowledge-v3-plan.js';

export function knowledgeIdentityInput(manifest:V3Manifest,briefs:readonly {anchor_id:string;section_ids:string[];notes:string}[]){
 return {
  evidence_policy:'Working briefs are summaries and may paraphrase, abbreviate anchor names, or change punctuation. They are not quotation authority. Copy each evidence quote verbatim from one exact_source_anchors.text value, retaining its exact anchor_id. Do not join separated spans, normalize typography, or repair source wording.',
  working_briefs:briefs,
  source_titles:manifest.sources.map(s=>({source_id:s.source_id,title:s.title})),
  exact_source_anchors:manifest.chunks.map(chunk=>({anchor_id:chunk.id,source_id:chunk.source_id,source_revision_id:chunk.source_revision_id,start:chunk.start,end:chunk.end,text:chunk.text})),
 };
}

/** Diagnostics locate bad output; they never convert an inexact quote into accepted evidence. */
export function diagnoseIdentityEvidence(value:KnowledgeIdentityEmit,manifest:V3Manifest){
 const errors:{path:string;entity_key:string;display_name:string;code:string;anchor_id:string;quote:string;exact_matching_anchor_ids:string[]}[]=[];
 value.entities.forEach((entity,index)=>entity.evidence.forEach((evidence,evidenceIndex)=>{
  try{resolveKnowledgeAnchor(evidence,manifest.chunks);}catch(error){
   errors.push({path:`entities[${index}].evidence[${evidenceIndex}]`,entity_key:entity.key,display_name:entity.display_name,code:(error as Error).message,anchor_id:evidence.anchor_id,quote:evidence.quote,exact_matching_anchor_ids:manifest.chunks.filter(chunk=>chunk.text.includes(evidence.quote)).map(chunk=>chunk.id)});
  }
 }));
 return {invalid_evidence_count:errors.length,evidence_errors:errors.slice(0,60),valid_anchor_ids:manifest.chunks.map(c=>c.id),repair_instruction:'For each identified evidence field, consult exact_source_anchors. Choose an exact contiguous source quotation supporting the same entity/fact and copy its matching anchor_id. An empty exact_matching_anchor_ids list means the supplied text occurs in no source anchor; do not preserve or normalize that quotation. Do not delete a grounded entity merely to avoid repairing its evidence.'};
}
