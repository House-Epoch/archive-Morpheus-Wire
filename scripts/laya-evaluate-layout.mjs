#!/usr/bin/env node
import {readFileSync,writeFileSync} from 'node:fs';
import {exposurePoints} from '../src/core/laya/clock.js';
import {investigatorWindows} from '../src/core/laya/context.js';
import {reconstructDialogueLines,proposeDialogueSpeakers} from '../src/core/laya/dialogue-review.js';
import {createEvidenceFirstContinuityJudge,createEvidenceFirstSpeakerChooser,
  normalizeSpeakerCue} from '../src/core/laya/evidence-first.js';

function argument(key, fallback) {
 const i=process.argv.indexOf(key);
 return i<0?fallback:process.argv[i+1];
}
const path=argument('--fixture',null),out=argument('--output',null);
const width=Number(argument('--width','15'));
const every=Number(argument('--checkpoint','750'));
const span=Number(argument('--span','250'));
if(!path||!out||![width,every,span].every(Number.isSafeInteger))
 throw Error('Usage: node scripts/laya-evaluate-layout.mjs --fixture FIXTURE.json --output RESULTS.json [--width 15|25 --checkpoint 750 --span 250]');
const data=JSON.parse(readFileSync(path,'utf8'));
if(!data?.file_sha256||typeof data.source_text!=='string'||
   !Array.isArray(data.entries))throw Error('layout_fixture_invalid');
const source={sourceId:'local_pdf_layout_experiment',revision:data.file_sha256,text:data.source_text};
const point=exposurePoints({...source,width}), tokens=[...source.text.matchAll(/\S+/g)].map(m=>m[0]);
const observations=[],verified=new Set(),sourceCues=new Map();
for(const e of data.entries) {
 verified.add(e.utterance_id);
 sourceCues.set(e.token_start+':'+e.token_end,e.speaker_cue);
 for(let cursor=e.token_start;cursor<e.token_end;) {
   const p=point[Math.floor(cursor/width)];
   if(!p)throw Error('fragment_point_missing');
   const end=Math.min(e.token_end,p.token_end);
   observations.push({level:6,kind:'dialogue',cue_id:e.utterance_id,
     fragment_id:e.utterance_id+':'+cursor,
     source_id:source.sourceId,source_revision:source.revision,
     point_id:p.id,token_start:cursor,token_end:end,
     label:tokens.slice(cursor,end).join(' '),delivery:'spoken'});
   cursor=end;
 }
}
let fallbackContinuity=0,fallbackSpeaker=0;
const judge=createEvidenceFirstContinuityJudge({
  verifiedCueIds:verified,modelJudge:async()=>{
    fallbackContinuity++;return {same_utterance:null,evidence:['abstained']};
  }});
const stage1=await reconstructDialogueLines({source,points:point,observations,
  windowTokens:250,judgeContinuity:judge});
const names=[...new Set(data.entries.map(e=>normalizeSpeakerCue(e.speaker_cue)))];
const standingGraph={characters:names.map((label,i)=>({
  cid:'EXPERIMENT_SOURCE_CANDIDATE_'+i,label}))};
const choose=createEvidenceFirstSpeakerChooser({
 sourceCues,modelJudge:async()=>{fallbackSpeaker++;return {speaker_id:null};}
});
const stage2=await proposeDialogueSpeakers({source,lines:stage1.lines,
  standingGraph,chooseSpeaker:choose,windowTokens:250});
let distinct=0;
for(let i=1;i<data.entries.length;i++){
 const a=data.entries[i-1],b=data.entries[i];
 const candidate=await judge({from:{cue_id:a.utterance_id,
   token_start:a.token_start,token_end:a.token_end},
   to:{cue_id:b.utterance_id,token_start:b.token_start,token_end:b.token_end}});
 if(candidate.same_utterance===false)distinct++;
}
const originals=new Map(data.entries.map(e=>[e.token_start+':'+e.token_end,e]));
const canonicalText=x=>x.replace(/\s+/g,' ').trim();
const textMatches=stage1.lines.filter(l=>canonicalText(l.text)===
  canonicalText(originals.get(l.token_start+':'+l.token_end)?.text??'')).length;
const windows=investigatorWindows(point,{checkpointTokens:every,spanTokens:span});
const result={source:{path:data.file,file_hash:data.file_sha256,
  tokens:data.token_count,pages:data.page_count,
  data_origin:'layout_parser_with_explicit_geometry'},config:{width,checkpointTokens:every,spanTokens:span},
  outputs:{source_points:point.length,source_line_candidates:data.entries.length,
    fragments:observations.length,positive_join_decisions:stage1.continuity_decisions.length,
    true_source_joins:stage1.continuity_decisions.filter(x=>x.join_proposed).length,
    distinct_source_line_pairs:data.entries.length-1,
    distinct_pairs_kept_separate:distinct,
    reconstructed_lines:stage1.lines.length,exact_source_matches:textMatches,
    source_label_mapped_to_provisional_graph:stage2.filter(x=>x.status==='speaker_proposed').length,
    unresolved_speaker:stage2.filter(x=>x.status!=='speaker_proposed').length,
    graph_investigator_windows:windows.length,
    laya_fallback_calls:fallbackContinuity+fallbackSpeaker,
    canonical_writes:0},
  caveat:'Only structured PDF cues and provisional source-derived speaker IDs; no autonomous Laya candidate discovery, real Story Atom graph read or canonical write.'};
writeFileSync(out,JSON.stringify(result,null,2));
console.log('EVIDENCE_FIRST_EVAL '+JSON.stringify(result));
