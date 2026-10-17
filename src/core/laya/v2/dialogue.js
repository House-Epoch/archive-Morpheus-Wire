import {requireThat,digest,freezeDeep,clone,makeNode} from './schema.js';
import {sourceWindow} from './exposure.js';
import {resolveCueToGraph} from './graph.js';

export async function reconstructLines({source,index,exposure,utterances,judge,windowTokens=500}){
 requireThat(Array.isArray(utterances)&&typeof judge==='function','DIALOGUE_INPUT_INVALID');
 const points=new Map(exposure.slices.map(s=>[s.id,s]));
 const fragments=utterances.map(u=>{
   const p=points.get(u.point_id);requireThat(p && u.token_start>=p.token_start && u.token_end<=p.token_end && u.token_end>u.token_start,'UTTERANCE_OUTSIDE_POINT');
   requireThat(u.source_id===source.id&&u.source_revision===source.revision,'UTTERANCE_SCOPE_MISMATCH');
   const exact=sourceWindow(source,index,u.token_start,u.token_end,u.token_end-u.token_start);
   if(u.text!==undefined)requireThat(u.text===exact.evidence.text,'UTTERANCE_NOT_VERBATIM');
   return clone(u);
 }).sort((a,b)=>a.token_start-b.token_start||a.token_end-b.token_end||a.id.localeCompare(b.id));
 requireThat(new Set(fragments.map(f=>f.id)).size===fragments.length,'DUPLICATE_UTTERANCE');
 const groups=[],decisions=[];let group=[];
 for(const f of fragments){
   const prev=group.at(-1);
   if(!prev){group=[f];continue;}
   const contiguous=prev.token_end===f.token_start;
   const cut=prev.ends_utterance===true||f.starts_utterance===true||prev.source_cue&&f.source_cue&&prev.source_cue!==f.source_cue;
   let decision={same_utterance:false,reason:cut?'explicit_source_boundary':'noncontiguous_source'};
   if(contiguous&&!cut){
     const window=sourceWindow(source,index,prev.token_start,f.token_end,Math.max(windowTokens,f.token_end-prev.token_start));
     decision=await judge({from:prev,to:f,window});
     requireThat([true,false,null].includes(decision?.same_utterance),'INVALID_CONTINUITY_DECISION');
     if(decision.same_utterance===true)requireThat(Array.isArray(decision.evidence)&&decision.evidence.length,'CONTINUITY_EVIDENCE_REQUIRED');
   }
   decisions.push({from:prev.id,to:f.id,...decision});
   if(decision.same_utterance===true)group.push(f);else{groups.push(group);group=[f];}
 }
 if(group.length)groups.push(group);
 const lines=groups.map(g=>{
  const start=g[0].token_start,end=g.at(-1).token_end;
  return {id:'line_'+digest([source.id,source.revision,g.map(u=>u.id)]).slice(0,20),ladder_stage:'line',source_id:source.id,source_revision:source.revision,
    token_start:start,token_end:end,time_points:[...new Set(g.map(u=>u.point_id))],utterance_ids:g.map(u=>u.id),
    verbatim_text:source.text.slice(index.tokens[start].start,index.tokens[end-1].end),speaker_character_id:null,
    evidence_spans:g.map(u=>[u.token_start,u.token_end])};
 });
 return freezeDeep({lines,fragments,decisions,status:'provisional_lines'});
}
export async function attributeLines({source,index,lines,getGraph,judgeSpeaker}){
 requireThat(typeof getGraph==='function'&&typeof judgeSpeaker==='function','ATTRIBUTION_ADAPTER_REQUIRED');
 const proposals=[];
 for(const line of lines){
  requireThat(line.source_id===source.id&&line.source_revision===source.revision,'ATTRIBUTION_SOURCE_MISMATCH');
  const check=sourceWindow(source,index,line.token_start,line.token_end,Math.max(500,line.token_end-line.token_start));
  requireThat(line.verbatim_text===check.evidence.text,'LINE_NOT_VERBATIM');
  const graph=await getGraph();requireThat(graph.project_id===source.project_id,'ATTRIBUTION_PROJECT_MISMATCH');
  const present=graph.nodes.filter(n=>n.node_type==='characters'&&n.time_points.some(t=>line.time_points.includes(t)));
  const window=sourceWindow(source,index,line.token_start,line.token_end,Math.max(500,line.token_end-line.token_start));
  const candidates=[];
  for(const character of present){
    const d=await judgeSpeaker({line,character,window,graph_revision:graph.revision});
    requireThat([true,false,null].includes(d?.said_it),'INVALID_SPEAKER_DECISION');candidates.push({character_id:character.id,...d});
  }
  const yes=candidates.filter(c=>c.said_it===true);
  const speaker=yes.length===1?yes[0].character_id:null;
  proposals.push({...line,ladder_stage:speaker?'dialogue':'line',speaker_character_id:speaker,
    candidates,graph_revision:graph.revision,canonical_write_eligible:false,
    status:speaker?'attribution_proposal':yes.length>1?'ambiguous_speakers':'floating_line'});
 }
 return freezeDeep(proposals);
}
