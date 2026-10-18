// Cast-only paired live LAYA prompt experiment. Exact prompts and responses preserved.
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {chunkIntoTemporalPoints} from '../src/pregraph/beat_chunker.js';
import {boundlessKey} from '../src/pipeline/real_graph.js';
const key=boundlessKey(), ep=process.env.BOUNDLESS_SYSTEMONE_URL||'https://api.inference.boundless.network/v1/systemone';
if(!key) throw new Error('Missing Boundless key; no offline fallback');
const answer=JSON.parse(readFileSync('data/answer_keys/tierA_draft.json','utf8'));
const points=Object.fromEntries(chunkIntoTemporalPoints(readFileSync(answer.source,'utf8')).map(x=>[x.tp_id,x]));
const q={type:'noul',instructions:'Is a person present in this passage?'};
const directive='NAME. PERSON. PEOPLE. IDENTITY.';
const jobs=Object.entries(answer.labels).filter(([,v])=>typeof v.cast==='boolean').flatMap(([tp,v])=>['baseline','directive'].map(variant=>({tp,truth:v.cast,variant,state:variant==='baseline'?points[tp].source_slice.text:directive+'\n\n'+points[tp].source_slice.text,question:q})));
let cursor=0;const rows=new Array(jobs.length),started=Date.now();
await Promise.all(Array.from({length:8},async()=>{while(cursor<jobs.length){const i=cursor++,j=jobs[i],t=Date.now();let score=null,error=null;
try{const r=await fetch(ep,{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify({model:'convaiinnovations/laya',state:j.state,questions:{q:j.question}})});if(!r.ok)throw Error('HTTP '+r.status);const a=(await r.json())?.answers?.q?.noul;if(typeof a!=='number')throw Error('Missing numeric noul');score=a;}catch(e){error=String(e);}
rows[i]={...j,score,error,latency_ms:Date.now()-t};}}));
const summary={};for(const v of ['baseline','directive']){const a=rows.filter(x=>x.variant===v),ok=a.filter(x=>x.score!==null),correct=ok.filter(x=>(x.score>=0.5)===x.truth);summary[v]={calls:a.length,errors:a.length-ok.length,correct:correct.length,checked:ok.length,accuracy:ok.length?correct.length/ok.length:null,positive_recall:ok.filter(x=>x.truth).length?ok.filter(x=>x.truth&&x.score>=0.5).length/ok.filter(x=>x.truth).length:null,false_alarms:ok.filter(x=>!x.truth&&x.score>=0.5).length};}
mkdirSync('records/.build',{recursive:true});const path='records/.build/laya_name_directive_'+Date.now()+'.json';writeFileSync(path,JSON.stringify({question:'Does NAME. PERSON. PEOPLE. IDENTITY. as the first state text improve cast-presence detection?',answer_key_status:answer.status,question_verbatim:q,directive_verbatim:directive,threshold:0.5,wall_ms:Date.now()-started,summary,rows},null,2));console.log(JSON.stringify({path,summary,wall_ms:Date.now()-started}));if(rows.some(x=>x.error))process.exitCode=1;
