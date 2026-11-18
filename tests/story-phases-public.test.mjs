import test from 'node:test';
import assert from 'node:assert/strict';
import {createStoryOwnerPort,createRuntimeDispatcher,createMcpHost,createRuntimeClient,startHttpServer} from '../src/hosts/index.mjs';
import {createConnectedDispatcher} from '../src/hosts/connected-host.mjs';
import {runCli} from '../src/hosts/cli.mjs';

// Transport contract fixture only. Real frozen-prefix/PG behavior is verified by
// Story's two-phase-comprehension suite, without any real provider invocation.
const auth={projectId:'phase_public_fixture',ownerAuthId:'11111111-1111-4111-8111-111111111111',role:'orchestrator'};
const base={sourceId:'source_fixture',proposalId:'proposal_fixture'};
const pins={...base,sourceSha256:'a'.repeat(64),frozenLexiconDigest:'b'.repeat(64)};
function fixture(){
 const calls=[];
 const application={prepare:async()=>({status:'completed'}),adopt:async()=>({status:'adopted'}),read:async()=>({phase:'lexicon_frozen'}),
  prepareLexicon:async ctx=>{calls.push(['freeze',ctx]);return{status:'lexicon_frozen',proposal:{sourceSha256:'a'.repeat(64),frozenBundle:{combinedPrefixDigest:'b'.repeat(64)}}};},
  resumeTimeGraph:async ctx=>{calls.push(['resume',ctx]);return{status:'completed'};}};
 const story=createStoryOwnerPort({application,store:{},resolvePolicyFlags:async()=>({STORY_ATOM_TWO_STEP_ENABLED:true})});
 const dispatcher=createRuntimeDispatcher({v2Ports:{story}});
 return {calls,dispatcher,scoped:{dispatch:cmd=>dispatcher.dispatch(cmd,auth)}};
}

test('SDK, MCP, HTTP and CLI expose the same two owner phases and closed source/lexicon pins',async()=>{
 const f=fixture(),client=createRuntimeClient({dispatcher:f.scoped,defaultProjectId:auth.projectId});
 const frozen=await client.story.prepareLexicon(base);assert.equal(frozen.outcome,'prepared');assert.equal(frozen.data.status,'lexicon_frozen');
 assert.equal(f.calls[0][1].ownerAuthId,auth.ownerAuthId);
 const mcp=createMcpHost({dispatcher:f.dispatcher,authContext:auth});
 const tools=mcp.listTools();assert.ok(tools.some(t=>t.name==='story.prepareLexicon'));assert.ok(tools.some(t=>t.name==='story.resumeTimeGraph'));
 const reply=await mcp.handleRpcMessage({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'story.resumeTimeGraph',arguments:{projectId:auth.projectId,payload:pins}}});
 assert.equal(reply.result.structuredContent.outcome,'prepared');
 const missing=await client.story.resumeTimeGraph(base);assert.equal(missing.outcome,'blocked');assert.equal(missing.error.code,'invalid_story_payload');
 const forged=await client.story.prepareLexicon({...base,ownerAuthId:'forged'});assert.equal(forged.outcome,'blocked');
 const server=await startHttpServer({dispatcher:f.dispatcher,authenticateRequest:()=>auth});
 try{
  const http=createRuntimeClient({baseUrl:server.baseUrl,defaultProjectId:auth.projectId});
  assert.equal((await http.story.resumeTimeGraph(pins)).data.adoptionRequired,true);
  const lines=[],errors=[];
  const code=await runCli(['command','--operation','story.prepareLexicon','--project',auth.projectId,'--payload',JSON.stringify(base),'--json'],{
   dispatcher:createConnectedDispatcher({baseUrl:server.baseUrl}),env:{},stdout:line=>lines.push(line),stderr:line=>errors.push(line)});
  assert.equal(code,0,errors.join('\n'));assert.equal(JSON.parse(lines[0]).data.status,'lexicon_frozen');
  assert.ok(f.calls.every(([,ctx])=>ctx.ownerAuthId===auth.ownerAuthId&&ctx.projectId===auth.projectId&&ctx.policyFlags.STORY_ATOM_TWO_STEP_ENABLED===true));
 }finally{await server.close();}
});

test('an owner missing separate phase capability blocks explicitly while combined operation remains compatible',async()=>{
 const story=createStoryOwnerPort({application:{prepare:async()=>({status:'completed'}),read:async()=>null,adopt:async()=>({})},store:{},resolvePolicyFlags:async()=>({STORY_ATOM_TWO_STEP_ENABLED:true})});
 const dispatcher=createRuntimeDispatcher({v2Ports:{story}}),client=createRuntimeClient({dispatcher:{dispatch:cmd=>dispatcher.dispatch(cmd,auth)},defaultProjectId:auth.projectId});
 assert.equal((await client.story.prepareLexicon(base)).error.code,'story_phase_unavailable');
 assert.equal((await client.story.comprehend(base)).outcome,'prepared');
});


test('SDK accepts proposal ID strings and payload objects for existing read/adopt helpers',async()=>{
 const seen=[],application={prepare:async()=>({}),read:async ctx=>{seen.push(ctx);return{proposalId:ctx.proposalId};},adopt:async ctx=>{seen.push(ctx);return{proposalId:ctx.proposalId};}};
 const story=createStoryOwnerPort({application,store:{},resolvePolicyFlags:async()=>({})});
 const dispatcher=createRuntimeDispatcher({v2Ports:{story}}),client=createRuntimeClient({dispatcher:{dispatch:cmd=>dispatcher.dispatch(cmd,auth)},defaultProjectId:auth.projectId});
 for(const method of ['readComprehension','adoptComprehension'])for(const input of ['proposal_fixture',{proposalId:'proposal_fixture'}]){
   const result=await client.story[method](input);assert.equal(result.outcome,'applied');assert.equal(result.data.proposalId,'proposal_fixture');
 }
 assert.equal(seen.length,4);assert.ok(seen.every(ctx=>ctx.proposalId==='proposal_fixture'&&ctx.ownerAuthId===auth.ownerAuthId));
});
