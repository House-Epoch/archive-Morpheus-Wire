#!/usr/bin/env node
import {readFileSync,writeFileSync,mkdirSync,appendFileSync} from 'node:fs';
import {join} from 'node:path';
import {createExposure,microContext} from '../src/core/laya/v2/exposure.js';
import {createDecisionClient} from '../src/core/laya/v2/decisions.js';
import {SPECIFICATION,digest} from '../src/core/laya/v2/schema.js';
import {ResearchJournal} from '../src/core/laya/v2/journal.js';
const [sourcePath,indexPath,previousDirectory,out]=process.argv.slice(2);
if(!out)throw Error('Usage: SOURCE.txt INDEX.json PREVIOUS_RUN_DIR OUT_DIR (uses BOUNDLESS_API_KEY; 100 requests max plus retries)');
mkdirSync(out,{recursive:true});
const previous=JSON.parse(readFileSync(join(previousDirectory,'run.json'),'utf8'));
const source={project_id:previous.project_id,id:previous.source_id,revision:previous.source_revision,text:readFileSync(sourcePath,'utf8')};
const index=JSON.parse(readFileSync(indexPath,'utf8')),exposure=createExposure(source,index);
const scores=JSON.parse(readFileSync(join(previousDirectory,'dialogue-presence-scores.json'),'utf8'));
const choose=a=>Array.from({length:Math.min(25,a.length)},(_,i)=>a[Math.floor((i+.5)*a.length/Math.min(25,a.length))]);
const selected=[...choose(scores.filter(x=>x.expected===1)),...choose(scores.filter(x=>x.expected===0))];
const journal=new ResearchJournal(join(out,'journal'),{project_id:source.project_id,run_id:'prompt-study-v2',source_sha256:index.source_sha256,config_sha256:digest({sample:selected.map(x=>x.point_id),protocol:1})});
const client=createDecisionClient({apiKey:process.env.BOUNDLESS_API_KEY,journal,minIntervalMs:300,maxRequests:500,onAttempt:r=>appendFileSync(join(out,'attempts.jsonl'),JSON.stringify(r)+'\n')});
const results=[];
for(const record of selected){
 const slice=exposure.slices.find(s=>s.id===record.point_id),ctx=microContext(source,index,slice);
 const state='BEFORE (context):\n'+ctx.before+'\nTARGET:\n'+ctx.target+'\nAFTER (context):\n'+ctx.after;
 const binary=await client.decide({state,questions:{speech:{type:'noul',instructions:'Does TARGET contain words spoken by a character?'}},max_len:1024});
 const categorical=await client.decide({state,questions:{kind:{type:'choice',instructions:'Classify TARGET only, using BEFORE and AFTER for context.',criteria:{dialogue:'Words said aloud by a character.',not_dialogue:'Narration, physical action, character heading, or scene description, with no spoken words.',unresolved:'Cannot decide whether the words are spoken from the available context.'}}},max_len:1024});
 results.push({...record,baseline_probability:record.p,binary_probability:binary.speech.noul,choice:categorical.kind.choice,choice_probabilities:categorical.kind.probabilities});
}
const threshold=(field,t)=>({tp:results.filter(r=>r.expected&&r[field]>=t).length,fn:results.filter(r=>r.expected&&r[field]<t).length,fp:results.filter(r=>!r.expected&&r[field]>=t).length,tn:results.filter(r=>!r.expected&&r[field]<t).length});
const summary={specification_sha256:SPECIFICATION.source_sha256,source_sha256:index.source_sha256,sample_points:selected.map(x=>x.point_id),positive:results.filter(r=>r.expected).length,negative:results.filter(r=>!r.expected).length,
 baseline_at_050:threshold('baseline_probability',.5),short_binary_at_050:threshold('binary_probability',.5),
 categorical:{tp:results.filter(r=>r.expected&&r.choice==='dialogue').length,fn:results.filter(r=>r.expected&&r.choice==='not_dialogue').length,fp:results.filter(r=>!r.expected&&r.choice==='dialogue').length,tn:results.filter(r=>!r.expected&&r.choice==='not_dialogue').length,abstentions:results.filter(r=>r.choice==='unresolved').length},
 provider:{attempts:client.statistics.attempts,successes:client.statistics.successes,errors:client.statistics.errors,input_tokens:client.statistics.input_tokens},
 limitations:['Same-source exploratory sample, not a held-out generalization claim.','Question wording, explicit negative criteria and state serialization changed together; causal attribution is not isolated.','All three methods see the same authoritative 25-token core and 10+10 context.','No graph or source observation is pruned or promoted.']};
writeFileSync(join(out,'results.json'),JSON.stringify({summary,results},null,2));console.log('PROMPT_STUDY '+JSON.stringify(summary));
