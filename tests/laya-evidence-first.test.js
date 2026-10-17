import test from 'node:test';
import assert from 'node:assert/strict';
import { exposurePoints } from '../src/core/laya/clock.js';
import { exposureEvidence, investigatorWindows } from '../src/core/laya/context.js';
import {
  createEvidenceFirstContinuityJudge, createEvidenceFirstSpeakerChooser,
  normalizeSpeakerCue,
} from '../src/core/laya/evidence-first.js';

test('15-token Time points stay unchanged when warmup/cooldown overlap is added', () => {
  const source = { sourceId: 's', revision: '1',
    text: Array.from({ length: 61 }, (_, i) => 'w' + i).join(' ') };
  const baseline = exposurePoints(source);
  const enriched = exposureEvidence(source, { width: 15, warmupTokens: 10, cooldownTokens: 10 });
  assert.deepEqual(enriched.map(x => x.point.id), baseline.map(x => x.id));
  assert.equal(enriched.length, 5);
  assert.deepEqual([enriched[0].evidence.token_start, enriched[0].evidence.token_end], [0, 15]);
  assert.deepEqual([enriched[0].context.token_start, enriched[0].context.token_end], [0, 25]);
  assert.deepEqual([enriched[1].context.token_start, enriched[1].context.token_end], [5, 40]);
  assert.deepEqual([enriched[4].context.token_start, enriched[4].context.token_end], [50, 61]);
  const alternative = exposureEvidence(source, { width: 25, warmupTokens: 10, cooldownTokens: 10 });
  assert.equal(alternative.length, 3);
  assert.notEqual(alternative[0].point.id, enriched[0].point.id);
  assert.equal(baseline[0].excerpt, enriched[0].evidence.text);
  assert.throws(() => exposureEvidence(source, { warmupTokens: -1 }), /context_overlap_invalid/);
});

test('investigators fire at 750 tokens and preserve 250-token original-source evidence windows', () => {
  const s = { sourceId: 's', revision: 'r',
    text: Array.from({ length: 1601 }, (_, i) => 'x' + i).join(' ') };
  const p = exposurePoints(s);
  const runs = investigatorWindows(p, { checkpointTokens: 750, spanTokens: 250 });
  assert.deepEqual(runs.map(r => [r.token_start, r.token_end]), [
    [500,750], [1250,1500], [1351,1601],
  ]);
  assert.ok(runs.every(r => r.point_ids.length && r.status === 'review_window_only'));
  assert.deepEqual(p.map(x => x.ordinal), Array.from({length:p.length},(_,i)=>i));
  assert.throws(() => investigatorWindows(p, {checkpointTokens:50,spanTokens:75}),
    /investigator_config_invalid/);
});

test('verified source cues join exact continuation, split distinct utterances without model calls', async () => {
  const verifiedCueIds = new Set(['lineA','lineB']);
  let modelCalls = 0;
  const judge = createEvidenceFirstContinuityJudge({
    verifiedCueIds, modelJudge:async()=>{modelCalls++;return {same_utterance:true,evidence:['model']} },
  });
  const src = {source_id:'s',source_revision:'r'};
  const a = {...src,cue_id:'lineA',token_start:14,token_end:15};
  const b = {...src,cue_id:'lineA',token_start:15,token_end:30};
  const c = {...src,cue_id:'lineB',token_start:30,token_end:31};
  const yes = await judge({from:a,to:b});
  const no = await judge({from:b,to:c});
  assert.equal(yes.same_utterance,true);
  assert.equal(no.same_utterance,false);
  assert.equal(yes.resolution_path,'verified_source_cue');
  assert.equal(modelCalls,0);
  const uncertain = await judge({from:a,to:{...c,cue_id:'unverified'}});
  assert.equal(uncertain.resolution_path,'model_proposal');
  assert.equal(modelCalls,1);
});

test('verified speaker cue maps only to one existing canonical identity; ambiguity abstains', async () => {
  const sourceCues = new Map([['14:31','EVAN (V.O.)'],
    ['405:422','JULIE'],['42:48','UNKNOWN'],['50:52','BEN']]);
  assert.equal(normalizeSpeakerCue('EVAN (V.O.)'),'evan');
  let modelCalls=0;
  const judge=createEvidenceFirstSpeakerChooser({
    sourceCues,modelJudge:async()=>{modelCalls++;return {speaker_id:'julie'}},
  });
  const standingGraph={characters:[
    {cid:'evan',label:'Evan Mercer',aliases:['Evan']},
    {cid:'julie',label:'Julie'}, {cid:'ben1',label:'Ben'},
    {cid:'ben2',label:'Benjamin Waters',aliases:['Ben']},
  ]};
  const f = n=>({line:{token_start:n[0],token_end:n[1]},standingGraph});
  const evan=await judge(f([14,31]));
  assert.equal(evan.speaker_id,'evan');
  assert.equal(evan.resolution_path,'verified_source_cue');
  assert.equal((await judge(f([42,48]))).resolution_path,'unlinked_source_cue');
  assert.equal((await judge(f([50,52]))).resolution_path,'ambiguous_source_cue');
  assert.equal((await judge(f([405,422]))).speaker_id,'julie');
  assert.equal((await judge(f([1,2]))).resolution_path,'model_proposal');
  assert.equal(modelCalls,1);
  assert.equal((await judge(f([1,2]))).speaker_id,'julie');
});
