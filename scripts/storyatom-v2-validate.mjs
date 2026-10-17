#!/usr/bin/env node
import {readFileSync,writeFileSync,appendFileSync,mkdirSync} from 'node:fs';
import {resolve,join} from 'node:path';
import {CONFIG,SPECIFICATION,auditSpecification,digest,makeNode} from '../src/core/laya/v2/schema.js';
import {createExposure,sourceWindow} from '../src/core/laya/v2/exposure.js';
import {prepareLayoutObservations,skeletonNodeProposals} from '../src/core/laya/v2/layout-observations.js';
import {createDecisionClient,microQuestions} from '../src/core/laya/v2/decisions.js';
import {ResearchJournal} from '../src/core/laya/v2/journal.js';
import {runPregraph} from '../src/core/laya/v2/pipeline.js';
import {readinessGate} from '../src/core/laya/v2/promotion.js';

const argument=(name,fallback)=>{const i=process.argv.indexOf(name);return i<0?fallback:process.argv[i+1];};
const sourcePath=argument('--source',null),indexPath=argument('--index',null),layoutPath=argument('--layout',null),out=argument('--out',null);
if(!sourcePath||!indexPath||!layoutPath||!out)throw Error('Usage: --source TEXT --index TOKEN_INDEX --layout PDF_LAYOUT --out PRIVATE_DIRECTORY [--live]');
const live=process.argv.includes('--live');
mkdirSync(out,{recursive:true});
const layout=JSON.parse(readFileSync(layoutPath,'utf8')),index=JSON.parse(readFileSync(indexPath,'utf8'));
const source={project_id:'julie-v2-private-validation',id:'julie-revision-2.8',revision:layout.file_sha256,text:readFileSync(sourcePath,'utf8')};
const exposure=createExposure(source,index),prepared=prepareLayoutObservations(source,index,layout,exposure);
const adapterRevisions={recognizer:'pdf-layout-lexicon-v1',investigator:'packets-only-v1',beat:'unknown-similarities-v1',semantic:'host-pending-v1'};
const journal=new ResearchJournal(join(out,'journal'),{run_id:'master-v2-julie-'+(live?'live':'structural'),project_id:source.project_id,source_sha256:index.source_sha256,config_sha256:digest({spec:CONFIG,adapterRevisions,runtime:'master-v2-research-1'})});
const client=live?createDecisionClient({apiKey:process.env.BOUNDLESS_API_KEY,journal,maxRequests:10000,minIntervalMs:250,onAttempt:receipt=>appendFileSync(join(out,'provider-attempts.jsonl'),JSON.stringify({at:new Date().toISOString(),...receipt})+'\n')}):null;
const decide=live?client.decide.bind(client):async({questions})=>Object.fromEntries(Object.entries(questions).map(([k,q])=>[k,q.type==='noul'?{noul:.5}:{choice:'unresolved',probabilities:{unresolved:1}}]));
const allChar=prepared.observations.filter(o=>o.node_type==='characters');
const labels=[...new Set(allChar.map(o=>o.label))];
const standingGraph={project_id:source.project_id,revision:0,nodes:labels.map((label,i)=>makeNode('characters','source_label_'+i,{canonical_name:label,
  time_points:[...new Set(allChar.filter(o=>o.label===label).map(o=>o.point_id))],source:'provisional_pdf_labels'}))};
const started=Date.now();let checkpoints=0;
const result=await runPregraph({source,index,adapterRevisions,concurrency:2,recognizer:prepared.recognizer,decide,journal,
 getGraph:async()=>standingGraph,
 investigate:async({event,evidence})=>{
   checkpoints++;
   // This run validates transport, scheduling, observation conservation, and
   // packet shape. Identity/semantic decisions are NOT fabricated by a callback.
   return {proposals:evidence.map(e=>({operation:'review_candidate',observation_id:e.observation.id,
      source_window:[e.window.token_start,e.window.token_end],status:'awaiting_specialist_decision'})),
     unresolved_ids:evidence.map(e=>e.observation.id),acknowledged_ids:evidence.map(e=>e.observation.id),
     live_identity_decisions:0};
 },
 compareNeighbors:async({from,to})=>({scores:{},hardBoundary:/\b(FLASHBACK|FLASHFORWARD|MEANWHILE)\b/.test(to.raw_text)}),
 onProgress:p=>{if(p.points%150<16||p.points===p.total)console.log(JSON.stringify({stage:p.stage,points:p.points,total:p.total,live,elapsed_ms:Date.now()-started}));}
}).catch(error=>{writeFileSync(join(out,'last-failure.json'),JSON.stringify({code:error.code??error.message,elapsed_ms:Date.now()-started,provider:client?.statistics??null,resume_available:true},null,2));throw error;});
const candidates=skeletonNodeProposals(result,standingGraph);
const dialoguePoints=new Set(prepared.observations.filter(o=>o.node_type==='dialogue').map(o=>o.point_id));
const truth=result.flags.map(f=>({point_id:f.point_id,expected:dialoguePoints.has(f.point_id)?1:0,p:f.answers.dialogue.noul}));
const threshold=t=>({threshold:t,tp:truth.filter(r=>r.expected&&r.p>=t).length,fn:truth.filter(r=>r.expected&&r.p<t).length,
  fp:truth.filter(r=>!r.expected&&r.p>=t).length,tn:truth.filter(r=>!r.expected&&r.p<t).length});
const pos=truth.filter(r=>r.expected),neg=truth.filter(r=>!r.expected);
const auc=pos.length&&neg.length?pos.reduce((total,p)=>total+neg.reduce((n,q)=>n+(p.p>q.p?1:p.p===q.p?.5:0),0),0)/(pos.length*neg.length):null;
const unresolvedIds=new Set(result.investigations.flatMap(x=>x.unresolved_ids));
const summary={
 specification_sha256:SPECIFICATION.source_sha256,authority:'Uploaded master specification v2 supersedes earlier Figma/15-word experiments.',
 source:{pdf_sha256:layout.file_sha256,text_sha256:index.source_sha256,pages:layout.page_count,tokenizer_id:index.tokenizer_id,
   tokenizer_revision:index.tokenizer_revision,tokenizer_sha256:index.tokenizer_sha256,source_tokens:index.tokens.length,points:exposure.slices.length},
 config:CONFIG,live_laya_used:live,elapsed_ms:Date.now()-started,
 outputs:{micro_points:result.flags.length,micro_questions_per_point:Object.keys(microQuestions()).length,
   raw_observations:result.observations.length,node_proposals:candidates.nodes.length,
   horizontal_checkpoints:result.investigations.length,macro_checkpoints:result.macro_classifications.length,
   latest_graph_reads:result.graph_reads.length,unresolved_candidate_ids:unresolvedIds.size,
   provisional_beats:result.beats.beats.length,unknown_beat_boundaries:result.beats.unresolved_boundaries.length,canonical_writes:0},
 dialogue_presence:live?{positives:pos.length,negatives:neg.length,auc,thresholds:[.5,.7,.8].map(threshold)}:null,
 provider:client?{attempts:client.statistics.attempts,successes:client.statistics.successes,errors:client.statistics.errors,input_tokens:client.statistics.input_tokens,cache_hits:client.statistics.cache_hits}:null,
 spec_audit:auditSpecification(),
 limitations:[...prepared.limitations,
  'Whole-source Tier A and Tier C decision heads run live only with --live.',
  'Horizontal packets cover every candidate, but no identity resolution is performed by this harness.',
  'Unknown beat similarities remain unknown; conservative provisional beats are NOT human-validated beats.',
  'Tier D awaits the connected host LLM. The actual canonical graph/database is not read or written.',
  'Spatial state transition kernel is contract-tested; automatic extraction of spatial triples from this screenplay is not proven.'],
 promotion:readinessGate({specification_sha256:SPECIFICATION.source_sha256,contracts_passed:true,live_pregraph_accuracy_passed:false,recovery_passed:true}),
};
writeFileSync(join(out,'run.json'),JSON.stringify(result));writeFileSync(join(out,'candidate-graph.json'),JSON.stringify(candidates));
writeFileSync(join(out,'dialogue-presence-scores.json'),JSON.stringify(truth));writeFileSync(join(out,'summary.json'),JSON.stringify(summary,null,2));
console.log('V2_VALIDATION_SUMMARY '+JSON.stringify(summary));
