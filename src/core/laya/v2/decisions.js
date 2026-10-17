import {A1_TYPES,A2_TYPES,SPATIAL_PRIMITIVES,MACRO_ENUMS,requireThat,freezeDeep,digest} from './schema.js';

export const ENDPOINT='https://api.inference.boundless.network/v1/systemone';
export const MODEL='convaiinnovations/laya';
// Source labels are data, not executable instructions. Answer spaces are fixed
// enums and no returned label is accepted unless it was in this exact request.
const DESCRIPTIONS={characters:'An acting person or being is mentioned in TARGET.',locations:'A physical place or location is mentioned in TARGET.',
 props:'A tangible object is mentioned in TARGET.',dialogue:'TARGET contains words actually spoken by a character, not merely a speaker heading or prose description of talking.',
 movement:'TARGET explicitly describes a physical action or movement.',sound:'TARGET explicitly contains music, a noise, or another sound.',
 wardrobe:'TARGET explicitly describes worn clothing or its condition.',color:'TARGET explicitly names a color or chromatic lighting.',ambience:'TARGET explicitly names weather, lighting, time of day, or surrounding sensory activity.',
 camera:'TARGET explicitly specifies shot, lens, camera angle, or framing.',factions:'TARGET mentions a group, alliance, family, or organization.',
 story_time:'TARGET explicitly marks a telling-order change, such as FLASHBACK, LATER or MEANWHILE.'};
const SPATIAL_DESCRIPTIONS={ENTER:'An entity enters a location.',EXIT:'An entity exits a location.',AT_ANCHOR:'An entity is at a named anchor or zone.',
 MOVE_TOWARD:'An entity moves toward a named target or zone.',MOVE_AWAY:'An entity moves away from a named target or zone.',
 ON_SURFACE:'An object or person is explicitly on a surface.',INSIDE_CONTAINER:'An object or person is explicitly inside a container.',ADJACENT_TO:'Entities or places are explicitly next to one another.'};
export function microQuestions(){return Object.fromEntries([...A1_TYPES,...A2_TYPES].map(t=>[t,{type:'noul',instructions:DESCRIPTIONS[t],criteria:{true:'Explicitly supported inside TARGET.',false:'Absent from TARGET, or appears only in BEFORE or AFTER.'}}]).concat(
 SPATIAL_PRIMITIVES.map(r=>['spatial_'+r,{type:'noul',instructions:'Inside TARGET: '+SPATIAL_DESCRIPTIONS[r],criteria:{true:'The spatial relation is explicit in TARGET.',false:'No such relation is explicit in TARGET.'}}])));}
export function macroQuestions(){return Object.fromEntries(Object.entries(MACRO_ENUMS).map(([kind,values])=>[kind,{type:'choice',
 instructions:`Which ${kind} category is best supported by the source window? Choose unresolved when evidence is insufficient.`,
 criteria:Object.fromEntries([...values.map(v=>[v,v.replaceAll('_',' ')]),['unresolved','The source does not establish a category.']])}]).concat([
 ['narrative_voice',{type:'choice',instructions:'Which surface narration style is supported?',criteria:{prose:'Narrative prose and descriptive sentences.',screenplay:'Screenplay headings and dialogue formatting.',conversational:'Conversation or transcript.',unresolved:'Insufficient evidence.'}}]
 ]));}
export function validateAnswers(answers,questions){
 requireThat(answers&&typeof answers==='object'&&!Array.isArray(answers),'ANSWERS_INVALID');
 const result={};
 for(const [key,q] of Object.entries(questions)){
  const a=answers[key];requireThat(a&&typeof a==='object','ANSWER_MISSING',{key});
  if(q.type==='noul')requireThat(typeof a.noul==='number'&&Number.isFinite(a.noul)&&a.noul>=0&&a.noul<=1,'NOUL_OUT_OF_RANGE',{key});
  if(q.type==='choice'){
    requireThat(Object.hasOwn(q.criteria,a.choice),'CHOICE_OUTSIDE_ENUM',{key});
    requireThat(a.probabilities&&typeof a.probabilities==='object','CHOICE_PROBABILITIES_REQUIRED');
    for(const [option,p] of Object.entries(a.probabilities))requireThat(Object.hasOwn(q.criteria,option)&&Number.isFinite(p)&&p>=0&&p<=1,'CHOICE_PROBABILITY_INVALID');
  }
  if(q.type==='score')requireThat(Number.isFinite(a.score)&&a.score>=0&&a.score<=q.criteria.length-1,'ORDINAL_SCORE_INVALID');
  result[key]=structuredClone(a);
 }
 return freezeDeep(result);
}
export function createDecisionClient({apiKey,fetchImpl=globalThis.fetch,maxRequests=5000,timeoutMs=20000,retries=5,minIntervalMs=200,onAttempt=()=>{},journal=null,sleep=ms=>new Promise(r=>setTimeout(r,ms))}={}){
 requireThat(typeof apiKey==='string'&&apiKey.trim(),'BOUNDLESS_KEY_REQUIRED');
 requireThat(Number.isSafeInteger(maxRequests)&&maxRequests>0,'INVALID_REQUEST_BUDGET');
 requireThat(Number.isSafeInteger(minIntervalMs)&&minIntervalMs>=0&&typeof onAttempt==='function','INVALID_PACING');
 let admission=Promise.resolve(),lastStart=0;
 async function pace(){const next=admission.then(async()=>{const wait=Math.max(0,lastStart+minIntervalMs-Date.now());if(wait)await sleep(wait);lastStart=Date.now();});admission=next.catch(()=>{});await next;}
 const statistics={attempts:0,successes:0,errors:0,input_tokens:0,cache_hits:0,requests:[]};
 return {statistics,async decide({state,questions,max_len=1024,signal}){
   requireThat(Number.isSafeInteger(max_len)&&max_len>=1&&max_len<=8192,'INVALID_PROVIDER_TOKEN_BUDGET');
   requireThat(questions&&Object.keys(questions).length,'QUESTIONS_REQUIRED');
   const input={model:MODEL,state,questions,max_len};const key='decision:'+digest(input);
   const cached=journal?.get(key,input);if(cached){statistics.cache_hits++;return cached.answers;}
   let last;
   for(let attempt=0;attempt<=retries;attempt++){
    requireThat(statistics.attempts<maxRequests,'REQUEST_BUDGET_EXHAUSTED');statistics.attempts++;
    if(signal?.aborted)throw signal.reason??new Error('aborted');
    await pace();const begun=Date.now();let response;
    try{
      response=await fetchImpl(ENDPOINT,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+apiKey},
        body:JSON.stringify(input),signal:signal?AbortSignal.any([signal,AbortSignal.timeout(timeoutMs)]):AbortSignal.timeout(timeoutMs)});
      if(!response.ok){const retryable=[429,502,503,504].includes(response.status);last=new Error('BOUNDLESS_HTTP_'+response.status);
        statistics.errors++;
        const h=response.headers?.get?.('retry-after'),seconds=Number(h),until=Date.parse(h??'');
        const wait=Number.isFinite(seconds)&&h?Math.max(0,seconds*1000):Number.isFinite(until)?Math.max(0,until-Date.now()):Math.min(60000,1000*2**attempt);
        onAttempt({request_hash:key,status:response.status,attempt:attempt+1,retry_after:h??null,
          rate_limit:response.headers?.get?.('ratelimit')??null,rate_limit_policy:response.headers?.get?.('ratelimit-policy')??null,
          request_id:response.headers?.get?.('x-request-id')??null,wait_ms:retryable&&attempt<retries?wait:0});
        if(retryable&&attempt<retries){await sleep(wait);continue;}
        throw last;
      }
      const body=await response.json(),answers=validateAnswers(body.answers,questions);
      const receipt={answers,model:body.model??MODEL,input_tokens:body.usage?.input_tokens??0,output_tokens:body.usage?.output_tokens??0,
        request_id:response.headers?.get?.('x-request-id')??null,elapsed_ms:Date.now()-begun};
      onAttempt({request_hash:key,status:response.status,input_tokens:receipt.input_tokens,request_id:receipt.request_id,elapsed_ms:receipt.elapsed_ms});
      statistics.successes++;statistics.input_tokens+=receipt.input_tokens;statistics.requests.push({request_hash:digest(input),input_tokens:receipt.input_tokens,request_id:receipt.request_id,elapsed_ms:receipt.elapsed_ms});
      journal?.put(key,input,receipt);return answers;
    }catch(e){last=e;if(response?.ok||response && ![429,502,503,504].includes(response.status)||attempt===retries)throw e;
      await sleep(300*(attempt+1));}
   }
   throw last;
 }};
}
// A numerical threshold is an experimental policy, not mathematical evidence.
export function interpretNoul(probability,{yes=.8,no=.2,calibrated=false}={}){
 requireThat(Number.isFinite(probability)&&probability>=0&&probability<=1&&yes>no,'INVALID_DECISION_POLICY');
 return {probability,proposed:probability>=yes?'yes':probability<=no?'no':'null',calibrated,canonical_write_eligible:false};
}
