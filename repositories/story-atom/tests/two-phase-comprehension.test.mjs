import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {createStoryV2Store} from '../src/v2-store/index.mjs';
import {createStoryComprehensionApplication,prepareStoryComprehension,sliceSourceToTimePoints,TWO_STEP_WIRE_FORMAT} from '../src/v2-comprehension/index.mjs';

const sourceText='Bea raises the lantern. Dressed as the night watch, she steps onto the pier. The water is still. She sets the lantern on the railing and waits. A bell rings across the bay. She turns toward its sound.';
function recording(stages){return async({stage,pool})=>{
 stages.push(stage);
 const parsed=stage==='lexicon'?{phase:'lexicon',entities:[{id:'bea',name:'Bea',entity_class:'character'}]}
  :stage==='cache_ready'?{phase:'cache_ready',ready:true}
  :{phase:'time_graph',wire_format:TWO_STEP_WIRE_FORMAT,tps:pool.coreTpIds.map(id=>({tp:Number(id.slice(3)),d:2.5,s:'tp_0001/1:c',l:null,p:['e1'],a:'Bea waits on the pier.'}))};
 return {parsed,raw:JSON.stringify(parsed),stop_reason:'end_turn'};
};}
const flags={STORY_ATOM_TWO_STEP_ENABLED:true};

test('recorded Step1 freezes without warmup/fanout; exact saved source+lexicon resumes the same cache prefix and attempt coordinates',async()=>{
 const stages=[],records=[],sourceId='phase_fixture',base={projectId:'phase_project',sourceId,sourceText,policyFlags:flags,poolSize:1,maxParallel:2,invokeModel:recording(stages),recordAttempt:entry=>records.push(entry)};
 const frozen=await prepareStoryComprehension({...base,checkpointAfterLexicon:true});
 assert.equal(frozen.status,'lexicon_frozen');assert.deepEqual(stages,['lexicon']);
 const resumed=await prepareStoryComprehension({...base,resumeFrozenBundle:JSON.parse(JSON.stringify(frozen.frozenBundle)),attemptSequenceStart:1});
 assert.equal(resumed.status,'completed');assert.equal(stages.filter(s=>s==='lexicon').length,1);
 assert.equal(resumed.frozenBundle.combinedPrefixDigest,frozen.frozenBundle.combinedPrefixDigest);
 assert.deepEqual(records.filter(r=>r.outcome==='started').map(r=>r.sequence),Array.from({length:stages.length},(_,i)=>i+1));
 const prefixes=records.filter(r=>r.outcome==='started'&&r.stage!=='lexicon').map(r=>r.request.messages[0].content.slice(0,2));
 assert.ok(prefixes.length>1);assert.ok(prefixes.every(prefix=>JSON.stringify(prefix)===JSON.stringify(prefixes[0])));
 const count=stages.length;
 await assert.rejects(prepareStoryComprehension({...base,sourceText:sourceText+' Changed.',resumeFrozenBundle:frozen.frozenBundle}),{code:'frozen_lexicon_mismatch'});
 const changed=structuredClone(frozen.frozenBundle);changed.lexicon.entities[0].displayLabel='Someone else';
 await assert.rejects(prepareStoryComprehension({...base,resumeFrozenBundle:changed}),{code:'frozen_lexicon_mismatch'});
 assert.equal(stages.length,count,'stale source or frozen identity dispatched nothing');
 const combinedStages=[];
 assert.equal((await prepareStoryComprehension({...base,invokeModel:recording(combinedStages)})).status,'completed');
 assert.equal(combinedStages[0],'lexicon');assert.equal(combinedStages[1],'cache_ready');
});

test('private PG frozen proposal reopens through a fresh owner application, resumes once, rejects stale pins/owners and preserves legacy combined adoption',
 {skip:!process.env.MORPHEUS_PHASE_PG_PORT&&'Set MORPHEUS_PHASE_PG_PORT to the disposable migrated local DB'},async()=>{
 const dbConfig={host:'127.0.0.1',port:Number(process.env.MORPHEUS_PHASE_PG_PORT),database:'postgres',username:'postgres',password:'postgres'};
 const projectId='phase_'+crypto.randomUUID(),sourceId='source_'+crypto.randomUUID(),proposalId='proposal_'+crypto.randomUUID(),ownerAuthId='11111111-1111-4111-8111-111111111111';
 const scope={projectId,sourceId,proposalId,ownerAuthId},stages=[];
 let store=createStoryV2Store({dbConfig});
 const application=()=>createStoryComprehensionApplication({store,readSource:async()=>sourceText,invokeModel:recording(stages),poolSize:1,maxParallel:2});
 try{
  await store.createProject({projectId,ownerAuthId,title:'Two-phase recorded fixture'});
  const sourceSha256=sliceSourceToTimePoints(sourceText,{sourceId}).source_sha256;
  await store.upsertSource({...scope,sourceSha256,assetId:'recorded_fixture_source'});
  const app=application(),request={...scope,requestId:'freeze_'+crypto.randomUUID(),policyFlags:flags};
  const [first,duplicate]=await Promise.all([app.prepareLexicon(request),app.prepareLexicon(request)]);
  assert.ok([first.status,duplicate.status].includes('lexicon_frozen'));assert.deepEqual(stages,['lexicon']);
  let saved=await app.read(scope);assert.equal(saved.phase,'lexicon_frozen');assert.equal(saved.status,'preparing');
  assert.equal((await store.createStoryReadPort().readWorkspaceStory({projectId,ownerAuthId})).timePoints.length,0);
  const frozenLexiconDigest=saved.result.frozenBundle.combinedPrefixDigest;
  await store.close();store=createStoryV2Store({dbConfig});
  const reopened=application();saved=await reopened.read(scope);assert.equal(saved.phase,'lexicon_frozen');
  const resume={...request,requestId:'resume_'+crypto.randomUUID(),sourceSha256,frozenLexiconDigest};
  await assert.rejects(reopened.resumeTimeGraph({...resume,frozenLexiconDigest:'0'.repeat(64)}),{code:'proposal_conflict'});
  await assert.rejects(reopened.resumeTimeGraph({...resume,sourceSha256:'0'.repeat(64)}),{code:'proposal_conflict'});
  assert.equal(await reopened.read({...scope,ownerAuthId:'22222222-2222-4222-8222-222222222222'}),null);
  assert.deepEqual(stages,['lexicon']);
  const [finished,concurrent]=await Promise.all([reopened.resumeTimeGraph(resume),reopened.resumeTimeGraph({...resume,requestId:'other_'+crypto.randomUUID()})]);
  assert.ok([finished.status,concurrent.status].includes('completed'));
  const calls=stages.length;assert.equal(stages.filter(s=>s==='lexicon').length,1);assert.equal(stages.filter(s=>s==='cache_ready').length,1);
  assert.equal((await reopened.resumeTimeGraph(resume)).status,'completed');assert.equal(stages.length,calls);
  saved=await reopened.read(scope);assert.equal(saved.status,'completed');assert.equal(saved.result.coverage.accepted,saved.result.coverage.expected);
  const attempts=await store.sql`SELECT attempt_number FROM story_private.comprehension_attempts WHERE proposal_id=${proposalId} ORDER BY attempt_number`;
  assert.deepEqual(attempts.map(r=>r.attempt_number),Array.from({length:calls},(_,i)=>i+1));
  await reopened.adopt({...scope,requestId:'adopt_'+crypto.randomUUID()});
  assert.ok((await store.createStoryReadPort().readWorkspaceStory({projectId,ownerAuthId})).timePoints.length>0);
  const combined=await reopened.prepare({...request,proposalId:'combined_'+crypto.randomUUID()});assert.equal(combined.status,'completed');
  const staleId='stale_graph_'+crypto.randomUUID();
  const stale=await reopened.prepareLexicon({...request,proposalId:staleId});assert.equal(stale.status,'lexicon_frozen');
  const points=(await store.createStoryReadPort().readWorkspaceStory({projectId,ownerAuthId})).timePoints;
  await store.patchTimePoint({...scope,tpId:points[0].tpId,expectedRevision:points[0].revision,patch:{duration_seconds:7,duration_source:'user_edit'}});
  const beforeStale=stages.length;
  await assert.rejects(reopened.resumeTimeGraph({...resume,proposalId:staleId,frozenLexiconDigest:stale.proposal.frozenBundle.combinedPrefixDigest}),{code:'proposal_conflict'});
  assert.equal(stages.length,beforeStale,'changed authored Story revision dispatches no continuation');

 }finally{await store.close();}
});
