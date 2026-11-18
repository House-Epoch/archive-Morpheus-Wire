import crypto from 'node:crypto';
import { canonicalizeJcs,validateContract } from '@morpheus/contracts';
import {safeDeliverPendingOutbox} from './outbox-delivery.mjs';
import { assembleAgentWorkPacket } from '../../context/index.mjs';
import { createSpanContext } from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  commandLifecycleEventId,
  upsertAgentSessionInTx,
  getAgentSessionInTx,
  insertOutboxEventInTx,
  updateRunStatusInTx,
} from './store.mjs';

function toSessionDto(row) {
  const dto = {
    contract: 'runtime.agent_session/1',
    sessionId: row.session_id,
    projectId: row.project_id,
    runId: row.run_id ?? 'run_none',
    generation: Number(row.host_generation),
    state: row.status,
  };
  const check = validateContract('runtime.agent_session/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid runtime.agent_session/1: ${JSON.stringify(check.errors)}`);
  }
  return dto;
}

/**
 * Describes actual host adapter capabilities without probing paid models (H19).
 */
export function describeHostCapabilities({
  hostId = 'morpheus-external-host',
  adapterVersion = '1.0.0',
  supportsNativeHooks = false,
  supportsResume = true,
  supportsSteer = false,
  maxContextTokens = 16000,
} = {}) {
  const dto = {
    contract: 'runtime.agent_host_capabilities/1',
    hostId,
    adapterVersion,
    supportsNativeHooks,
    supportsResume,
    supportsSteer,
    maxContextTokens,
  };
  const check = validateContract('runtime.agent_host_capabilities/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid runtime.agent_host_capabilities/1: ${JSON.stringify(check.errors)}`);
  }
  return dto;
}

/**
 * Attaches a logical or managed agent session, firing `agent.session.attaching` and `agent.session.attached`.
 */
export async function attachAgentSession({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  sessionId = `sess_${crypto.randomUUID()}`,
  agentName,
  provider = 'external',
  hostGeneration = 1,
  requestedMode = 'external',
  hostCapabilities = null,
  requireResume = false,
  spanContext = createSpanContext(),
}) {
  if (hookDispatcher) {
    const prep = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.session.attaching',
      projectId,
      ownerAuthId,
      runId,
      input: { hostCapabilities, requestedMode, requireResume, nextGeneration: hostGeneration },
      spanContext,
    });
    if (!prep.ok) {
      return {
        ok: false,
        code: prep.denialCode,
        fallbackPath: prep.blockDetail?.detail?.fallbackPath ?? 'external_work_packet',
        hookResult: prep,
      };
    }
  }

  const attachmentEventId=commandLifecycleEventId('session-attachment:'+ownerAuthId+':'+projectId+':'+sessionId+':'+hostGeneration);
  const row = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const saved = await upsertAgentSessionInTx(tx, {
      sessionId,
      projectId,
      ownerAuthId,
      runId,
      agentName,
      provider,
      hostGeneration,
      status: 'attached',
    });
    await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: sessionId,
      aggregateRev: hostGeneration,
      eventType: 'agent.session.attached',
      eventId:attachmentEventId,postHookBoundary:'agent.session.attached',postHookInput:{sessionId,generation:hostGeneration,state:saved.status},
      payload: { runId, sessionId, agentName, provider, generation: hostGeneration },
    });
    return saved;
  });

  if (hookDispatcher) {
    await safeDeliverPendingOutbox({sql,hookDispatcher,projectId,ownerAuthId,eventIds:[attachmentEventId]});
  }

  return {
    ok: true,
    session: toSessionDto(row),
  };
}

/**
 * Reads an agent session strictly scoped to (projectId, ownerAuthId).
 */
export async function readAgentSession({ sql, projectId, ownerAuthId, sessionId }) {
  const row = await withRuntimeTx(sql, ownerAuthId, (tx) =>
    getAgentSessionInTx(tx, { sessionId, projectId, ownerAuthId }),
  );
  return row ? toSessionDto(row) : null;
}

/**
 * Prepares a bounded `runtime.agent_work_packet/1` for `agent.prepareTurn` with D12 job-scoped tools,
 * explicit role (`concierge | orchestrator | worker | engine`), bounded context & skill pins.
 */
export async function prepareAgentTurn({
  sql = null,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  sessionId = null,
  expectedGeneration = undefined,
  role,
  objective,
  requestedTools = null,
  allowedToolsOverride = null,
  allowedWriteFacets = [],
  skillBindings = [],
  skillStatuses = {},
  isExistingRun = false,
  requiredContract = null,
  contextItems = [],
  requiredContextIds = [],
  readRevision = 1,
  currentRevisions = null,
  budget = {},
  acceptedReceiptRefs = [],
  checkpointId = null,
  pendingUncertainEffects = [],
  nextActionCandidates = [],
  pinnedSnapshot = null,
  liveSnapshot = null,
  policyContext = null,
  spanContext = createSpanContext(),
}) {
  if (hookDispatcher) {
    const prep = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.turn.preparing',
      projectId,
      ownerAuthId,
      runId,
      input: { role, objective },
      spanContext,
    });
    if (!prep.ok) {
      return { ok: false, code: prep.denialCode, hookResult: prep };
    }
  }

  const assembled = assembleAgentWorkPacket({
    projectId,
    runId,
    role,
    objective,
    requestedTools,
    allowedToolsOverride,
    allowedWriteFacets,
    skillBindings,
    skillStatuses,
    isExistingRun,
    requiredContract,
    contextItems,
    requiredContextIds,
    readRevision,
    budget,
    acceptedReceiptRefs,
    checkpointId,
    pendingUncertainEffects,
    nextActionCandidates,
  });

  if (!assembled.ok) {
    return {
      ok: false,
      code: assembled.code,
      detail: assembled.errors ?? assembled.deniedTools ?? null,
    };
  }

  if (hookDispatcher) {
    const ctxHook = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.context.selected',
      projectId,
      ownerAuthId,
      runId,
      input: {
        readRevision,
        contextDigest: assembled.contextDigest,
        requiresBoundedFollowupReads: assembled.requiredOmittedIds.length > 0,
        readSet: assembled.readSet,
        currentRevisions,
      },
      spanContext,
    });
    if (!ctxHook.ok) {
      return { ok: false, code: ctxHook.denialCode, hookResult: ctxHook };
    }

    const skillHook = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.skill.bound',
      projectId,
      ownerAuthId,
      runId,
      input: { skillBindings, skillStatuses, isExistingRun, requiredContract },
      spanContext,
    });
    if (!skillHook.ok) {
      return { ok: false, code: skillHook.denialCode, hookResult: skillHook };
    }

    let sessionRow = null;
    if (sql && sessionId) {
      sessionRow = await withRuntimeTx(sql, ownerAuthId, (tx) =>
        getAgentSessionInTx(tx, { sessionId, projectId, ownerAuthId }),
      );
    }

    const startHook = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.turn.starting',
      projectId,
      ownerAuthId,
      runId,
      input: {
        session: sessionRow,
        expectedGeneration,
        pinnedSnapshot,
        liveSnapshot,
        policyContext,
      },
      spanContext,
    });
    if (!startHook.ok) {
      return { ok: false, code: startHook.denialCode, hookResult: startHook };
    }
  }

  return {
    ok: true,
    ...assembled,
  };
}

/**
 * Records an observed host/agent lifecycle event (`agent.turn.ended`, `agent.session.lost`).
 * Never marks a run completed from a host exit code or prose (H12, H13).
 */
export async function reportAgentEvent({sql,hookDispatcher,projectId,ownerAuthId,runId,sessionId,kind,detail={},requestId=crypto.randomUUID(),spanContext=createSpanContext()}) {
  if(!sql)return {ok:false,code:'session_observation_store_unavailable'};
  const outboxId=commandLifecycleEventId('agent-observation:'+ownerAuthId+':'+projectId+':'+requestId);
  const inputDigest=crypto.createHash('sha256').update(canonicalizeJcs({runId,sessionId,kind,detail})).digest('hex');
  const persisted=await withRuntimeTx(sql,ownerAuthId,async tx=>{
    const session=await getAgentSessionInTx(tx,{sessionId,projectId,ownerAuthId});
    if(!session||session.run_id!==runId)return {ok:false,code:'session_not_found'};
    if(detail.hostGeneration!==undefined&&detail.hostGeneration!==Number(session.host_generation))return {ok:false,code:'stale_session_generation'};
    const [prior]=await tx`SELECT payload FROM runtime_private.hook_receipts WHERE receipt_id=${'outbox_'+outboxId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid`;
    if(prior){if(prior.payload.payload.inputDigest!==inputDigest)return {ok:false,code:'agent_observation_digest_conflict'};return {ok:true,event:prior.payload.payload.event,session};}
    const event={contract:'runtime.agent_event/1',eventId:'aevt_'+outboxId,sessionId,kind,observedAt:new Date().toISOString(),detail};
    if(!validateContract(event.contract,event).valid)throw Object.assign(new Error('invalid_agent_event'),{code:'invalid_agent_event'});
    let updated=session;
    if(kind==='session_lost'||kind==='host_crashed'){
      updated=await upsertAgentSessionInTx(tx,{sessionId,projectId,ownerAuthId,runId,agentName:session.agent_name,provider:session.provider,hostGeneration:Number(session.host_generation),status:'lost'});
      await tx`UPDATE runtime_private.runs SET status='paused',updated_at=now() WHERE run_id=${runId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid AND status NOT IN ('completed','cancelled')`;
    }
    await insertOutboxEventInTx(tx,{eventId:outboxId,projectId,ownerAuthId,aggregateId:sessionId,aggregateRev:Number(session.host_generation),
      eventType:kind==='turn_ended'?'agent.turn.ended':kind==='session_lost'||kind==='host_crashed'?'agent.session.lost':'agent.observation',
      payload:{runId,sessionId,kind,inputDigest,event},
      ...(kind==='turn_ended'?{turnEndInput:{sessionId,kind,exitCode:detail.exitCode??null,hostGeneration:Number(session.host_generation),observationEventId:event.eventId}}:{}),
    });
    return {ok:true,event,session:updated};
  });
  if(!persisted.ok)return persisted;
  const lifecycleDelivery=await safeDeliverPendingOutbox({sql,hookDispatcher,projectId,ownerAuthId,eventIds:[outboxId]});
  return {ok:true,event:persisted.event,session:toSessionDto(persisted.session),hookResult:null,lifecycleDelivery};
}

/**
 * Detaches a session without cancelling or completing the run.
 */
export async function detachAgentSession({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  sessionId,
  ownedTempHandles = [],
  requestId = crypto.randomUUID(),
  spanContext = createSpanContext(),
}) {
  const detachEventId=commandLifecycleEventId('session-detachment:'+ownerAuthId+':'+projectId+':'+requestId);
  const row = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const existing = await getAgentSessionInTx(tx, { sessionId, projectId, ownerAuthId });
    if (!existing) return null;
    const saved = await upsertAgentSessionInTx(tx, {
      sessionId,
      projectId,
      ownerAuthId,
      runId,
      agentName: existing.agent_name,
      provider: existing.provider,
      hostGeneration: Number(existing.host_generation),
      status: 'ended',
    });
    await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: sessionId,
      aggregateRev: Number(existing.host_generation),
      eventType: 'agent.session.detaching',
      eventId:detachEventId,postHookBoundary:'agent.session.detaching',postHookInput:{sessionId,ownedTempHandles},
      payload: { runId, sessionId },
    });
    return saved;
  });

  if (hookDispatcher) {
    await safeDeliverPendingOutbox({sql,hookDispatcher,projectId,ownerAuthId,eventIds:[detachEventId]});
  }

  return row ? { ok: true, session: toSessionDto(row) } : { ok: false, code: 'session_not_found' };
}
