import {CONFIG,requireThat,clone,freezeDeep,digest,TYPES,validateNode} from './schema.js';
import {graphIndex} from './graph.js';

export const LENSES=freezeDeep({
 trailer:['time','genre','theme','tone','story_time','progression','characters','locations','information','conflicts','perspective','camera','movement','sound','dialogue'],
 morpheus_wire:['time','genre','era','tone','characters','locations','props','wardrobe','camera','movement','ambience','color','media_style','dialogue'],
 lucid_lines:['time','theme','genre','principles','tone','progression','characters','narratives','information','goals','conflicts','arcs','plot','character_interior','motifs','dialogue','narrative_voice'],
 spatiallang:['time','space','setting','era','advancements','locations','characters','props','relationships','perspective','movement','camera'],
 roll_ignition:['time','space','principles','setting','world','existence','advancements','events','characters','props','factions','information','goals','conflicts','relationships'],
});
export function densityMode(graph){const types=new Set(graph.nodes.map(n=>n.node_type));
 const seed=['time','genre','theme','tone'].every(t=>types.has(t))&&(types.has('characters')||types.has('locations'))&&(types.has('movement')||types.has('camera'));
 return {minimum_seed_available:seed,active_type_count:types.size,ceiling:39,declared_ceiling:35,
   mode:types.size===39?'maximum':types.has('story_time')&&graph.nodes.some(n=>n.node_type==='story_time'&&n.payload.lane_type==='trailer_cut')?'selective_slice':types.size>=15?'pregraph':seed?'minimum':'incomplete_seed'};}

// Presentation order is a view, never a rewrite of the canonical Time root.
export function trailerLane(graph,{id,beat_ids,chronological_rank=0,blockedBeatIds=[]}){
 const allBeats=new Set(graph.nodes.filter(n=>n.node_type==='time').flatMap(n=>(n.payload.beats??[]).map(b=>b.id)));
 requireThat(Array.isArray(beat_ids)&&new Set(beat_ids).size===beat_ids.length&&beat_ids.every(id=>allBeats.has(id)),'INVALID_TRAILER_BEATS');
 requireThat(!beat_ids.some(id=>blockedBeatIds.includes(id)),'TRAILER_SPOILER_BLOCK');
 return freezeDeep({id,lane_type:'trailer_cut',chronological_rank,beat_ids:[...beat_ids],source_graph_revision:graph.revision,status:'view_proposal'});
}
export function visibleInformation(node,{viewer,beat_id}) {
 if(node.node_type!=='information')return true;
 const rows=node.payload.holder_ledger??[],row=rows.find(x=>x.beat_id===beat_id);
 return !!row&&(viewer==='audience'?row.viewer_knows:row.known_by_character_ids.includes(viewer));
}
export function packContext(graph,{lens,target_ids,beat_ids=[],viewer=null,knowledge_beat_id=null,countTokens,maxTokens=CONFIG.semanticDigestTokens}) {
 const index=graphIndex(graph);requireThat(LENSES[lens]&&Array.isArray(target_ids)&&typeof countTokens==='function','INVALID_CONTEXT_REQUEST');
 target_ids.forEach(id=>requireThat(index.has(id),'CONTEXT_TARGET_UNKNOWN'));
 const hidden=new Set(graph.nodes.filter(n=>viewer&&n.node_type==='information'&&!visibleInformation(n,{viewer,beat_id:knowledge_beat_id})).map(n=>n.id));
 // Hide dependents, too: a line revealing a secret must not leak via its summary.
 let grew=true;while(grew){grew=false;for(const n of graph.nodes)if(!hidden.has(n.id)&&n.depends_on.some(id=>hidden.has(id))){hidden.add(n.id);grew=true;}}
 const eligible=n=>!hidden.has(n.id) && (!beat_ids.length || n.level<='L3'||n.beats.some(b=>beat_ids.includes(b))||target_ids.includes(n.id));
 const hot=new Set(target_ids.filter(id=>eligible(index.get(id))));
 const warm=new Set();for(const id of hot)for(const d of index.get(id).depends_on)if(!hidden.has(d))warm.add(d);
 for(const n of graph.nodes)if(['L1','L2','L3'].includes(n.level)&&eligible(n))warm.add(n.id);
 hot.forEach(id=>warm.delete(id));
 const activeTimes=new Set([...hot].flatMap(id=>index.get(id).time_points));
 for(const n of graph.nodes.filter(n=>n.node_type==='time'))for(const b of n.payload.beats??[])if(beat_ids.includes(b.id))b.time_points.forEach(t=>activeTimes.add(t));
 const view=n=>{
   const copy=clone(n);
   if(n.node_type==='time'){
     copy.payload.slices=(copy.payload.slices??[]).filter(s=>activeTimes.has(s.id)).map(s=>{
       if(viewer){const {raw_text,...reference}=s;return reference;}return s;
     });
     copy.payload.beats=(copy.payload.beats??[]).filter(b=>b.time_points.some(t=>activeTimes.has(t)));
   }
   return copy;
 };
 const ordered=ids=>[...ids].map(id=>index.get(id)).filter(Boolean).sort((a,b)=>a.level.localeCompare(b.level)||a.id.localeCompare(b.id)).map(view);
 const payload={project_id:graph.project_id,graph_revision:graph.revision,lens,read_only_context_view:true,raw_source_withheld_for_viewer:!!viewer,hot:ordered(hot),warm:ordered(warm),
   cold:graph.nodes.filter(n=>eligible(n)&&!hot.has(n.id)&&!warm.has(n.id)).map(n=>({id:n.id,node_type:n.node_type})),redacted_count:hidden.size};
 const tokenCount=countTokens(JSON.stringify(payload));requireThat(Number.isSafeInteger(tokenCount)&&tokenCount>=0,'INVALID_CONTEXT_TOKEN_COUNT');
 if(tokenCount>maxTokens)return freezeDeep({status:'split_required',project_id:graph.project_id,graph_revision:graph.revision,
   token_count:tokenCount,budget:maxTokens,required_node_ids:[...hot,...warm],reason:'Never truncate required canon to fit budget.'});
 return freezeDeep({status:'ready',token_count:tokenCount,payload});
}
export function mediaGate(graph,{lens,beat_ids,declared_types,approved_wave,principles_verified,graph_revision}) {
 requireThat(LENSES[lens]&&Array.isArray(beat_ids)&&Array.isArray(declared_types),'INVALID_MEDIA_GATE_REQUEST');
 const required=LENSES[lens].filter(t=>TYPES[t].level==='L6');
 const missing=[];
 for(const b of beat_ids)for(const type of required){
   const declared=declared_types.includes(type),nodes=graph.nodes.filter(n=>n.node_type===type&&n.beats.includes(b));
   const complete=nodes.some(n=>{try{validateNode(n,{skeleton:false});
     return type!=='dialogue'||n.payload.ladder_stage==='dialogue';}catch{return false;}});
   if(!declared||!complete)missing.push({beat_id:b,node_type:type});
 }
 const failures=[];
 if(!beat_ids.length)failures.push('NO_TARGET_BEATS');
 if(graph.revision!==graph_revision)failures.push('STALE_GRAPH_REVISION');
 if(missing.length)failures.push('TARGET_L6_NOT_DECLARED');
 if(principles_verified!==true)failures.push('PRINCIPLES_NOT_VERIFIED');
 if(approved_wave?.approved!==true || !Number.isFinite(approved_wave?.ceiling)||approved_wave.ceiling<0)failures.push('WAVE_BUDGET_NOT_APPROVED');
 return freezeDeep({allowed:failures.length===0,failures,missing,dispatch_performed:false,
   waves:['base_and_state_references','cover_art','director_boards','video_dsl_audio'],
   production_defaults:{base_model:'Soul',video_model:'Seedance 2.5',resolution:'480p'}});
}
