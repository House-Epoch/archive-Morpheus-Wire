// Cast presence only. Live paired comparison of choice criteria, with/without exact lead directive.
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {chunkIntoTemporalPoints} from '../src/pregraph/beat_chunker.js';
import {boundlessKey} from '../src/pipeline/real_graph.js';
const key=boundlessKey();if(!key)throw Error('No Boundless key');
const ep=process.env.BOUNDLESS_SYSTEMONE_URL||'https://api.inference.boundless.network/v1/systemone';
const k=JSON.parse(readFileSync('data/answer_keys/tierA_draft.json','utf8'));
const points=Object.fromEntries(chunkIntoTemporalPoints(readFileSync(k.source,'utf8')).map(p=>[p.tp_id,p.source_slice.text]));
const directive='NAME. PERSON. PEOPLE. IDENTITY.';
const question={type:'choice',instructions:'Identify whether a person is present.',criteria:{person:'A human individual is mentioned, speaks, or acts.',none:'No human individual is present or mentioned.'}};
const jobs=Object.entries(k.labels).filter(([,v])=>typeof v.cast==='boolean').flatMap(([tp,v])=>['choice_plain','choice_leading'].map(variant=>({tp,truth:v.cast,variant,state:(variant==='choice_leading'?directive+'\n\n':'')+points[tp],question})));
const rows=new Array(jobs.length);let next=0;const start=Date.now();
await Promise.all(Array.from({length:8},async()=>{while(next<jobs.length){const i=next++,j=jobs[i],t=Date.now();let score=null,error=null,probabilities=null;
try{const r=await fetch(ep,{method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify({model:'convaiinnovations/laya',state:j.state,questions:{q:j.question}})});if(!r.ok)throw Error('HTTP '+r.status);probabilities=(await r.json())?.answers?.q?.probabilities;if(typeof probabilities?.person!=='number')throw Error('Missing person probability');score=probabilities.person;}catch(e){error=String(e);}
rows[i]={...j,score,probabilities,error,latency_ms:Date.now()-t};}}));
const summary={};for(const v of ['choice_plain','choice_leading']){const a=rows.filter(r=>r.variant===v),ok=a.filter(r=>r.score!==null),pos=ok.filter(r=>r.truth);summary[v]={calls:a.length,errors:a.length-ok.length,correct:ok.filter(r=>(r.score>=0.5)===r.truth).length,checked:ok.length,positive_hits:pos.filter(r=>r.score>=0.5).length,positive_total:pos.length,false_alarms:ok.filter(r=>!r.truth&&r.score>=0.5).length};}
mkdirSync('records/.build',{recursive:true});const path='records/.build/laya_person_choice_'+Date.now()+'.json';writeFileSync(path,JSON.stringify({question:'Does leading NAME. PERSON. PEOPLE. IDENTITY. improve LAYA choice-based person-presence classification?',answer_key_status:k.status,directive,question_verbatim:question,threshold:0.5,summary,wall_ms:Date.now()-start,rows},null,2));console.log(JSON.stringify({path,summary,wall_ms:Date.now()-start}));if(rows.some(r=>r.error))process.exitCode=1;
