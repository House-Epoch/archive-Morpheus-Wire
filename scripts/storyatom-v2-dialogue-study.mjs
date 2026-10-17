#!/usr/bin/env node
import {readFileSync,writeFileSync,mkdirSync,appendFileSync} from 'node:fs';
import {join} from 'node:path';
import {investigateSpeechJoin} from '../src/core/laya/v2/investigators.js';
import {createDecisionClient} from '../src/core/laya/v2/decisions.js';
import {ResearchJournal} from '../src/core/laya/v2/journal.js';
import {SPECIFICATION,digest} from '../src/core/laya/v2/schema.js';
const [sourcePath,indexPath,previousDirectory,out]=process.argv.slice(2);
if(!out)throw Error('Usage: SOURCE.txt INDEX.json PREVIOUS_RUN_DIR OUT_DIR; bounded 60 live source-pair tests');
const previous=JSON.parse(readFileSync(join(previousDirectory,'run.json'),'utf8'));
const source={project_id:previous.project_id,id:previous.source_id,revision:previous.source_revision,text:readFileSync(sourcePath,'utf8')};
const index=JSON.parse(readFileSync(indexPath,'utf8'));
const speech=previous.observations.filter(o=>o.node_type==='dialogue').sort((a,b)=>a.token_start-b.token_start||a.token_end-b.token_end);
const positive=[],negative=[];
for(let i=1;i<speech.length;i++){
 const a=speech[i-1],b=speech[i],same=a.evidence_source.utterance_id===b.evidence_source.utterance_id;
 if(b.token_end-a.token_start>500)continue;
 if(same&&a.token_end===b.token_start)positive.push({from:a,to:b,expected:1});
 if(!same)negative.push({from:a,to:b,expected:0});
}
const sample=a=>Array.from({length:Math.min(30,a.length)},(_,i)=>a[Math.floor((i+.5)*a.length/Math.min(30,a.length))]);
const pairs=[...sample(positive),...sample(negative)];
mkdirSync(out,{recursive:true});
const journal=new ResearchJournal(join(out,'journal'),{run_id:'v2-source-dialogue-study',project_id:source.project_id,source_sha256:index.source_sha256,config_sha256:digest({version:1,pairs:pairs.map(p=>[p.from.id,p.to.id])})});
const client=createDecisionClient({apiKey:process.env.BOUNDLESS_API_KEY,journal,minIntervalMs:300,maxRequests:150,onAttempt:r=>appendFileSync(join(out,'attempts.jsonl'),JSON.stringify(r)+'\n')});
const results=[];
for(const pair of pairs){
 const r=await investigateSpeechJoin({...pair,source,index,decide:client.decide.bind(client)});
 results.push({from_id:pair.from.id,to_id:pair.to.id,from_point:pair.from.point_id,to_point:pair.to.point_id,expected:pair.expected,...r});
}
const summary={specification_sha256:SPECIFICATION.source_sha256,source_sha256:index.source_sha256,total:results.length,
 true_continuation_cases:results.filter(r=>r.expected).length,true_distinct_cases:results.filter(r=>!r.expected).length,
 positive_join_proposals:results.filter(r=>r.expected&&r.same_utterance===true).length,missed_true_joins:results.filter(r=>r.expected&&r.same_utterance===false).length,
 false_join_proposals:results.filter(r=>!r.expected&&r.same_utterance===true).length,correct_split_proposals:results.filter(r=>!r.expected&&r.same_utterance===false).length,
 abstentions:results.filter(r=>r.same_utterance===null).length,
 provider:{attempts:client.statistics.attempts,successes:client.statistics.successes,errors:client.statistics.errors,input_tokens:client.statistics.input_tokens},
 limitations:['Source fragments are seeded by PDF layout, not discovered independently by Laya.','One same-source stratified probe with uncalibrated .8/.2 decision cutoffs.','The model sees the whole 500-token source passage and exact occurrence spans. PDF gold labels are not sent in the questions.','This validates the reusable Tier B speech specialist in isolation, not an integrated canonical graph or the whole dialogue ladder.'],canonical_writes:0};
writeFileSync(join(out,'results.json'),JSON.stringify({summary,results},null,2));console.log('DIALOGUE_SPECIALIST_STUDY '+JSON.stringify(summary));
