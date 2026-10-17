import {requireThat,digest,freezeDeep,makeNode} from './schema.js';

function lowerBound(items,value,field){let low=0,high=items.length;while(low<high){const m=(low+high)>>1;if(items[m][field]<value)low=m+1;else high=m;}return low;}
// Explicitly format-assisted recognizer. Preserves every cue-derived speech
// fragment for evaluation; it does not call a PDF layout label Laya discovery.
export function prepareLayoutObservations(source,index,layout,exposure){
 requireThat(layout.source_text===source.text,'LAYOUT_SOURCE_MISMATCH');
 const words=[...source.text.matchAll(/\S+/g)].map(m=>({text:m[0],start:m.index,end:m.index+m[0].length}));
 const candidates=[];
 function project(kind,charStart,charEnd,label,evidence){
   const start=Math.max(0,lowerBound(index.tokens,charStart+1,'end'));
   const end=lowerBound(index.tokens,charEnd,'start');
   if(end<=start)return;
   for(const s of exposure.slices){const a=Math.max(start,s.token_start),b=Math.min(end,s.token_end);if(a>=b)continue;
    candidates.push({id:'obs_'+digest([source.id,source.revision,kind,evidence,a,b]).slice(0,20),node_type:kind,
      source_id:source.id,source_revision:source.revision,point_id:s.id,token_start:a,token_end:b,
      text:source.text.slice(index.tokens[a].start,index.tokens[b-1].end),label,
      evidence_source:evidence,evidence_status:'format_assisted_candidate',
      occurrence_char_start:charStart,occurrence_char_end:charEnd});
   }
 }
 for(const [i,e] of layout.entries.entries()){
  const a=words[e.token_start]?.start,b=words[e.token_end-1]?.end;requireThat(a!==undefined&&b!==undefined,'LAYOUT_OFFSET_INVALID');
  project('dialogue',a,b,e.text,{parser:'pdf_layout',utterance_id:e.utterance_id});
  const name=e.speaker_cue.replace(/\s*\([^)]*\)\s*$/,'').trim();
  const cueStart=words[e.cue_token]?.start;
  if(cueStart!==undefined)project('characters',cueStart,cueStart+name.length,name,{parser:'pdf_speaker_heading',occurrence:i});
 }
 // Surface marker recognizers are deliberately literal. No scene grouping or
 // deep interpretation is smuggled into a regex. Hypotheses stay provisional.
 const patterns={
   locations:/^(?:INT\.|EXT\.|INT\/EXT\.)[^\n]+/gm,
   story_time:/\b(?:FLASHBACK|FLASHFORWARD|MEANWHILE|LATER)\b/g,
   color:/\b(?:red|blue|green|white|black|silver|gold|purple|yellow|pink|orange|navy)\b/gi,
   wardrobe:/\b(?:coat|jacket|shirt|dress|apron|socks|boots|uniform|jeans|garters)\b/gi,
   sound:/\b(?:music|jukebox|radio|laugh|laughter|scream|whisper|click|ringing)\b/gi,
   ambience:/\b(?:rain|storm|sunlight|midnight|night|afternoon|morning|wind|fog|darkness)\b/gi,
   camera:/\b(?:CLOSE UP|CLOSE-UP|WIDE SHOT|PAN|TILT|BODYCAM)\b/g,
   movement:/\b(?:walks|runs|enters|exits|carries|slides|turns|reaches|holds|sits|stands|moves|takes)\b/gi,
   props:/\b(?:glass|key|door|phone|bottle|knife|chair|table|ledger|letter|coaster)\b/gi,
   factions:/\b(?:police|family|union|department)\b/gi,
 };
 for(const [kind,re] of Object.entries(patterns))for(const m of source.text.matchAll(re))project(kind,m.index,m.index+m[0].length,m[0],{parser:'literal_surface_lexicon',char_start:m.index});
 const byPoint=new Map();for(const o of candidates){if(!byPoint.has(o.point_id))byPoint.set(o.point_id,[]);byPoint.get(o.point_id).push(o);}
 return {observations:freezeDeep(candidates),recognizer:async({slice})=>byPoint.get(slice.id)??[],
  limitations:['PDF geometry supplies speech/heading candidates.','Literal lexicons are incomplete; missed candidates must be measured.','No high-level semantic fact is generated here.']};
}

export function skeletonNodeProposals(run,standingGraph){
 const timeId='time_'+digest([run.project_id,run.source_revision]).slice(0,16);
 const time=makeNode('time',timeId,{canonical_name:'Source exposure timeline',payload:{slices:run.exposure.slices.map(({ordinal,...s})=>s),beats:run.beats.beats},source:'deterministic_v2_clock',confidence:1});
 const pointBeat=new Map(run.beats.beats.flatMap(b=>b.time_points.map(t=>[t,b.id])));
 const nodes=[time],seen=new Set();
 for(const o of run.observations){
   // An occurrence is not silently collapsed into a persistent identity.
   if(seen.has(o.id))continue;seen.add(o.id);
   const payload=o.node_type==='dialogue'?{ladder_stage:'utterance',speaker_character_id:null,listener_character_ids:[],verbatim_text:o.text,delivery_direction:''}:{};
   nodes.push(makeNode(o.node_type,o.id,{canonical_name:o.label??o.text,time_points:[o.point_id],beats:[pointBeat.get(o.point_id)],
     depends_on:[timeId],payload,source:'laya_pregraph_candidate',confidence:o.decision?.noul??0}));
 }
 return freezeDeep({project_id:run.project_id,revision:0,nodes,status:'proposals_not_canon',
  source_graph_revision:standingGraph.revision,
  missing_dependencies:'Host Tier D must attach actual lower-level owners or record approved sparse bridges.',
  canonical_write_eligible:false});
}
