import {LEVELS,EDGE_TYPES} from './graph.js';
export const CORE_ROOT_TYPES=['time','genre','theme'];
export function inspectIncrement(graph,{time_ref,mutations={}}={}){
 const nodes=Array.isArray(graph?.nodes)?graph.nodes:[];
 const refs=Array.isArray(graph?.time_refs)?graph.time_refs:[];
 const known=new Map(nodes.map(n=>[n.id,n]));
 const proposed=Array.isArray(mutations.nodes)?mutations.nodes:[];
 const proposedEdges=Array.isArray(mutations.edges)?mutations.edges:[];
 const proposedRefs=Array.isArray(mutations.time_refs)?mutations.time_refs:[];
 const all=new Map(known);const issues=[];const questions=[];
 for(const n of proposed){
  if(!n?.id||!n?.type||!LEVELS[n.level]?.includes(n.type)){issues.push({code:'INVALID_NODE_CLASSIFICATION',node_id:n?.id??null});continue;}
  if(!['genre','theme'].includes(n.type)&&!n.time_ref&&n.time_status!=='unresolved')issues.push({code:'TEMPORAL_ANCHOR_REQUIRED',node_id:n.id});
  if(known.has(n.id)&&Number(n.expected_version)!==Number(known.get(n.id).version))issues.push({code:'NODE_VERSION_MISMATCH',node_id:n.id});
  all.set(n.id,n);
 }
 const validRefs=new Set([...refs,...proposedRefs].map(r=>r.id));
 if(time_ref&&!validRefs.has(time_ref))issues.push({code:'WINDOW_TIME_UNRESOLVED',time_ref});
 for(const n of proposed){if(n.time_ref&&!validRefs.has(n.time_ref))issues.push({code:'TIME_REFERENCE_MISSING',node_id:n.id,time_ref:n.time_ref});}
 for(const e of proposedEdges){
  if(!EDGE_TYPES.has(e.type)||!all.has(e.source_id)||!all.has(e.target_id))issues.push({code:'INVALID_EDGE_REFERENCE',edge_id:e.id??null});
 }
 const levels=[1,2,3].map(level=>({level,existing:nodes.filter(n=>n.level===level).map(n=>n.id),proposed:proposed.filter(n=>n.level===level).map(n=>n.id)}));
 for(const type of CORE_ROOT_TYPES)if(![...all.values()].some(n=>n.type===type))questions.push({type:'MISSING_ROOT',root:type,question:type==='time'?'What is the story time span or unresolved time scope?':type==='genre'?'Which genre conventions are evidenced?':'Which underlying themes are evidenced?'});
 for(const n of proposed.filter(n=>n.level>3)){
  const related=[...(graph.edges??[]),...proposedEdges].filter(e=>e.source_id===n.id||e.target_id===n.id);
  const grounded=related.some(e=>{const other=all.get(e.source_id===n.id?e.target_id:e.source_id);return other&&other.level<=3;});
  if(!grounded)questions.push({type:'FOUNDATION_LINK_UNRESOLVED',node_id:n.id,question:'Which evidenced L1–L3 concepts govern this detail? No invented edges.'});
 }
 return {schema_version:'storyatom.increment/v1',base_revision:graph.graph_revision,roots:levels,issues,questions,ready_to_propose:issues.length===0,canonical_unchanged:true};
}
