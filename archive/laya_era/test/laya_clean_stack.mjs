// Clean cast-only LAYA decision stack: detect -> select neutral source token -> validate -> completeness.
// Runs ONLY under sealed launcher. Never loads answer keys, prior runs, cast registries, or formatted hints.
import {writeFileSync} from 'node:fs';
import {sealedSource,sealedOut} from '../src/sealed/harness.mjs';
import {chunkIntoTemporalPoints} from '../src/pregraph/beat_chunker.js';

const source=sealedSource();
const points=chunkIntoTemporalPoints(source);
const endpoint='https://api.inference.boundless.network/v1/systemone';
const model='convaiinnovations/laya';
const cut=0.5, maxNames=3, batchSize=15, concurrency=8;
let calls=0, errors=0;
const qN=(instructions)=>({type:'noul',instructions});
async function ask(text,question){
  calls++;
  try{
    const resp=await fetch(endpoint,{method:'POST',headers:{Authorization:'Bearer '+process.env.BOUNDLESS_API_KEY,'Content-Type':'application/json'},body:JSON.stringify({model,state:text,questions:{q:question}}),signal:AbortSignal.timeout(30000)});
    if(!resp.ok){errors++;return {error:'HTTP '+resp.status};}
    const body=await resp.json(),a=body?.answers?.q;
    if(!a){errors++;return {error:'Missing typed answer'};}
    return {answer:a};
  }catch(e){errors++;return {error:String(e?.message||e)};}
}
function candidates(text){return text.split(/\s+/).filter(Boolean).map((word,i)=>({word,i}));}
async function pick(text,all,used){
  const rest=all.filter(w=>!used.has(w.i));
  let best=null, examined=0;
  for(let i=0;i<rest.length;i+=batchSize){
    const group=rest.slice(i,i+batchSize);
    const criteria=Object.fromEntries(group.map(w=>['w'+w.i,w.word]));
    criteria.NONE='No listed word identifies a person in this passage.';
    const result=await ask(text,{type:'choice',instructions:'Which listed source word, if any, most clearly names or identifies a person in this passage?',criteria});
    if(result.error)return {error:result.error};
    const probs=result.answer.probabilities;
    if(!probs||typeof probs.NONE!=='number'){errors++;return {error:'Missing choice probabilities'};}
    examined++;
    for(const c of group){
      const p=probs['w'+c.i];if(typeof p!=='number')continue;
      if(p>probs.NONE&&(!best||p>best.prob))best={word:c.word,i:c.i,prob:p,none:probs.NONE};
    }
  }
  return {best,examined};
}
async function examine(tp){
  const text=tp.source_slice.text, tokens=candidates(text),row={tp:tp.tp_id,presence:null,names:[],loops:0,complete:false,status:'ran'};
  const p=await ask(text,qN('Does this passage explicitly name, address, or refer to at least one person?'));
  if(p.error||typeof p.answer?.noul!=='number'){row.status='failed_presence';return row;}
  row.presence=p.answer.noul;
  if(row.presence<cut){row.complete=true;return row;}
  const used=new Set();
  for(let n=0;n<maxNames;n++){
    row.loops++;
    const selection=await pick(text,tokens,used);
    if(selection.error){row.status='failed_pick';return row;}
    if(!selection.best){row.status='no_supported_word';return row;}
    const c=selection.best;
    used.add(c.i);
    const v=await ask(text,qN('Does the exact source word "'+c.word+'" refer to a person in this passage?'));
    if(v.error||typeof v.answer?.noul!=='number'){row.status='failed_validation';return row;}
    if(v.answer.noul>=cut)row.names.push({word:c.word,position:c.i,pick_probability:c.prob,validation_probability:v.answer.noul});
    const found=row.names.map(x=>x.word).join(', ')||'none';
    const more=await ask(text,qN('Aside from previously considered words, does another distinct person reference remain in this passage? Selected person references: '+found));
    if(more.error||typeof more.answer?.noul!=='number'){row.status='failed_completeness';return row;}
    row.more_probability=more.answer.noul;
    if(row.more_probability<cut){row.complete=true;return row;}
  }
  row.status='cap_reached';
  return row;
}
const rows=new Array(points.length);let next=0;const started=Date.now();
await Promise.all(Array.from({length:concurrency},async()=>{while(next<points.length){const i=next++;rows[i]=await examine(points[i]);}}));
const statuses={};for(const r of rows)statuses[r.status]=(statuses[r.status]||0)+1;
const summary={source_chars:source.length,timepoints:points.length,calls,errors,duration_ms:Date.now()-started,positive_presence:rows.filter(r=>r.presence!==null&&r.presence>=cut).length,points_with_names:rows.filter(r=>r.names.length>0).length,name_assignments:rows.reduce((n,r)=>n+r.names.length,0),complete:rows.filter(r=>r.complete).length,statuses};
writeFileSync(sealedOut+'/result.json',JSON.stringify({schema:'storyatom.sealed-stack/v1',question:'Can live LAYA discover person names through detect, choice, independent validation and completeness without inherited context?',model,threshold:cut,max_names_per_point:maxNames,batch_size:batchSize,source_chars:source.length,timepoints:points.length,summary,rows},null,2));
console.log(JSON.stringify({summary}));
if(errors||rows.some(r=>r.status.startsWith('failed')))process.exitCode=1;
