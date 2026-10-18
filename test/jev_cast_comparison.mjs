// Cast-only controlled comparison. No mock results, no secret logging.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs';
import {chunkIntoTemporalPoints} from '../src/pregraph/beat_chunker.js';
import {boundlessKey} from '../src/pipeline/real_graph.js';
const env=existsSync('.env')?readFileSync('.env','utf8'):'';
const fromEnv=n=>process.env[n]||env.match(new RegExp('^'+n+'\\s*=\\s*([^\\r\\n#]+)','m'))?.[1]?.trim().replace(/^["']|["']$/g,'');
const jevKey=fromEnv('TYPESAFE_API_KEY')||fromEnv('TYPE_SAFE_API'),layaKey=boundlessKey();
if(!jevKey||!layaKey)throw Error('Missing TYPESAFE_API_KEY or Boundless key. No calls made.');
const JEV=process.env.TYPESAFE_API_URL||'https://api.typesafe.ai/v1/systemone';
const LAYA=process.env.BOUNDLESS_SYSTEMONE_URL||'https://api.inference.boundless.network/v1/systemone';
const key=JSON.parse(readFileSync('data/answer_keys/tierA_draft.json','utf8'));
const points=chunkIntoTemporalPoints(readFileSync(key.source,'utf8'));
const question={type:'choice',instructions:'Identify whether a person is present, speaking, acting, described, addressed, or mentioned by name in this passage.',criteria:{person:'A person is present, speaking, acting, described, addressed, or mentioned by name.',none:'No person is present, speaking, acting, described, addressed, or mentioned by name.'}};
const jobs=points.flatMap(p=>['LAYA','JEV'].map(model=>({model,tp:p.tp_id,state:p.source_slice.text,question})));
let next=0;const rows=new Array(jobs.length),start=Date.now();
await Promise.all(Array.from({length:8},async()=>{while(next<jobs.length){const i=next++,j=jobs[i],t=Date.now(),isJev=j.model==='JEV';let score=null,error=null,probabilities=null;
try{const r=await fetch(isJev?JEV:LAYA,{method:'POST',headers:{Authorization:'Bearer '+(isJev?jevKey:layaKey),'Content-Type':'application/json'},body:JSON.stringify({model:isJev?'jev-latest':'convaiinnovations/laya',state:j.state,questions:{presence:j.question}}),signal:AbortSignal.timeout(30000)});if(!r.ok)throw Error('HTTP '+r.status);const body=await r.json();probabilities=body?.answers?.presence?.probabilities;score=probabilities?.person;if(typeof score!=='number')throw Error('Missing person probability');}catch(e){error=String(e);}
rows[i]={...j,score,probabilities,error,latency_ms:Date.now()-t};}}));
const thresholds=[0.2,0.3,0.4,0.5],summary={};for(const model of ['LAYA','JEV']){const r=rows.filter(x=>x.model===model);summary[model]={calls:r.length,errors:r.filter(x=>x.error).length,positive_points:Object.fromEntries(thresholds.map(th=>[th,r.filter(x=>x.score!==null&&x.score>=th).length])),keyed:Object.fromEntries(thresholds.map(th=>{const s=r.filter(x=>typeof key.labels[x.tp]?.cast==='boolean'&&x.score!==null);return [th,{checked:s.length,correct:s.filter(x=>(x.score>=th)===key.labels[x.tp].cast).length,false_alarms:s.filter(x=>!key.labels[x.tp].cast&&x.score>=th).length}]}))};}
mkdirSync('records/.build',{recursive:true});const path='records/.build/jev_laya_cast_'+Date.now()+'.json';writeFileSync(path,JSON.stringify({question:'JEV vs LAYA character-presence on identical 245 source slices',answer_key_status:key.status,question_verbatim:question,model_endpoint:{JEV,LAYA},summary,wall_ms:Date.now()-start,rows},null,2));console.log(JSON.stringify({path,summary,wall_ms:Date.now()-start}));if(rows.some(x=>x.error))process.exitCode=1;
