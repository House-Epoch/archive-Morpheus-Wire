import { CONFIG, requireThat, digest, freezeDeep, canonicalJSON } from './schema.js';

// Token offsets are UTF-16 code units (String.slice coordinates), token IDs are
// real pinned-tokenizer IDs, never whitespace word counts masquerading as tokens.
export function validateTokenIndex(source, index) {
  requireThat(source && typeof source.text==='string' && typeof source.id==='string' && source.id && typeof source.revision==='string' && source.revision,'INVALID_SOURCE');
  requireThat(index?.source_sha256===digest(source.text),'TOKEN_SOURCE_MISMATCH');
  requireThat(typeof index.tokenizer_id==='string' && typeof index.tokenizer_revision==='string' && typeof index.tokenizer_sha256==='string','TOKENIZER_ID_REQUIRED');
  requireThat(Array.isArray(index.tokens),'TOKEN_INDEX_REQUIRED');
  let previousStart=-1, previousEnd=-1;
  for(const t of index.tokens){
    requireThat(Number.isSafeInteger(t.id) && Number.isSafeInteger(t.start) && Number.isSafeInteger(t.end) && t.start>=0 && t.end>t.start && t.end<=source.text.length,'INVALID_TOKEN_OFFSET');
    requireThat(t.start>=previousStart && t.end>=previousEnd,'NONMONOTONIC_TOKEN_OFFSETS');
    previousStart=t.start;previousEnd=t.end;
  }
  return index;
}
export function createExposure(source,index) {
  validateTokenIndex(source,index);
  const n=index.tokens.length, fingerprint=digest({source_id:source.id,source_revision:source.revision,source_hash:index.source_sha256,
    tokenizer:index.tokenizer_sha256,config:CONFIG.version,width:CONFIG.coreTokens,overlap:[CONFIG.warmupTokens,CONFIG.cooldownTokens]});
  const slices=[];
  for(let start=0;start<n;start+=CONFIG.coreTokens){
    const end=Math.min(n,start+CONFIG.coreTokens),warm=Math.max(0,start-CONFIG.warmupTokens),cool=Math.min(n,end+CONFIG.cooldownTokens);
    const ordinal=slices.length;
    slices.push({id:`T${ordinal+1}`,ordinal,token_start:start,token_end:end,warmup_start:warm,cooldown_end:cool,
      raw_text:source.text.slice(index.tokens[start].start,index.tokens[end-1].end)});
  }
  return freezeDeep({fingerprint,source_id:source.id,source_revision:source.revision,source_sha256:index.source_sha256,
    tokenizer_id:index.tokenizer_id,tokenizer_revision:index.tokenizer_revision,tokenizer_sha256:index.tokenizer_sha256,
    token_count:n,slices});
}
export function sourceWindow(source,index,start,end,width=CONFIG.investigatorMaxTokens) {
  requireThat(index?.source_sha256===digest(source.text),'TOKEN_SOURCE_MISMATCH');
  requireThat(Number.isSafeInteger(start)&&Number.isSafeInteger(end)&&start>=0&&end>start&&end<=index.tokens.length,'INVALID_EVIDENCE_SPAN');
  requireThat(Number.isSafeInteger(width)&&width>=end-start&&width<=8192,'WINDOW_CANNOT_CONTAIN_EVIDENCE');
  let a=Math.max(0,start-Math.floor((width-(end-start))/2)),b=Math.min(index.tokens.length,a+width);a=Math.max(0,b-width);
  const charStart=index.tokens[a].start,charEnd=index.tokens[b-1].end;
  return freezeDeep({source_id:source.id,source_revision:source.revision,source_sha256:index.source_sha256,
    token_start:a,token_end:b,char_start:charStart,char_end:charEnd,
    text:source.text.slice(charStart,charEnd),
    evidence:{token_start:start,token_end:end,char_start:index.tokens[start].start,char_end:index.tokens[end-1].end,
      text:source.text.slice(index.tokens[start].start,index.tokens[end-1].end)}});
}
export function microContext(source,index,slice) {
  const a=index.tokens[slice.warmup_start].start, b=index.tokens[slice.cooldown_end-1].end;
  const x=index.tokens[slice.token_start].start, y=index.tokens[slice.token_end-1].end;
  return freezeDeep({point_id:slice.id,token_start:slice.token_start,token_end:slice.token_end,
    before:source.text.slice(a,x),target:source.text.slice(x,y),after:source.text.slice(y,b)});
}

// Spec says "750 combined tokens (source + slices)". Count each consumed
// source token once, plus the re-encoded raw_text of each emitted slice once.
// Do not add 10+10 overfill to owned source spans. The tokenizer preprocessor
// supplies exact per-slice counts; missing counts are an error, never guessed.
export function scheduleCheckpoints(exposure,index) {
  requireThat(Array.isArray(index.slice_token_costs)&&index.slice_token_costs.length===exposure.slices.length,'EXACT_SLICE_COSTS_REQUIRED');
  let consumed=0,additive=0,nextHorizontal=CONFIG.horizontalCombinedTokens,nextMacro=CONFIG.macroSourceTokens;
  const events=[];
  exposure.slices.forEach((s,i)=>{
    const cost=index.slice_token_costs[i];requireThat(Number.isSafeInteger(cost)&&cost>=0,'INVALID_SLICE_COST');
    consumed=s.token_end;additive+=cost;
    while(consumed+additive>=nextHorizontal){
      events.push({id:`B@${nextHorizontal}`,tier:'B',trigger:nextHorizontal,through_point:s.id,
        through_token:consumed,source_tokens:consumed,slice_tokens:additive,combined_tokens:consumed+additive});
      nextHorizontal+=CONFIG.horizontalCombinedTokens;
    }
    while(consumed>=nextMacro){
      events.push({id:`C@${nextMacro}`,tier:'C',trigger:nextMacro,through_point:s.id,through_token:consumed,
        macro_start:Math.max(0,consumed-CONFIG.macroSourceTokens),source_tokens:consumed});
      nextMacro+=CONFIG.macroSourceTokens;
    }
  });
  if(exposure.slices.length) for(const tier of ['B','C']){
    const last=events.filter(e=>e.tier===tier).at(-1);
    if(last?.through_token!==consumed) events.push({id:`${tier}@EOF`,tier,trigger:null,through_point:exposure.slices.at(-1).id,
      through_token:consumed,source_tokens:consumed,slice_tokens:additive,combined_tokens:consumed+additive,
      macro_start:Math.max(0,consumed-CONFIG.macroSourceTokens),final_partial:true});
  }
  return freezeDeep(events);
}
export function verifyObservation(observation,source,index,exposure) {
  const s=exposure.slices.find(x=>x.id===observation.point_id);
  requireThat(s && observation.source_revision===source.revision && observation.source_id===source.id,'OBSERVATION_SCOPE_MISMATCH');
  requireThat(Number.isSafeInteger(observation.token_start)&&Number.isSafeInteger(observation.token_end)&&observation.token_start>=s.token_start&&observation.token_end<=s.token_end&&observation.token_end>observation.token_start,'OBSERVATION_OUTSIDE_CORE');
  const exact=source.text.slice(index.tokens[observation.token_start].start,index.tokens[observation.token_end-1].end);
  requireThat(observation.text===exact,'OBSERVATION_NOT_VERBATIM');
  return freezeDeep(observation);
}
