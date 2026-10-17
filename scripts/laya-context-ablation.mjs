import {readFileSync,writeFileSync} from 'node:fs';
import {exposureEvidence} from '../src/core/laya/context.js';
import {createBoundlessClient} from '../src/core/laya/boundless.js';
const fixture=process.argv[2], output=process.argv[3];
if(!fixture||!output)throw Error('Usage: node scripts/laya-context-ablation.mjs FIXTURE.json OUTPUT.json');
const data=JSON.parse(readFileSync(fixture,'utf8'));
const source={sourceId:'julie-experiment-ablation',revision:data.file_sha256,text:data.source_text};
const corpus=[...source.text.matchAll(/\S+/g)].map(m=>m[0]);
const tags=new Uint8Array(corpus.length);
for(const e of data.entries)for(let i=e.token_start;i<e.token_end;i++)tags[i]=1;
function label(from,to){let count=0;for(let i=from;i<to;i++)count+=tags[i];return count/(to-from)}
const eligible={positive:[],negative:[]};
for(let center=35;center<corpus.length-35;center+=13){
 const a=Math.floor(center/15)*15,b=Math.floor(center/25)*25;
 const r15=label(a,Math.min(a+15,corpus.length)),r25=label(b,Math.min(b+25,corpus.length));
 if(r15>=0.7&&r25>=0.7)eligible.positive.push(center);
 else if(r15===0&&r25===0)eligible.negative.push(center);
}
function evenly(items,n){return Array.from({length:Math.min(n,items.length)},(_,i)=>items[Math.floor((i+0.5)*items.length/n)]);}
const cases=[...evenly(eligible.positive,25).map(center=>({center,expected:1})),
            ...evenly(eligible.negative,25).map(center=>({center,expected:0}))];
if(cases.length!==50)throw Error('ablation_cases_missing '+cases.length);
const params=[{width:15,overlap:0},{width:15,overlap:10},
 {width:25,overlap:0},{width:25,overlap:10}];
const prepared=new Map();
for(const k of params)prepared.set(k.width+':'+k.overlap,
 exposureEvidence(source,{width:k.width,warmupTokens:k.overlap,cooldownTokens:k.overlap}));
const client=createBoundlessClient({apiKey:process.env.BOUNDLESS_API_KEY,timeoutMs:16000});
const jobs=params.flatMap(config=>cases.map(({center,expected})=>({config,center,expected})));
let cursor=0,completed=0,requests=0;
const outcomes=Array(jobs.length);
async function one(job){
 const {width,overlap}=job.config;
 const p=prepared.get(width+':'+overlap)[Math.floor(job.center/width)];
 const {context,evidence,point}=p;
 const old=source.text.slice(context.char_start,evidence.char_start).trim();
 const after=source.text.slice(evidence.char_end,context.char_end).trim();
 const state='READ THE FOLLOWING EXCERPT. ONLY THE SECTION CALLED TARGET IS UNDER TEST. The BEFORE and AFTER sections provide context but must not count as TARGET evidence.\n'+
   'BEFORE: '+old+'\nTARGET: '+evidence.text+'\nAFTER: '+after;
 const questions={speech:{type:'noul',
 instructions:'Within TARGET itself, are actual words spoken by a character present (rather than only a character heading, narration, or screenplay action)?'}};
 try{
  const answers=await client.decide({state,questions});
  requests++;
  return {width,overlap,expected:job.expected,center:job.center,
    score:answers.speech?.noul??null,
    evidence_span:[point.token_start,point.token_end]};
 }catch(e){requests++;return {width,overlap,expected:job.expected,
  center:job.center,score:null,error:e.message};}
}
async function worker(){while(true){let i=cursor++;if(i>=jobs.length)return;
 outcomes[i]=await one(jobs[i]);completed++;if(completed%50===0)
 console.log('ABLATION_PROGRESS '+JSON.stringify({done:completed,total:jobs.length,requests}));}}
await Promise.all(Array.from({length:4},worker));
function summarize(k){
 const rs=outcomes.filter(x=>x.width===k.width&&x.overlap===k.overlap);
 const good=rs.filter(x=>typeof x.score==='number');
 const pos=good.filter(x=>x.expected===1),neg=good.filter(x=>x.expected===0);
 const auc=pos.length&&neg.length?(
 pos.reduce((a,p)=>a+neg.reduce((sum,n)=>sum+(p.score>n.score?1:p.score===n.score?0.5:0),0),0)/
 (pos.length*neg.length)):null;
 const threshold=t=>{let tp=pos.filter(x=>x.score>=t).length,
 fp=neg.filter(x=>x.score>=t).length;
 return {TP:tp,FN:pos.length-tp,FP:fp,TN:neg.length-fp,
   balanced_accuracy:+((tp/pos.length+(neg.length-fp)/neg.length)/2).toFixed(4)};
 };
 return {width:k.width,overlap:k.overlap,positive_count:pos.length,
 negative_count:neg.length,errors:rs.length-good.length,
 auc:auc===null?null:+auc.toFixed(4),
 scores:{dialogue_mean:mean(pos),non_dialogue_mean:mean(neg)},
 threshold_050:threshold(0.5),threshold_070:threshold(0.7)};
}
function mean(a){return a.length?+(a.reduce((t,x)=>t+x.score,0)/a.length).toFixed(4):null;}
const summary={source:data.file,sha256:data.file_sha256,
 mode:'raw screenplay text, target slice only, model predicted dialogue presence',
 sample_selection:'25 positive+25 negative token centers; same centers for each configuration, label same at widths 15 and 25',
 jobs:jobs.length,live_requests:requests,model:'convaiinnovations/laya',
 results:params.map(summarize)};
writeFileSync(output,JSON.stringify({summary,outcomes},null,2));
console.log('CONTEXT_ABLATION '+JSON.stringify(summary));
