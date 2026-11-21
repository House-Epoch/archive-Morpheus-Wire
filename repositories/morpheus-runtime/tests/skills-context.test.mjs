import test from 'node:test';
import assert from 'node:assert/strict';
import {createSkillsFoundryPort,createRuntimeDispatcher,createMcpHost,createSkillsProjectResolver} from '../src/hosts/index.mjs';
const scope={projectId:'ctx_project',ownerAuthId:'11111111-1111-4111-8111-111111111111',role:'worker'};
const declared=['context.time_points','context.class_lexicon','context.world_bundle'];
function fixture(overrides={}){
 const calls=[];
 const foundry={getPlaybook:()=>({deepContextHandles:declared}),discoverEntry:()=>({}),loadTask:()=>({skillId:'fixture',version:'1.0.0',releaseDigest:'b'.repeat(64)}),loadContract:()=>({}),
  loadDeepContext:(id,p)=>{calls.push(p);const selected=p.handles.slice(p.cursor,p.cursor+p.maxItems);return{records:selected.map(handle=>({handle,data:'wrong library fallback',provenance:'authored'})),returnedCount:selected.length,remainingItems:p.handles.length-p.cursor-selected.length};},
  loadRecovery:(id,p)=>({priorAttempt:p.priorAttempt,failedHandoff:p.failedHandoff,contractErrors:p.contractErrors,conflictAlerts:[]})};
 const dispatcher=createRuntimeDispatcher({v2Ports:{skills:createSkillsFoundryPort({foundry,...overrides})}}),mcp=createMcpHost({dispatcher,authContext:scope});
 const read=async payload=>(await mcp.handleRpcMessage({id:1,method:'tools/call',params:{name:'skills.read',arguments:{projectId:scope.projectId,payload:{skillId:'fixture',...payload}}}})).result.structuredContent;
 return{calls,read};
}
test('public deep context uses bounded verified owner scope and labels null data unobserved',async()=>{
 let captured;
 const f=fixture({resolveContext:async ctx=>{captured=ctx;return{'context.time_points':{status:'observed',data:{items:[{tpId:'stable'}]},provenance:'story_owner_read'},'context.class_lexicon':{status:'observed',data:null}};}});
 const out=await f.read({layer:'deep_context',handles:declared,maxItems:2,dataLimit:3,dataCursor:4});
 assert.equal(out.outcome,'applied');assert.equal(captured.ownerAuthId,scope.ownerAuthId);assert.deepEqual(captured.handles,declared.slice(0,2));assert.equal(captured.dataLimit,3);
 assert.equal(out.data.records[0].data.items[0].tpId,'stable');assert.equal(out.data.records[1].data,null);assert.equal(out.data.records[1].status,'unobserved');assert.equal(out.data.continuationCursor,2);
});
test('undeclared handles, fabricated caller bodies and excessive pages are rejected before owner access',async()=>{
 const f=fixture();
 for(const extra of [{handles:['undeclared']},{handles:declared,maxItems:3},{handles:declared,dataLimit:21},{handles:declared,cursor:9},
   {handles:declared,availableContext:{invented:true}},{handles:declared,cardInspectionInput:{fake:true}}])assert.equal((await f.read({layer:'deep_context',...extra})).outcome,'blocked');
 assert.equal(f.calls.length,0);
});
test('recovery reads actual scoped failure DTO only and rejects fabricated or cross-owner claims',async()=>{
 const receipt={receiptId:'stored',requestId:'original',operation:'story.patchTimePoint',outcome:'blocked',error:{code:'revision_conflict',message:'Observed conflict'}};
 const f=fixture({resolveRecovery:async ctx=>{assert.equal(ctx.ownerAuthId,scope.ownerAuthId);return{status:'observed',provenance:'runtime_owner_receipt',data:receipt};}});
 const out=await f.read({layer:'recovery',failureRequestId:'original'});assert.equal(out.data.priorAttempt.receiptId,'stored');assert.equal(out.data.failedHandoff.error.code,'revision_conflict');
 const missing=fixture(),none=await missing.read({layer:'recovery',failureRequestId:'absent'});assert.equal(none.data.priorAttempt,null);assert.equal(none.data.observation.status,'unobserved');assert.equal(none.data.observation.data,null);
 assert.equal((await missing.read({layer:'recovery',failureRequestId:'absent',failedHandoff:{outcome:'failed'}})).outcome,'blocked');
 const mismatch=fixture({resolveRecovery:async()=>({status:'observed',scope:{projectId:'other',ownerAuthId:scope.ownerAuthId},data:receipt})});
 assert.equal((await mismatch.read({layer:'recovery',failureRequestId:'original'})).error.code,'recovery_owner_scope_mismatch');
});
test('owner resolver uses bounded Story read port and explicit unsupported records for other owners',async()=>{
 const calls=[];const resolver=createSkillsProjectResolver({storyReadPort:{readSkillContextPage:async ctx=>{calls.push(ctx);return{status:'observed',data:{items:[]},provenance:'story_owner_read'};}}});
 const result=await resolver.resolveContext({...scope,handles:['context.time_points','context.world_bundle'],dataCursor:2,dataLimit:4});
 assert.equal(calls.length,1);assert.equal(calls[0].limit,4);assert.equal(calls[0].cursor,2);assert.equal(calls[0].ownerAuthId,scope.ownerAuthId);assert.equal(result['context.world_bundle'].status,'unsupported');assert.equal(result['context.world_bundle'].data,null);
});
