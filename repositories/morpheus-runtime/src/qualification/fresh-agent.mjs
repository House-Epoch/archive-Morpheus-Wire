#!/usr/bin/env node
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {writeFile} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createConnectedDispatcher} from '../hosts/connected-host.mjs';
import {createMcpHost} from '../hosts/mcp.mjs';
import {scorePublicTimingPath} from './public-path-score.mjs';
export {scorePublicTimingPath} from './public-path-score.mjs';

export const PARTICIPATION_MODES = Object.freeze(['hands_on','collaborate','delegate']);
const SAFE_TOOLS = new Set(['catalog.list','skills.discover','skills.read','story.inspect','story.patchTimePoint']);
const TOOL_BUDGET = 24;
const TURN_BUDGET = 12;

function requireApplied(result) {
  if (!['applied','prepared','unchanged'].includes(result?.outcome)) {
    throw new Error(result?.error?.code ?? 'public_command_failed');
  }
  return result.data;
}
function bounded(value, fallback, maximum) {
  if (value === undefined) return fallback;
  if (!Number.isInteger(value) || value < 1 || value > maximum) throw new Error(`Budget must be an integer from 1 to ${maximum}`);
  return value;
}

/** No Story/Media implementations: every action crosses the injected public dispatcher.
 * The default driver is scripted and must never be reported as a cold model seat.
 * A live seat is caller-supplied and requires a separate explicit opt-in.
 */
export async function runPublicFreshAgentTrial({
  dispatcher, projectId, profile, allowFixtureEdit = false,
  seat = null, allowManualLive = false, maxTurns = TURN_BUDGET, maxToolCalls = TOOL_BUDGET,
  deltaSeconds = 0.25, sessionId = 'session_'+crypto.randomUUID(), onProgress = async()=>{},
} = {}) {
  if (!dispatcher?.dispatch || !projectId || !PARTICIPATION_MODES.includes(profile)) throw new Error('Public dispatcher, project and known participation mode required');
  if (seat && !allowManualLive) throw new Error('A real seat requires explicit manual live opt-in');
  maxTurns = bounded(maxTurns, TURN_BUDGET, TURN_BUDGET);
  maxToolCalls = bounded(maxToolCalls, TOOL_BUDGET, TOOL_BUDGET);
  if (deltaSeconds !== 0.25) throw new Error('This bounded fixture exercise changes duration by exactly 0.25 seconds');
  const trace=[], mode='scripted_protocol', prefix='req_fresh_'+sessionId;
  let toolCalls=0, modelCalls=0, finalText='';
  const progress=async(stage,extra={})=>onProgress({sessionId,profile,stage,modelCalls,toolCalls,
    trace:structuredClone(trace),latestAssistantText:finalText,...extra});
  const mcp=createMcpHost({dispatcher});
  const tools=mcp.listTools().filter(t=>SAFE_TOOLS.has(t.name));
  for (const name of SAFE_TOOLS) if (!tools.some(t=>t.name===name)) throw new Error('Public tool is absent: '+name);
  const inspect=async()=>requireApplied(await dispatcher.dispatch({contract:'runtime.command/1',contractVersion:'1.0.0',
    projectId,requestId:prefix+'_observer_'+crypto.randomUUID(),operation:'story.inspect',payload:{limit:1}}));
  // Independent before/after observer reads are public too; they are never fed privately to a live seat.
  try {
  await progress('starting');
  const before=await inspect(), first=before.timePoints?.[0];
  if (!first || !before.sourceId) throw new Error('An existing manually authored fixture TimePoint is required');
  const firstId=first.tpId, oldDuration=first.durationSeconds;
  async function call(name,args={}) {
    if (++toolCalls>maxToolCalls) throw new Error('Public tool-call budget exhausted');
    if (!SAFE_TOOLS.has(name)) throw new Error('Harness denies tools outside this no-generation exercise');
    if (args.projectId && args.projectId!==projectId) throw new Error('Harness denies cross-project calls');
    if (name==='story.patchTimePoint') {
      if (!allowFixtureEdit) throw new Error('Fixture edit requires --edit-fixture');
      const payload=args.payload ?? {};
      if (payload.sourceId!==before.sourceId || payload.tpId!==firstId
        || Object.keys(payload.patch ?? {}).some(k=>!['duration_seconds','duration_source'].includes(k))
        || payload.patch.duration_seconds!==oldDuration+deltaSeconds || payload.patch.duration_source!=='user_edit') {
        throw new Error('Harness permits only the explicitly requested quarter-second edit to the inspected first beat');
      }
    }
    const requestId=prefix+'_'+toolCalls;
    const rpc=await mcp.handleRpcMessage({jsonrpc:'2.0',id:toolCalls,method:'tools/call',
      params:{name,arguments:{...args,projectId,requestId}}});
    if (rpc.error) throw new Error(rpc.error.message);
    const result=rpc.result.structuredContent;
    trace.push({index:toolCalls,requestId,operation:name,args:{...args,projectId,requestId},outcome:result.outcome,
      error:result.error ?? null,skillId:result.data?.skillId ?? null,layer:result.data?.layer ?? null,
      compatibleContracts:result.data?.compatibleContracts ?? [],publicOperations:(result.data?.operationBindings ?? []).filter(binding=>binding.available).map(binding=>binding.operation),
      releaseDigest:result.data?.releaseDigest ?? null,version:result.data?.version ?? null,nextSkillId:result.data?.next ?? null,
      discoveredSkills:result.data?.layer==='entry' ? (result.data.items ?? []).map(x=>({skillId:x.skillId,version:x.version,releaseDigest:x.releaseDigest})) : [],
      inspection: name==='story.inspect' && result.data ? {sourceId:result.data.sourceId,tpIds:(result.data.timePoints ?? []).map(x=>x.tpId)} : null,
      participationMode:result.data?.participationPolicy?.mode ?? null,
      contractIds:result.data?.contractFragments?.map(x=>x.contractId) ?? [],
      returnedCount:result.data?.returnedCount ?? null,remainingItems:result.data?.remainingItems ?? null});
    await progress('tool_observed');
    return result;
  }

  if (!seat) {
    // Scripted driver proves public operations, not model comprehension or autonomy.
    requireApplied(await call('catalog.list',{payload:{kind:'tools'}}));
    const entry=requireApplied(await call('skills.discover',{payload:{role:'orchestrator',participationProfile:profile,limit:2}}));
    const chosen=entry.items.find(x=>x.skillId==='storyhouse/story-atom-two-step');
    if (!chosen) throw new Error('Role-specific Story skill was not discovered');
    const task=requireApplied(await call('skills.read',{payload:{skillId:chosen.skillId,layer:'task',pinnedVersion:chosen.version,expectedReleaseDigest:chosen.releaseDigest,participationProfile:profile}}));
    if (!task.playbookMarkdown || !task.compatibleContracts.includes('story.time_point/1')) throw new Error('Task lacks its actual body/contract choices');
    assert.equal(task.participationConstraints.expandsSpendAuthorization,false);
    assert.equal(task.participationConstraints.overridesNoGenerationInstruction,false);
    const fragment=requireApplied(await call('skills.read',{payload:{skillId:chosen.skillId,layer:'contract',pinnedVersion:chosen.version,
      participationProfile:profile,expectedReleaseDigest:chosen.releaseDigest,contractIds:['story.time_point/1']}}));
    if (!fragment.contractFragments[0]?.schema?.properties) throw new Error('Generated contract fragment is absent');
    const current=requireApplied(await call('story.inspect',{payload:{sourceId:before.sourceId,limit:1}}));
    if (allowFixtureEdit) requireApplied(await call('story.patchTimePoint',{expectedRevision:current.timePoints[0].revision,
      payload:{sourceId:current.sourceId,tpId:firstId,patch:{duration_seconds:oldDuration+deltaSeconds,duration_source:'user_edit'}}}));
    requireApplied(await call('story.inspect',{payload:{sourceId:before.sourceId,limit:1}}));
    requireApplied(await call('skills.read',{payload:{skillId:task.next,layer:'task',participationProfile:profile}}));
  } else {
    if (typeof seat.next!=='function') throw new Error('Manual live seat must implement next({messages,tools,maxOutputTokens,signal})');
    const messages=[{role:'user',content:`You are a fresh outside agent using only these public tools. Project: ${projectId}. Participation mode: ${profile}. Discover the appropriate role-specific Story skill, read its task and one generated contract fragment, inspect the first existing story beat, ${allowFixtureEdit ? 'increase its duration by exactly 0.25 seconds using an explicit user edit' : 'leave it unchanged'}, inspect the result and read the next relevant skill. Preserve dialogue, speaker and entity identities. No model comprehension, images, audio, video, generation, external dispatch, or private tools. Apply the discovered participation guidance; this explicit edit request is already authorized. Finish with a concise factual report.`}];
    let completed=false;
    for(let turn=0;turn<maxTurns;turn++) {
      modelCalls++;
      const reply=await seat.next({messages:structuredClone(messages),tools,maxOutputTokens:1200,signal:AbortSignal.timeout(60000)});
      if (!reply || !Array.isArray(reply.toolCalls)) throw new Error('Seat response requires toolCalls array');
      finalText=reply.text ?? '';
      await progress('model_observed',{modelUsage:reply.usage ?? null,toolNames:reply.toolCalls.map(item=>item.name)});
      messages.push({role:'assistant',content:reply.text ?? '',toolCalls:reply.toolCalls});
      if (!reply.toolCalls.length) {completed=true;break;}
      for(const invocation of reply.toolCalls) {
        const result=await call(invocation.name,invocation.arguments);
        messages.push({role:'tool',toolCallId:invocation.id ?? String(toolCalls),name:invocation.name,content:JSON.stringify(result)});
      }
    }
    if (!completed) throw new Error('Manual live-seat turn budget exhausted before completion; do not silently retry');
  }
  const after=await inspect(), changed=after.timePoints?.[0];
  const untouched=point=>JSON.stringify({tpId:point.tpId,dialogue:point.dialogue,presentEntityIds:point.presentEntityIds,
    mentionedEntityIds:point.mentionedEntityIds,locationEntityId:point.locationEntityId});
  const identityAndDialoguePreserved=untouched(first)===untouched(changed);
  const editVerified=allowFixtureEdit ? changed.durationSeconds===oldDuration+deltaSeconds && changed.revision>first.revision
    : changed.durationSeconds===oldDuration;
  const pathScore=scorePublicTimingPath({trace,profile,sourceId:before.sourceId,tpId:firstId,allowFixtureEdit});
  const completePath=pathScore.completePath;
  const receipt={sessionId,profile,editRequested:allowFixtureEdit,evidenceScope:seat?'external_seat_protocol_trial':'scripted_public_protocol',
    transport:dispatcher.transport ?? 'in_process_or_injected',
    pathScore,driver:seat?'manual_live_seat':mode,modelCalls,toolCalls,completePath,identityAndDialoguePreserved,editVerified,
    behaviorEvidence:{finalText,intentionalTestUserRequests:1,additionalUserInterventions:0,
      note:'The initial quarter-second edit request is already authorized. No synthetic follow-up, hidden repair or paid retry is inserted.'},
    passed:completePath&&identityAndDialoguePreserved&&editVerified,
    freshModelSeatQualified:false,
    limits:['One protocol/trial per mode does not satisfy T25 three independent model runs per seat/profile.',
      'Mode-specific instructions were retrieved. Scripted execution does not prove model obedience, intervention rate or autonomous recovery.',
      'Separate owner phase commands support frozen lexicon review and pinned Time Graph continuation. This exercise invokes no comprehension/provider call and does not qualify model behavior at that checkpoint.',
      'The generic live-seat adapter must honor maxOutputTokens and signal. The separately supported GPT gateway fixes provider and budget; credentials are never bundled.'],
    observer:{sourceId:before.sourceId,tpId:firstId,beforeRevision:first.revision,afterRevision:changed.revision,
      beforeDurationSeconds:oldDuration,afterDurationSeconds:changed.durationSeconds},trace};
  await progress('finished',{receipt});
  return receipt;
  } catch(error) {
    error.partialReceipt={sessionId,profile,passed:false,modelCalls,toolCalls,trace:structuredClone(trace),
      latestAssistantText:finalText,error:{code:error.code ?? error.name,message:error.message}};
    await progress('failed',{failure:error.partialReceipt});
    throw error;
  }
}

export async function runPublicFreshAgentSuite(options) {
  if (options.createSeat && options.allowManualLive !== true) throw new Error('A real seat factory requires explicit manual live opt-in');
  const reports=[];
  for(const profile of options.profiles ?? PARTICIPATION_MODES) {
    const seat=options.createSeat ? await options.createSeat({profile,maxOutputTokens:1200,noGeneration:true}) : null;
    reports.push(await runPublicFreshAgentTrial({...options,profile,seat}));
  }
  return {passed:reports.every(x=>x.passed),evidenceScope:options.createSeat?'bounded_manual_live_trials':'scripted_public_protocol',
    t25FullyQualified:false,reports};
}

async function main() {
  const args=process.argv.slice(2), get=name=>{const i=args.indexOf(name);return i>=0?args[i+1]:null;};
  if (args.includes('--help')) {
    console.log('node fresh-agent.mjs --base-url http://127.0.0.1:PORT --project PROJECT --edit-fixture --output receipt.json\nDefault: scripted no-model public protocol, three modes. Optional --manual-live-seat ./trusted-adapter.mjs explicitly enables its createSeat export; max 12 calls/mode and 1200 requested output tokens/call. No provider credentials or adapter included. Bearer auth uses MORPHEUS_BEARER_TOKEN. Use only a disposable, manually authored project.');return;
  }
  const baseUrl=get('--base-url'), projectId=get('--project');
  if (!baseUrl||!projectId) throw new Error('--base-url and --project required; use --help');
  const url=new URL(baseUrl);
  if (!['127.0.0.1','localhost','[::1]'].includes(url.hostname)) throw new Error('This local qualification harness only connects to loopback hosts');
  const manual=get('--manual-live-seat');
  const createSeat=manual ? (await import(pathToFileURL(path.resolve(manual)).href)).createSeat : null;
  if (manual && typeof createSeat!=='function') throw new Error('Manual adapter must export createSeat');
  const receipt=await runPublicFreshAgentSuite({dispatcher:createConnectedDispatcher({baseUrl,token:process.env.MORPHEUS_BEARER_TOKEN}),
    projectId,allowFixtureEdit:args.includes('--edit-fixture'),allowManualLive:Boolean(manual),createSeat,
    maxTurns:get('--max-turns')?Number(get('--max-turns')):TURN_BUDGET,
    maxToolCalls:get('--max-tool-calls')?Number(get('--max-tool-calls')):TOOL_BUDGET});
  const output=get('--output');if(output)await writeFile(output,JSON.stringify(receipt,null,2)+'\n');
  console.log(JSON.stringify(receipt));process.exitCode=receipt.passed?0:1;
}
if (process.argv[1] && import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) main().catch(error=>{console.error(error.message);process.exitCode=1;});
