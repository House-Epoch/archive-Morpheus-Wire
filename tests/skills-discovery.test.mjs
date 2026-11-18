import test from 'node:test';
import assert from 'node:assert/strict';
import {discoverSkillsForGoal} from '../src/hosts/skills-discovery.mjs';
import {createSkillsFoundryPort,createRuntimeDispatcher,createMcpHost} from '../src/hosts/index.mjs';

const entries=[
 {skillId:'storyhouse/comprehension',version:'1.0.1',releaseDigest:'a'.repeat(64),role:'orchestrator',layerRoles:['orchestrator','worker'],mediums:['film_cut'],purpose:'Prepare new story comprehension',ownedFacets:['duration_seconds'],compatibleContracts:['story.time_point/1']},
 {skillId:'storyhouse/manual-timing-edit',version:'1.0.0',releaseDigest:'b'.repeat(64),role:'worker',layerRoles:['worker','engine'],mediums:['film_cut'],purpose:'Inspect and manually edit timing or duration on an existing story beat or TimePoint. No comprehension or audio generation.',ownedFacets:['duration_seconds','duration_source'],compatibleContracts:['story.time_point/1'],d12Tools:[{name:'story.time_point.patch'}]},
 {skillId:'storyhouse/audio',version:'1.0.1',releaseDigest:'c'.repeat(64),role:'worker',mediums:['film_cut'],purpose:'Generate dialogue audio and timing',compatibleContracts:['story.time_point/1']},
];
const foundry={listPlaybooks:()=>entries,discoverEntry:p=>({participationPolicy:{mode:p.participationProfile ?? 'collaborate'}}),
 getPlaybook:id=>entries.find(e=>e.skillId===id),loadTask:()=>({}),loadContract:()=>({})};
test('plain existing-beat timing goal ranks the narrow manual edit over new comprehension or audio',()=>{
 const result=discoverSkillsForGoal(foundry,{goal:'edit timing on an existing story beat'});
 assert.equal(result.items[0].skillId,'storyhouse/manual-timing-edit');assert.equal(result.returnedCount,3);
 assert.equal(result.taskGuidance.editOperation,'story.patchTimePoint');
 assert.equal(JSON.stringify(result).includes('playbookMarkdown'),false);
 assert.ok(result.items.every(item=>item.version&&item.releaseDigest&&item.compatibleContracts.includes('story.time_point/1')));
});
test('original live empty-medium inputs become bounded results with explicit domain/medium guidance',()=>{
 for(const medium of ['Story','story','story-atom','story timepoint editing','Story editing']){
   const result=discoverSkillsForGoal(foundry,{role:'worker',medium,participationProfile:'hands_on',limit:2});
   assert.ok(result.items.length>0);assert.ok(result.items.length<=2);
   assert.equal(result.filterInterpretation.mediumApplied,null);assert.equal(result.notices[0].code,'unknown_medium');
   assert.ok(result.fieldGuide.validMediums.includes('film_cut'));
 }
 const compatible=discoverSkillsForGoal(foundry,{role:'worker',goal:'comprehension'});
 assert.ok(compatible.items.some(item=>item.role==='orchestrator'&&item.layerRoles.includes('worker')));
});
test('unknown goals and exhausted pages are actionable and never silently unbounded',()=>{
 const empty=discoverSkillsForGoal(foundry,{goal:'unlistedfrobnication'});assert.equal(empty.returnedCount,0);assert.match(empty.nextAction,/omit role\/medium/);
 assert.throws(()=>discoverSkillsForGoal(foundry,{goal:'timing',cursor:999}),/outside/);
});
test('normal MCP entry advertises goal and returns matched role/versions with no private tool',async()=>{
 const dispatcher=createRuntimeDispatcher({v2Ports:{skills:createSkillsFoundryPort({foundry})}});
 const host=createMcpHost({dispatcher,authContext:{ownerAuthId:'11111111-1111-4111-8111-111111111111',projectId:'metadata',role:'worker'}});
 const descriptor=host.listTools().find(t=>t.name==='skills.discover');assert.ok(descriptor.inputSchema.properties.payload.properties.goal);
 assert.match(descriptor.description,/Start here/);
 const reply=await host.handleRpcMessage({id:1,method:'tools/call',params:{name:'skills.discover',arguments:{projectId:'metadata',payload:{goal:'edit timing on an existing story beat',participationProfile:'delegate'}}}});
 assert.equal(reply.result.structuredContent.outcome,'applied');assert.equal(reply.result.structuredContent.data.items[0].skillId,'storyhouse/manual-timing-edit');
 assert.equal(reply.result.structuredContent.data.participationPolicy.mode,'delegate');
});
