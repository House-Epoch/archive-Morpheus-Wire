import {exerciseColdOperator} from './cold-story-operator.mjs';
// A fresh Responses API conversation operates the same MCP dispatcher offered to an external agent.
// The source has already been admitted to an isolated project by the fixture owner.
import { createHash, randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { createMcpHost, createRuntimeDispatcher, createStoryOwnerPort } from '@morpheus/runtime/hosts';
import {
  createAnthropicStoryInvoker, createStoryComprehensionApplication, sliceSourceToTimePoints,
} from '@storyatom/story-atom/v2-comprehension';
import { createStoryV2Store } from '@storyatom/story-atom/v2-store';
import {readStoryDispatchFence} from '@morpheus/media/v2';
import { createStoryModelGateway, DEFAULT_POLICY_FLAGS, insertPolicySnapshot, fetchLatestPolicySnapshot } from '@morpheus/runtime/policy';

const model = 'gpt-6-luna';
const effort = 'high';
const publicOperations = ['story.comprehend', 'story.readComprehension', 'story.adoptComprehension'];
const [sourcePath, receiptPath, oraclePath] = process.argv.slice(2);
if (!sourcePath || !receiptPath || process.env.MORPHEUS_LIVE_STORY_CANARY !== 'true') {
  throw new Error('Run with an admitted text file, a new receipt path, and MORPHEUS_LIVE_STORY_CANARY=true.');
}
const openai = process.env.OPENAI_API_KEY || process.env.OPENAI_API;
if (!openai || !process.env.ANTHROPIC_API_KEY) throw new Error('Both canary providers are required');
const databasePort = Number(process.env.MORPHEUS_CANARY_PG_PORT);
if (!Number.isInteger(databasePort) || databasePort < 1 || databasePort > 65535) {
  throw new Error('Set the port of the disposable loopback qualification database');
}
const suffix = randomUUID();
const scope = { projectId: 'cold_' + suffix, ownerAuthId: randomUUID(), sourceId: 'source_' + suffix };
const proposalId = 'draft_' + suffix;
const assetId = 'source_asset_' + suffix;
const sourceText = await readFile(sourcePath, 'utf8');
const oracle = oraclePath ? JSON.parse(await readFile(oraclePath, 'utf8')) : null;
const points = sliceSourceToTimePoints(sourceText, { sourceId: scope.sourceId });
if (!points.slices.length || points.slices.length > 15) throw new Error('Use an excerpt of at most 15 TimePoints');
const store = createStoryV2Store({dbConfig: {host: '127.0.0.1', port: databasePort, database: 'postgres'}});
const record = {
  startedAt: new Date().toISOString(), model, effort, storyModel: 'claude-opus-5-5',
  projectId: scope.projectId, proposalId, sourceSha256: points.source_sha256,
  expectedPoints: points.slices.length, agentTurns: [], toolCalls: [], storyCalls: [], result: 'running',
};
await writeFile(receiptPath, JSON.stringify(record, null, 2), {flag:'wx'});

function requireScope(ctx) {
  if (ctx.projectId !== scope.projectId || ctx.ownerAuthId !== scope.ownerAuthId) {
    throw new Error('Call outside the local canary project');
  }
}
const provider = createStoryModelGateway({
  sql:store.sql, readGrant: entry => readStoryDispatchFence(store.sql, entry),
  invokeWithPermit:(entry, permitId) => createAnthropicStoryInvoker({
    getApiKey:async () => process.env.ANTHROPIC_API_KEY,
    authorizeRequest:async ctx => {requireScope(ctx); return {allowed:true,receiptId:permitId};},
  })(entry),
});
let requests = 0;
const application = createStoryComprehensionApplication({
  store, poolSize: 3,
  readSource: async (ctx) => {
    requireScope(ctx);
    if (ctx.assetId !== assetId) throw new Error('Unrecognized source revision');
    return sourceText;
  },
  invokeModel: async (ctx) => {
    requireScope(ctx);
    if (++requests > 10) throw new Error('Qualification request limit reached');
    const startedAt=Date.now();
    const response = await provider(ctx);
    const row = {stage:ctx.stage, model:ctx.request.model, effort:ctx.request.output_config?.effort,
      startedAt,finishedAt:Date.now(),
      pool:ctx.pool?.coreTpIds ?? null, combinedPrefixDigest:ctx.metadata?.combinedPrefixDigest ?? null,
      requestId:response.receipt?.providerRequestId ?? null, actualModel:response.receipt?.actualModel,
      permitId:response.receipt?.admissionReceiptId, httpStatus:response.receipt?.http_status,
      error:response.receipt?.providerError?.message?.slice(0,180),
      usage:response.receipt?.usage, stopReason:response.stop_reason};
    record.storyCalls.push(row);
    return response;
  },
});
const story = createStoryOwnerPort({
  application, store, resolvePolicyFlags: async ctx => (await fetchLatestPolicySnapshot(store.sql,ctx))?.flags ?? {},
});
const auth = {projectId:scope.projectId, ownerAuthId:scope.ownerAuthId, principalId:scope.ownerAuthId,
  verifiedAuthId:scope.ownerAuthId, role:'orchestrator', jobScopedTools:publicOperations};
const dispatcher = createRuntimeDispatcher({sql:store.sql,v2Ports:{story}});
const host = createMcpHost({dispatcher, authContext:auth});
const toolByAlias = new Map();
const list = await host.handleRpcMessage({jsonrpc:'2.0', id:1, method:'tools/list'});
for (const tool of list.result.tools.filter((item) => publicOperations.includes(item.name))) {
  toolByAlias.set(tool.name.replaceAll('.', '_'), tool);
}


try {
  if (toolByAlias.size !== publicOperations.length) throw new Error('Installed public Story tools are incomplete');
  await store.createProject({...scope,title:'Cold agent qualification'});
  await store.upsertSource({...scope, sourceSha256:points.source_sha256, assetId});
  await insertPolicySnapshot(store.sql,{...scope,policyRevision:1,executionMode:'authoritative',
    flags:{...DEFAULT_POLICY_FLAGS,CANDIDATE_ENGINE_ENABLED:true,STORY_ATOM_TWO_STEP_ENABLED:true,
      DARK_LAUNCH:false,CANDIDATE_EMERGENCY_STOP:false}});
  await store.sql`INSERT INTO media_private.domain_write_fences
    (project_id,owner_auth_id,boundary_id,active_implementation,epoch,lifecycle_state)
    VALUES (${scope.projectId},${scope.ownerAuthId}::uuid,'story.comprehension','candidate',1,'active')`;
  await exerciseColdOperator({host,scope,proposalId,record,receiptPath,openai,model,effort});
  const saved=await store.getComprehensionProposal({...scope,proposalId});
  const result=saved?.result;
  const tps=result?.timePoints ?? result?.time_points ?? [];
  record.observed={status:saved?.status ?? null, coverage:result?.coverage, timePoints:tps.length,
    notices:(result?.advisories?.notices ?? []).map(n=>n.code), failures:result?.failure ?? result?.failures ?? null,
    usageScope:result?.usageScope, storyCostEstimateUsd:result?.totalCostUsd,
    digest:createHash('sha256').update(JSON.stringify(tps)).digest('hex')};
  const counts=await store.sql`SELECT count(*)::int AS count FROM story_private.time_points WHERE project_id=${scope.projectId}`;
  record.observed.persistedTimePoints=counts[0].count;
  const cards=result?.frozenBundle?.lexicon?.entities ?? [];
  const names=new Map(cards.map(e=>[e.entity_id ?? e.entityId, e.canonical_name ?? e.canonicalName]));
  record.observed.dialogue=tps.flatMap(tp=>(tp.dialogue ?? []).map(line=>({
    speaker:names.get(line.speaker_entity_id ?? line.speaker_id ?? line.speakerEntityId),
    text:line.text ?? line.verbatim_text, delivery:line.delivery_mode,
    utteranceBoundary:line.utterance_boundary, utterance:line.utterance_ref,
    turn:line.speaker_turn_ref, turnBoundary:line.speaker_turn_boundary, spans:line.source_tp_span ?? line.spans,
  })));
  const successful=record.toolCalls.filter(x=>['prepared','applied','unchanged'].includes(x.outcome)).map(x=>x.tool);
  record.checks={operation:saved?.status==='adopted' && counts[0].count===points.slices.length
    && publicOperations.every(op=>successful.includes(op))};
  const workers=record.storyCalls.filter(x=>x.stage==='time_graph');
  record.checks.combinedPrefixReused=workers.length>1 && workers.every(x=>x.usage?.cache_read_input_tokens>0)
    && Boolean(workers[0].combinedPrefixDigest) && new Set(workers.map(x=>x.combinedPrefixDigest)).size===1;
  record.checks.concurrentWorkers=workers.some((a,i)=>workers.slice(i+1).some(b=>a.startedAt<b.finishedAt && b.startedAt<a.finishedAt));
  if (oracle) {
    const spoken=record.observed.dialogue.filter(x=>x.delivery==='physically_spoken');
    record.checks.spokenLines=JSON.stringify(spoken.map(x=>[x.speaker,x.text]))===JSON.stringify(oracle.spokenLines);
    record.checks.unvoicedProse=oracle.narrationAllowed || !record.observed.dialogue.some(x=>x.delivery==='narration');
    if (oracle.sharedTurn) {
      const [a,b]=oracle.sharedTurn.map(i=>spoken[i]);
      record.checks.continuousSpeakerTurn=Boolean(a?.turn && a.turn===b?.turn && a.utterance!==b?.utterance);
    }
  }
  record.result=Object.values(record.checks).every(Boolean) ? 'passed' : 'failed';
  if (record.result!=='passed') process.exitCode=1;
} catch (error) {
  record.result='failed';
  record.failure=String(error.message).replace(/(?:sk-|Bearer\s+)\S+/gi,'[redacted]').slice(0,220);
  process.exitCode=1;
} finally {
  await insertPolicySnapshot(store.sql,{...scope,policyRevision:2,executionMode:'offline',flags:DEFAULT_POLICY_FLAGS})
    .then(()=>{record.closed=true;}).catch(()=>{record.closed=false;process.exitCode=1;});
  record.finishedAt=new Date().toISOString();
  await writeFile(receiptPath, JSON.stringify(record,null,2));
  await store.close();
  console.log(JSON.stringify({result:record.result,failure:record.failure,
    agentTurns:record.agentTurns.length,toolCalls:record.toolCalls,storyCalls:record.storyCalls.length,
    observed:record.observed}));
}
