import test from 'node:test';
import assert from 'node:assert/strict';
import {createSkillsFoundryPort,createStoryOwnerPort,createRuntimeDispatcher,createMcpHost,createRuntimeClient,startHttpServer} from '../src/hosts/index.mjs';
import {runPublicFreshAgentSuite,runPublicFreshAgentTrial} from '../src/qualification/fresh-agent.mjs';

const auth={ownerAuthId:'11111111-1111-4111-8111-111111111111',projectId:'fixture_public',role:'orchestrator'};
function fixture(){
  const calls=[];
  const policy=mode=>({mode,expandsSpendAuthorization:false,overridesNoGenerationInstruction:false,silenceIsPermission:false});
  const foundry={
    discoverEntry:p=>({layer:'entry',items:[{skillId:'storyhouse/story-atom-two-step',version:'1.0.0',releaseDigest:'a'.repeat(64),role:p.role}],
      returnedCount:1,remainingItems:0,truncated:false,participationPolicy:policy(p.participationProfile),limit:p.limit}),
    getPlaybook:id=>({skillId:id,compatibleContracts:['story.time_point/1'],d12Tools:[{name:'story.time_point.patch'}]}),
    loadTask:(id,p)=>({layer:'task',skillId:id,version:'1.0.0',releaseDigest:'a'.repeat(64),playbookMarkdown:'# Actual fixture playbook',
      role:'orchestrator',next:'storyhouse/world-character',participationPolicy:policy(p.participationProfile),releaseContract:{contract:'skills.release/1'}}),
    loadContract:(id,p)=>({layer:'contract',skillId:id,version:'1.0.0',releaseDigest:'a'.repeat(64),d12Tools:[{name:'story.time_point.patch'}],contractFragments:p.contractIds.map(contractId=>({contractId,schemaVariant:p.audience,schema:{properties:{duration_seconds:{type:'number'}}}}))}),
  };
  let points=Array.from({length:3},(_,i)=>({tpId:'tp_'+(i+1),sourceId:'source',revision:1,durationSeconds:2+i,
    presentEntityIds:['entity_stable'],mentionedEntityIds:[],locationEntityId:'location_stable',dialogue:[{speaker_entity_id:'entity_stable',text:'Keep this.'}]}));
  const store={
    readWorkspaceStory:async ctx=>{calls.push(['inspect',ctx]);return structuredClone({sourceId:'source',timePoints:points,entities:Array.from({length:3},(_,i)=>({entityId:'entity_'+i}))});},
    patchTimePoint:async ctx=>{calls.push(['patch',ctx]);const point=points.find(p=>p.tpId===ctx.tpId);
      if(ctx.expectedRevision!==point.revision)throw Object.assign(new Error('stale'),{code:'revision_conflict'});
      point.durationSeconds=ctx.patch.duration_seconds;point.revision++;return structuredClone(point);},
  };
  store.createStoryReadPort=()=>({readWorkspaceStory:store.readWorkspaceStory});
  const story=createStoryOwnerPort({store,application:{prepare:async()=>{},read:async()=>{},adopt:async()=>{}},resolvePolicyFlags:async()=>({})});
  const dispatcher=createRuntimeDispatcher({v2Ports:{skills:createSkillsFoundryPort({foundry}),story}});
  const scoped={dispatch:(command)=>dispatcher.dispatch(command,auth)};
  return {calls,dispatcher:scoped,unscoped:dispatcher,story,foundry};
}
const cmd=(operation,payload,requestId='r')=>({contract:'runtime.command/1',contractVersion:'1.0.0',projectId:auth.projectId,requestId,operation,payload});

test('public skills catalog is bounded and role-specific without injecting playbook bodies',async()=>{
  const f=fixture(), client=createRuntimeClient({dispatcher:f.dispatcher,defaultProjectId:auth.projectId});
  const entry=await client.skills.discover({role:'orchestrator',participationProfile:'hands_on'});
  assert.equal(entry.outcome,'applied');assert.equal(entry.data.items[0].role,'orchestrator');assert.equal(entry.data.limit,6);
  assert.equal(JSON.stringify(entry.data).includes('Actual fixture playbook'),false);
  const catalog=await client.listCatalog('skills');assert.equal(catalog.data.items.length,1);
});
test('public task/contract disclose exact metadata, real schemas and non-authorizing participation',async()=>{
  const f=fixture();
  for(const profile of ['hands_on','collaborate','delegate']){
    const task=await f.dispatcher.dispatch(cmd('skills.read',{skillId:'storyhouse/story-atom-two-step',layer:'task',participationProfile:profile}));
    assert.deepEqual(task.data.compatibleContracts,['story.time_point/1']);assert.equal(task.data.operationBindings[0].operation,'story.patchTimePoint');
    assert.equal(task.data.participationPolicy.mode,profile);assert.equal(task.data.participationConstraints.expandsSpendAuthorization,false);
    assert.ok(task.data.runtimeLimits.some(x=>x.code==='comprehension_not_exercised'));
  }
  const fragment=await f.dispatcher.dispatch(cmd('skills.read',{skillId:'storyhouse/story-atom-two-step',layer:'contract',contractIds:['story.time_point/1']}));
  assert.equal(fragment.data.contractFragments[0].schemaVariant,'worker_input');
  assert.ok(fragment.data.contractFragments[0].schema.properties.duration_seconds);
});
test('invalid requests reject authority fields and unbounded reads before touching foundry',async()=>{
  const f=fixture();
  for(const payload of [{limit:999},{role:'admin'},{participationProfile:'silent'},{policyFlags:{generation:true}},{cursor:-1}]){
    const result=await f.dispatcher.dispatch(cmd('skills.discover',payload));assert.equal(result.error.code,'invalid_skills_payload');
  }
  const absent=await f.dispatcher.dispatch(cmd('skills.read',{skillId:'s',layer:'contract'}));assert.equal(absent.error.code,'contract_selection_required');
  const missing=await createRuntimeDispatcher().dispatch(cmd('skills.read',{skillId:'s',layer:'task'}),auth);
  assert.equal(missing.error.code,'skills_port_not_configured');
});
test('MCP advertises precise skill/inspection schemas and rejects unrelated arguments',async()=>{
  const f=fixture(),host=createMcpHost({dispatcher:f.dispatcher}), tools=host.listTools();
  assert.equal(tools.find(t=>t.name==='skills.read').inputSchema.properties.payload.additionalProperties,false);
  assert.equal(tools.find(t=>t.name==='story.inspect').inputSchema.properties.payload.properties.limit.maximum,50);
  const response=await host.handleRpcMessage({id:1,method:'tools/call',params:{name:'skills.discover',arguments:{projectId:auth.projectId,payload:{spendAuthorization:true}}}});
  assert.equal(response.result.structuredContent.error.code,'invalid_skills_payload');
});
test('Story inspect delegates to the owner with verified scope and paginates identities and points',async()=>{
  const f=fixture();const result=await f.dispatcher.dispatch(cmd('story.inspect',{cursor:1,limit:1,entityCursor:1,entityLimit:1}));
  assert.equal(result.data.timePoints[0].tpId,'tp_2');assert.equal(result.data.continuationCursor,2);
  assert.equal(result.data.entities[0].entityId,'entity_1');assert.equal(result.data.entityContinuationCursor,2);
  assert.equal(f.calls[0][1].ownerAuthId,auth.ownerAuthId);
  const denial=await f.dispatcher.dispatch(cmd('story.inspect',{ownerAuthId:'other'}));assert.equal(denial.error.code,'invalid_story_payload');
});
test('three-mode scripted harness exercises public discover/read/inspect/edit/continue honestly',async()=>{
  const f=fixture(),result=await runPublicFreshAgentSuite({dispatcher:f.dispatcher,projectId:auth.projectId,allowFixtureEdit:true});
  assert.equal(result.passed,true);assert.equal(result.t25FullyQualified,false);assert.equal(result.reports.length,3);
  for(const row of result.reports){assert.equal(row.modelCalls,0);assert.equal(row.freshModelSeatQualified,false);assert.equal(row.completePath,true);assert.equal(row.editVerified,true);}
});
test('manual-live toggle and hard tool/turn budgets do not silently invoke a model',async()=>{
  const f=fixture();let calls=0;const seat={next:async()=>{calls++;return {toolCalls:[]};}};
  await assert.rejects(runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'delegate',seat}),/manual live opt-in/);
  assert.equal(calls,0);
  await assert.rejects(runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'delegate',maxTurns:13}),/Budget/);
  await assert.rejects(runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'delegate',maxToolCalls:1}),/budget exhausted/);
});
test('HTTP SDK returns the same shipped-port disclosure through a real loopback transport',async()=>{
  const f=fixture();const server=await startHttpServer({dispatcher:f.unscoped,authenticateRequest:()=>auth});
  try{const client=createRuntimeClient({baseUrl:server.baseUrl,defaultProjectId:auth.projectId});
    const entry=await client.skills.discover({role:'orchestrator',participationProfile:'delegate',limit:1});
    assert.equal(entry.outcome,'applied');assert.equal(entry.data.items[0].skillId,'storyhouse/story-atom-two-step');
    assert.equal(entry.data.participationPolicy.mode,'delegate');
  }finally{await server.close();}
});

test('policy boolean survives redaction while secret-shaped values stay redacted',async()=>{
  const {sanitizeTelemetryPayload}=await import('../src/observability/trace-and-report.mjs');
  assert.deepEqual(sanitizeTelemetryPayload({expandsSpendAuthorization:false,apiKey:'never-print'}),{expandsSpendAuthorization:false,apiKey:'[REDACTED]'});
  assert.equal(sanitizeTelemetryPayload({expandsSpendAuthorization:'credential-like'}).expandsSpendAuthorization,'[REDACTED]');
  assert.equal(sanitizeTelemetryPayload({expandsSpendAuthorization:{secret:'hidden'}}).expandsSpendAuthorization,'[REDACTED]');
});
test('manual-live turn exhaustion and forbidden tools fail without dispatching effects',async()=>{
  const f=fixture();
  const seat={next:async()=>({toolCalls:[{id:'t1',name:'skills.discover',arguments:{payload:{role:'worker'}}}]})};
  await assert.rejects(runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'delegate',seat,allowManualLive:true,maxTurns:1}),/turn budget exhausted/);
  const forbidden={next:async()=>({toolCalls:[{id:'x',name:'media.submitPrepared',arguments:{payload:{}}}]})};
  await assert.rejects(runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'delegate',seat:forbidden,allowManualLive:true}),/denies tools/);
  assert.equal(f.calls.some(row=>row[0]==='patch'),false);
});

test('version and digest pins detect skill drift before rebinding',async()=>{
  const f=fixture();
  const result=await f.dispatcher.dispatch(cmd('skills.read',{skillId:'storyhouse/story-atom-two-step',layer:'task',expectedReleaseDigest:'f'.repeat(64)}));
  assert.equal(result.outcome,'conflict');assert.equal(result.error.code,'skill_release_drift');
});

test('suite checks live opt-in before running any seat factory',async()=>{
  let factoryCalls=0;
  await assert.rejects(runPublicFreshAgentSuite({dispatcher:{dispatch(){}},projectId:'p',createSeat:async()=>{factoryCalls++;},allowManualLive:false}),/manual live opt-in/);
  assert.equal(factoryCalls,0);
});
test('blocked discovery and inspection never complete the external-seat path',async()=>{
  const f=fixture();let turn=0;
  const sequence=[
    {name:'skills.discover',arguments:{payload:{role:'invalid'}}},
    {name:'skills.read',arguments:{payload:{skillId:'storyhouse/story-atom-two-step',layer:'task'}}},
    {name:'skills.read',arguments:{payload:{skillId:'storyhouse/story-atom-two-step',layer:'contract',contractIds:['story.time_point/1']}}},
    {name:'story.inspect',arguments:{payload:{sourceId:'missing'}}},
    {name:'skills.read',arguments:{payload:{skillId:'storyhouse/world-character',layer:'task'}}},
  ];
  const seat={next:async()=>({toolCalls:turn<sequence.length?[{id:String(turn),...sequence[turn++]}]:[]})};
  const receipt=await runPublicFreshAgentTrial({dispatcher:f.dispatcher,projectId:auth.projectId,profile:'collaborate',seat,allowManualLive:true});
  assert.equal(receipt.completePath,false);assert.equal(receipt.passed,false);
  assert.equal(receipt.transport,'in_process_or_injected');assert.equal(receipt.evidenceScope,'external_seat_protocol_trial');
});
