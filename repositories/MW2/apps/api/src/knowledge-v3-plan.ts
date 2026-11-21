import {createHash} from 'node:crypto';
import type {PreparedSource,DialogueCandidate,SourceSegmentationInput,KnowledgeV3Anchor} from '@morpheus-wire/contracts';
import {prepareSource} from './source-segmentation.js';
export const KNOWLEDGE_V3_PROFILE={version:'3',chunk_characters:12000,notes_output_tokens:4000,identity_output_tokens:14000,section_output_tokens:9000,dialogue_output_tokens:6000,candidates_per_call:32,max_source_bytes:160000} as const;
export type V3Section={id:string;source_section_id:string;source_id:string;source_revision_id:string;title:string;kind:string;start:number;end:number;line_start:number;line_end:number;sequence_index:number};
export type V3Chunk=KnowledgeV3Anchor&{source_chunk_id:string;section_ids:string[];line_start:number;line_end:number;sequence_index:number};
export type V3Candidate=DialogueCandidate&{prompt_id:string;prompt_section_id:string|null;owner_chunk_id:string};
export type V3NotesReuse={from_operation_id:string;knowledge_run_id:string;source_manifest_hash:string;checkpoints:{stage_key:string;checkpoint_id:string;content_hash:string;provider_call_id:string;provider_request_hash:string}[]};
export type V3Manifest={version:'3'|'4';execution_profile?:'exact-identity-evidence-v1';notes_reuse?:V3NotesReuse;sources:PreparedSource[];sections:V3Section[];chunks:V3Chunk[];candidates:V3Candidate[];dialogue_batches:{id:string;chunk_id:string;candidate_ids:string[]}[];counts:{sources:number;chunks:number;sections:number;scene_headings:number;story_pages:number;candidates:number};plan:{normal_calls:number;repair_calls_maximum:number;output_token_ceiling:number;output_component_ceiling_usd:number;input_cost_note:string}};
export function canonicalKnowledgeJson(data:unknown):string{
 if(Array.isArray(data))return `[${data.map(canonicalKnowledgeJson).join(',')}]`;
 if(data!==null&&typeof data==='object')return `{${Object.entries(data).filter(([,v])=>v!==undefined).sort(([a],[b])=>a.localeCompare(b,'en')).map(([k,v])=>`${JSON.stringify(k)}:${canonicalKnowledgeJson(v)}`).join(',')}}`;
 return JSON.stringify(data);
}
export const knowledgeHash=(data:unknown)=>createHash('sha256').update(canonicalKnowledgeJson(data)).digest('hex');
export function prepareKnowledgeV3(sources:SourceSegmentationInput[]):V3Manifest{
 if(sources.reduce((n,s)=>n+Buffer.byteLength(s.authored_text,'utf8'),0)>KNOWLEDGE_V3_PROFILE.max_source_bytes)throw new Error('source_batch_too_large');
 const prepared=sources.map(s=>prepareSource(s,KNOWLEDGE_V3_PROFILE.chunk_characters));
 const sections:V3Section[]=[],chunks:V3Chunk[]=[],candidates:V3Candidate[]=[],dialogue_batches:V3Manifest['dialogue_batches']=[];
 for(const source of prepared){
  const sectionMap=new Map<string,string>();
  for(const section of source.structure.sections){const id=`s${String(sections.length+1).padStart(4,'0')}`;sectionMap.set(section.id,id);sections.push({...section,id,source_section_id:section.id,source_id:source.source_id,source_revision_id:source.source_revision_id,sequence_index:sections.length});}
  const sourceChunks:V3Chunk[]=[];
  for(const chunk of source.chunks){const item={...chunk,id:`c${String(chunks.length+1).padStart(4,'0')}`,source_chunk_id:chunk.id,source_id:source.source_id,source_revision_id:source.source_revision_id,section_ids:chunk.section_ids.map(id=>sectionMap.get(id)!),sequence_index:chunks.length};chunks.push(item);sourceChunks.push(item);}
  for(const candidate of source.candidates){
   const owner=sourceChunks.find(c=>candidate.start>=c.start&&candidate.start<c.end);if(!owner)throw new Error('candidate_chunk_uncovered');
   candidates.push({...candidate,prompt_id:`d${String(candidates.length+1).padStart(5,'0')}`,prompt_section_id:candidate.section_id?sectionMap.get(candidate.section_id)??null:null,owner_chunk_id:owner.id});
  }
 }
 for(const chunk of chunks){const inChunk=candidates.filter(c=>c.owner_chunk_id===chunk.id);for(let i=0;i<inChunk.length;i+=KNOWLEDGE_V3_PROFILE.candidates_per_call)dialogue_batches.push({id:`b${String(dialogue_batches.length+1).padStart(4,'0')}`,chunk_id:chunk.id,candidate_ids:inChunk.slice(i,i+KNOWLEDGE_V3_PROFILE.candidates_per_call).map(c=>c.prompt_id)});}
 const output=chunks.length*(KNOWLEDGE_V3_PROFILE.notes_output_tokens+KNOWLEDGE_V3_PROFILE.section_output_tokens)+KNOWLEDGE_V3_PROFILE.identity_output_tokens+dialogue_batches.length*KNOWLEDGE_V3_PROFILE.dialogue_output_tokens;
 const calls=chunks.length*2+1+dialogue_batches.length;
 return {version:'3',execution_profile:'exact-identity-evidence-v1',sources:prepared,sections,chunks,candidates,dialogue_batches,counts:{sources:prepared.length,chunks:chunks.length,sections:sections.length,scene_headings:prepared.reduce((n,s)=>n+s.structure.scene_heading_count,0),story_pages:prepared.reduce((n,s)=>n+s.structure.story_page_count,0),candidates:candidates.length},plan:{normal_calls:calls,repair_calls_maximum:calls,output_token_ceiling:output,output_component_ceiling_usd:output*15/1_000_000,input_cost_note:'Input tokens (including the complete exact source in global identity extraction) and any single bounded repair per stage are additional. Every dispatch is checked against the explicitly authorized operation cap using a conservative input-byte bound; this output-only ceiling is not a full cost quote.'}};
}
export function applyKnowledgeNotesReuse(manifest:V3Manifest,reuse:V3NotesReuse):V3Manifest{
 const stages=manifest.chunks.map(c=>`v3_notes_${c.id}`);
 if(reuse.checkpoints.length!==stages.length||new Set(reuse.checkpoints.map(c=>c.stage_key)).size!==stages.length||reuse.checkpoints.some(c=>!stages.includes(c.stage_key)))throw new Error('knowledge_notes_reuse_scope_invalid');
 const count=reuse.checkpoints.length,output=manifest.plan.output_token_ceiling-count*KNOWLEDGE_V3_PROFILE.notes_output_tokens;
 return {...manifest,notes_reuse:reuse,plan:{...manifest.plan,normal_calls:manifest.plan.normal_calls-count,repair_calls_maximum:manifest.plan.repair_calls_maximum-count,output_token_ceiling:output,output_component_ceiling_usd:output*15/1_000_000}};
}
