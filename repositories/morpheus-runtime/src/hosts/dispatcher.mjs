import crypto from 'node:crypto';
import {
  computeRequestDigest,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  createSpanContext,
  sanitizeTelemetryPayload,
  redactSecretString,
} from '../observability/trace-and-report.mjs';
import {
  selectBoundedContext,
  assembleAgentWorkPacket,
} from '../context/index.mjs';
import {
  createHookRegistry,
  createHookDispatcher,
} from '../hooks/index.mjs';
import {
  withRuntimeTx,
  findOrClaimCommandReceiptInTx,
  saveCommandReceiptInTx,
  buildCommandReceiptId,
  commandLifecycleEventId,
  ensureCommandLifecycleInTx,
  processLifecycleEvent,
  safeDeliverPendingOutbox,
  startRun,
  readRun,
  readRunEvents,
  evaluateRunCompletion,
  describeHostCapabilities,
  attachAgentSession,
  readAgentSession,
  prepareAgentTurn,
  reportAgentEvent,
  detachAgentSession,
  saveCheckpoint,
  handoffAgent,
  resumeRun,
  requestCancelRun,
} from '../application/runs/index.mjs';
import {
  setByoConnection,
  listByoConnections,
  verifyByoConnection,
  removeByoConnection,
} from './connections.mjs';
import {
  OPERATION_BY_NAME,
  getCatalog,
  getRuntimeCapabilities,
} from './catalog.mjs';
import {
  buildGuidedHarnessQueue,
  evaluateHarnessSubmission,
  synthesizeEngineMadeCards,
  extractIntakeScript,
  estimateVideoQualityTable,
  issueVideoQualityApproval,
  verifyVideoQualityGate,
  createV2ProjectStore,
  checkSpatialPrevisGrounding,
  buildDeliveryScorecard,
} from '../concierge/index.mjs';

function makeResult({
  requestId,
  outcome,
  requestDigestSha256 = null,
  revision = 0,
  data = null,
  error = null,
}) {
  const res = {
    contract: 'runtime.result/1',
    requestId,
    outcome,
    ...(requestDigestSha256 ? { requestDigestSha256 } : {}),
    revision,
    data: data !== null ? sanitizeTelemetryPayload(data) : null,
    error: error
      ? {
          code: String(error.code ?? 'runtime_error'),
          jsonPath: error.jsonPath ? String(error.jsonPath) : '$',
          message: redactSecretString(String(error.message ?? 'Error')),
          retryable: Boolean(error.retryable),
        }
      : null,
  };
  const scan = scanForForbiddenByoOrWalletFields(res.data);
  if (!scan.valid) {
    throw new Error(`Response failed BYO/wallet safety scan: ${JSON.stringify(scan.violations)}`);
  }
  const check = validateContract('runtime.result/1', res);
  if (!check.valid) {
    throw new Error(`Invalid runtime.result/1: ${JSON.stringify(check.errors)}`);
  }
  return res;
}

/**
 * Creates the ONE single command dispatcher powering HTTP, SDK, CLI, and MCP.
 */
export function createRuntimeDispatcher({
  sql = null,
  hookRegistry = createHookRegistry(),
  hookDispatcher = null,
  domainHandlers = {},
  adapters = {},
  v2Ports = {},
  projectStore = null,
  masterKey = null,
  skillsCatalog = null,
  onTelemetryEvent = null,
} = {}) {
  const hooks = hookDispatcher ?? createHookDispatcher({
    registry: hookRegistry,
    sql,
    onTelemetryEvent,
  });

  const memoryIdempotency = new Map();
  const memoryLifecycle = new Map();
  const lifecycleDiagnostics = new Map();
  const commandFlights=new Map(),deliveryFlights=new Map();
  const memoryVault = sql ? null : new Map();
  const effectiveMasterKey = masterKey ?? (sql ? null : crypto.randomBytes(32));
  const activeProjectStore = projectStore ?? createV2ProjectStore();

  function receiptIdentity(operationSpec,authContext,command){
    return buildCommandReceiptId({ownerNamespace:operationSpec.owner,principalId:authContext.principalId??authContext.ownerAuthId,projectId:command.projectId,requestId:command.requestId});
  }

  async function lookupCommitted({operationSpec,authContext,command,requestDigestSha256}){
    if(operationSpec.idempotencyScope==='read_only')return null;
    const receiptId=receiptIdentity(operationSpec,authContext,command),eventId=commandLifecycleEventId(receiptId);
    if(!sql){
      const prior=memoryIdempotency.get(receiptId);
      return prior?{replayed:true,conflict:prior.requestDigestSha256!==requestDigestSha256,data:prior.result,receiptId,eventId}:null;
    }
    return withRuntimeTx(sql,authContext.ownerAuthId,async tx=>{
      const found=await findOrClaimCommandReceiptInTx(tx,{ownerNamespace:operationSpec.owner,principalId:authContext.principalId??authContext.ownerAuthId,
        projectId:command.projectId,ownerAuthId:authContext.ownerAuthId,requestId:command.requestId,requestDigestSha256});
      if(found.status==='new')return null;
      if(found.status==='conflict')return {replayed:false,conflict:true,receiptId,eventId};
      await ensureCommandLifecycleInTx(tx,{receiptId,projectId:command.projectId,ownerAuthId:authContext.ownerAuthId,
        operation:command.operation,requestId:command.requestId,requestDigestSha256,result:found.existing.result});
      return {replayed:true,conflict:false,data:found.existing.result,receiptId,eventId};
    });
  }

  async function deliverCommitted(command,authContext,idem){
    if(!idem.eventId)return;
    const key=authContext.ownerAuthId+':'+command.projectId+':'+idem.eventId;
    if(deliveryFlights.has(key))return deliveryFlights.get(key);
    const work=(async()=>{
      try{
        if(sql)return safeDeliverPendingOutbox({sql,hookDispatcher:hooks,projectId:command.projectId,ownerAuthId:authContext.ownerAuthId,onTelemetryEvent});
        const event=memoryLifecycle.get(idem.eventId);
        if(!event)return;
        return processLifecycleEvent({event,hookDispatcher:hooks,
          persist:async patch=>{const updated={...memoryLifecycle.get(idem.eventId),...patch};memoryLifecycle.set(idem.eventId,updated);return updated;},
          acknowledge:async()=>({ok:true,deduplicated:false}),
          diagnostic:async report=>{lifecycleDiagnostics.set(idem.eventId,report);if(onTelemetryEvent)await onTelemetryEvent(report);},
        });
      }catch(error){lifecycleDiagnostics.set(idem.eventId,{code:error.code??'post_commit_delivery_deferred',committedPreserved:true});}
    })();
    deliveryFlights.set(key,work);
    try{return await work;}finally{deliveryFlights.delete(key);}
  }

  async function finishCommitted(command,authContext,requestDigestSha256,idem){
    if(idem.conflict)return makeResult({requestId:command.requestId,requestDigestSha256,outcome:'conflict',error:{code:'idempotency_digest_mismatch',message:'Request ID already committed with different semantic input'}});
    await deliverCommitted(command,authContext,idem);
    const out=idem.data;
    return makeResult({requestId:command.requestId,requestDigestSha256,outcome:idem.replayed?'unchanged':out.outcome??'applied',revision:out.revision??0,data:out.data??null,error:out.error??null});
  }

  async function checkOrRecordIdempotency({operationSpec,authContext,command,requestDigestSha256,executeFn}){
    if(operationSpec.idempotencyScope==='read_only')return {replayed:false,conflict:false,data:await executeFn()};
    const receiptId=receiptIdentity(operationSpec,authContext,command),eventId=commandLifecycleEventId(receiptId);
    if(commandFlights.has(receiptId)){
      await commandFlights.get(receiptId);
      return lookupCommitted({operationSpec,authContext,command,requestDigestSha256});
    }
    const work=(async()=>{
      const prior=await lookupCommitted({operationSpec,authContext,command,requestDigestSha256});
      if(prior)return prior;
      const data=await executeFn();
      if(sql){
        await withRuntimeTx(sql,authContext.ownerAuthId,tx=>saveCommandReceiptInTx(tx,{receiptId,projectId:command.projectId,ownerAuthId:authContext.ownerAuthId,
          operation:command.operation,requestId:command.requestId,requestDigestSha256,result:data}));
      }else{
        memoryIdempotency.set(receiptId,{requestDigestSha256,result:data});
        memoryLifecycle.set(eventId,{eventId,projectId:command.projectId,ownerAuthId:authContext.ownerAuthId,aggregateId:receiptId,
          committedReceiptId:receiptId,commitHookPending:true,deliveredAt:null,payload:{requestId:command.requestId,operation:command.operation,runId:command.payload?.runId??'run_none'}});
      }
      return {replayed:false,conflict:false,data,receiptId,eventId};
    })();
    commandFlights.set(receiptId,work);
    try{return await work;}finally{commandFlights.delete(receiptId);}
  }

  async function executeOperation(command, authContext, spanContext) {
    const { operation, projectId, requestId, payload } = command;
    const ownerAuthId = authContext.ownerAuthId;
    const principalId = authContext.principalId ?? ownerAuthId;
    const activeAdapters = { ...adapters, ...(authContext.adapters ?? {}) };

    switch (operation) {
      case 'runtime.capabilities':
        return { outcome: 'applied', data: getRuntimeCapabilities() };

      case 'skills.discover':
      case 'skills.read': {
        const port = v2Ports.skills;
        const fn = operation === 'skills.discover' ? port?.discover : port?.read;
        return typeof fn === 'function'
          ? fn({projectId,ownerAuthId,principalId,payload})
          : {outcome:'blocked',data:null,error:{code:'skills_port_not_configured',message:'The shipped skill foundry is not configured on this host.'}};
      }

      case 'catalog.list':
        if (payload.kind === 'skills' && skillsCatalog === null) {
          if (typeof v2Ports.skills?.discover !== 'function') return {outcome:'blocked',data:null,error:{code:'skills_port_not_configured',message:'The shipped skill foundry is not configured on this host.'}};
          const found = await v2Ports.skills.discover({projectId,payload:{limit:6}});
          return {...found,data:found.data ? {kind:'skills',...found.data} : null};
        }
        return {
          outcome: 'applied',
          data: {
            kind: payload.kind ?? 'tools',
            items: getCatalog(payload.kind ?? 'tools', { hookRegistry, skillsCatalog: skillsCatalog ?? [] }),
          },
        };

      case 'connections.set': {
        const dto = await setByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
          authMode: payload.authMode ?? payload.auth_mode ?? null,
          plaintextSecret: payload.plaintextSecret ?? payload.plaintext_secret ?? null,
          cliCommandRef: payload.cliCommandRef ?? payload.cli_command_ref ?? null,
          masterKey: effectiveMasterKey,
          keyVersion: payload.keyVersion ?? 1,
        });
        return { outcome: 'applied', data: dto };
      }

      case 'connections.list': {
        const list = await listByoConnections({ sql, memoryVault, ownerAuthId });
        return { outcome: 'applied', data: { connections: list } };
      }

      case 'connections.verify': {
        const verified = await verifyByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
          masterKey: effectiveMasterKey,
          verifyProbeFn: activeAdapters.verifyProbeFn ?? null,
        });
        return {
          outcome: verified.verified ? 'applied' : 'blocked',
          data: verified,
          ...(verified.verified
            ? {}
            : { error: { code: 'connection_verification_failed', message: verified.error ?? 'Invalid connection' } }),
        };
      }

      case 'connections.remove': {
        const removed = await removeByoConnection({
          sql,
          memoryVault,
          ownerAuthId,
          provider: payload.provider,
        });
        return { outcome: 'applied', data: removed };
      }

      case 'context.select': {
        const selection = selectBoundedContext({
          projectId,
          readRevision: payload.readRevision ?? 1,
          items: payload.items ?? [],
          requiredItemIds: payload.requiredItemIds ?? [],
          budget: payload.budget ?? {},
          pageSize: payload.pageSize ?? 10,
        });
        return { outcome: 'prepared', data: selection };
      }

      case 'context.assemble': {
        const assembled = assembleAgentWorkPacket({
          projectId,
          runId: payload.runId ?? `run_${crypto.randomUUID()}`,
          role: payload.role ?? 'worker',
          objective: payload.objective ?? 'Morpheus context assembly',
          requestedTools: payload.requestedTools ?? null,
          allowedToolsOverride: payload.allowedToolsOverride ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          isExistingRun: Boolean(payload.isExistingRun),
          requiredContract: payload.requiredContract ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          checkpointId: payload.checkpointId ?? null,
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          nextActionCandidates: payload.nextActionCandidates ?? [],
        });
        return assembled.ok
          ? { outcome: 'prepared', data: assembled }
          : { outcome: 'blocked', data: null, error: { code: assembled.code, message: assembled.code } };
      }

      case 'agent.describeHost': {
        if (payload.hostId === 'morpheus-callmesh-host' && v2Ports.callmesh) {
          const {pinnedVendor, engineAvailable, ...caps} = await v2Ports.callmesh.capabilities();
          return {outcome: 'applied', data: {...describeHostCapabilities(caps), engineAvailable,
            vendor: {version: pinnedVendor.packageVersion, revision: pinnedVendor.sourceRevision,
              artifactSha256: pinnedVendor.artifactSha256}}};
        }
        return { outcome: 'applied', data: describeHostCapabilities(payload) };
      }

      case 'agent.attachSession': {
        const attached = await attachAgentSession({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          agentName: payload.agentName ?? 'agent',
          provider: payload.provider ?? 'external',
          hostGeneration: payload.hostGeneration ?? 1,
          requestedMode: payload.requestedMode ?? 'external',
          hostCapabilities: payload.hostCapabilities ?? null,
          requireResume: Boolean(payload.requireResume),
          spanContext,
        });
        return attached.ok
          ? { outcome: 'applied', data: attached.session }
          : {
              outcome: 'blocked',
              data: { fallbackPath: attached.fallbackPath },
              error: { code: attached.code, message: `Session attach blocked: ${attached.code}` },
            };
      }

      case 'agent.readSession': {
        const session = await readAgentSession({
          sql,
          projectId,
          ownerAuthId,
          sessionId: payload.sessionId,
        });
        return session
          ? { outcome: 'applied', data: session }
          : { outcome: 'blocked', data: null, error: { code: 'session_not_found', message: 'Session not found' } };
      }

      case 'agent.prepareTurn': {
        const turn = await prepareAgentTurn({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId ?? null,
          expectedGeneration: payload.expectedGeneration,
          role: payload.role,
          objective: payload.objective,
          requestedTools: payload.requestedTools ?? null,
          allowedToolsOverride: payload.allowedToolsOverride ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          isExistingRun: Boolean(payload.isExistingRun),
          requiredContract: payload.requiredContract ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          currentRevisions: payload.currentRevisions ?? null,
          budget: payload.budget ?? {},
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          checkpointId: payload.checkpointId ?? null,
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          nextActionCandidates: payload.nextActionCandidates ?? [],
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          liveSnapshot: payload.liveSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          spanContext,
        });
        return turn.ok
          ? { outcome: 'prepared', data: turn }
          : { outcome: 'blocked', data: null, error: { code: turn.code, message: `prepareTurn blocked: ${turn.code}` } };
      }

      case 'agent.reportEvent': {
        const ev = await reportAgentEvent({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          kind: payload.kind,
          requestId,
          detail: payload.detail ?? {},
          spanContext,
        });
        return ev.ok?{outcome:'applied',data:ev}:{outcome:'blocked',data:null,error:{code:ev.code,message:'Host observation does not match an owned current session'}};
      }

      case 'agent.checkpoint': {
        const chk = await saveCheckpoint({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          principalId,
          requestId,
          runId: payload.runId,
          stepId: payload.stepId,
          sessionId: payload.sessionId ?? null,
          expectedGeneration: payload.expectedGeneration ?? null,
          checkpointId: payload.checkpointId,
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          remainingAttempts: payload.remainingAttempts ?? 2,
          nextActionCandidates: payload.nextActionCandidates ?? [],
          readSet: payload.readSet ?? [],
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          notes: payload.notes ?? '',
          spanContext,
        });
        return chk.ok
          ? { outcome: chk.outcome, data: chk }
          : { outcome: chk.outcome ?? 'blocked', data: chk, error: { code: chk.code, message: chk.code } };
      }

      case 'agent.handoff': {
        const hf = await handoffAgent({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          principalId,
          runId: payload.runId,
          stepId: payload.stepId,
          fromSessionId: payload.fromSessionId,
          toSessionId: payload.toSessionId,
          fromAgent: payload.fromAgent ?? 'worker-a',
          toAgent: payload.toAgent ?? 'worker-b',
          toRole: payload.toRole ?? 'worker',
          toProvider: payload.toProvider ?? 'external',
          expectedFromGeneration: payload.expectedFromGeneration,
          checkpointId: payload.checkpointId ?? null,
          objective: payload.objective ?? 'Continue run step',
          acceptedReceiptRefs: payload.acceptedReceiptRefs ?? [],
          remainingAttempts: payload.remainingAttempts ?? 2,
          nextActionCandidates: payload.nextActionCandidates ?? [],
          readSet: payload.readSet ?? [],
          currentRevisions: payload.currentRevisions ?? null,
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          requestedTools: payload.requestedTools ?? null,
          allowedWriteFacets: payload.allowedWriteFacets ?? [],
          pendingUncertainEffects: payload.pendingUncertainEffects ?? [],
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          liveSnapshot: payload.liveSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          reconcileFn: activeAdapters.reconcileFn ?? activeAdapters.reconcileEffectFn ?? null,
          spanContext,
        });
        return hf.ok
          ? { outcome: 'applied', data: hf }
          : { outcome: hf.outcome ?? 'blocked', data: hf, error: { code: hf.code, message: hf.code } };
      }

      case 'agent.detachSession': {
        const det = await detachAgentSession({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          sessionId: payload.sessionId,
          requestId,
          ownedTempHandles: payload.ownedTempHandles ?? [],
          spanContext,
        });
        return det.ok
          ? { outcome: 'applied', data: det.session }
          : { outcome: 'blocked', data: null, error: { code: det.code, message: det.code } };
      }

      case 'run.start': {
        const started = await startRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          objective: payload.objective,
          mode: payload.mode ?? 'offline',
          policySnapshotId: payload.policySnapshotId ?? null,
          policyFlags: payload.policyFlags,
          steps: payload.steps ?? [],
          spanContext,
        });
        return { outcome: 'applied', data: started };
      }

      case 'run.read': {
        const runData = await readRun({
          sql,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          objective: payload.objective ?? 'Morpheus execution run',
        });
        return runData
          ? { outcome: 'applied', data: runData }
          : { outcome: 'blocked', data: null, error: { code: 'run_not_found', message: 'Run not found in project scope' } };
      }

      case 'run.readEvents': {
        const events = await readRunEvents({
          sql,
          projectId,
          ownerAuthId,
          runId: payload.runId ?? null,
          after: payload.after ?? 0,
          limit: payload.limit ?? 50,
          telemetryEvents: payload.telemetryEvents ?? [],
        });
        return { outcome: 'applied', data: events };
      }

      case 'run.resume': {
        const resumed = await resumeRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          role: payload.role ?? 'worker',
          objective: payload.objective ?? null,
          uncertainEffects: payload.uncertainEffects ?? [],
          reconcileEffectFn: activeAdapters.reconcileEffectFn ?? null,
          skillBindings: payload.skillBindings ?? [],
          skillStatuses: payload.skillStatuses ?? {},
          currentRevisions: payload.currentRevisions ?? null,
          contextItems: payload.contextItems ?? [],
          requiredContextIds: payload.requiredContextIds ?? [],
          readRevision: payload.readRevision ?? 1,
          budget: payload.budget ?? {},
          pinnedSnapshot: payload.pinnedSnapshot ?? null,
          policyContext: payload.policyContext ?? null,
          spanContext,
        });
        return resumed.ok
          ? { outcome: 'applied', data: resumed }
          : { outcome: resumed.outcome ?? 'blocked', data: resumed, error: { code: resumed.code, message: resumed.code } };
      }

      case 'run.requestCancel': {
        const cancelled = await requestCancelRun({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          reason: payload.reason ?? 'user_requested',
          hostStopFn: activeAdapters.hostStopFn ?? null,
          domainCancelFn: activeAdapters.domainCancelFn ?? null,
          inFlightJobs: payload.inFlightJobs ?? [],
          ownedTempHandles: payload.ownedTempHandles ?? [],
          cleanupFn: activeAdapters.cleanupFn ?? null,
          spanContext,
        });
        return cancelled.ok
          ? { outcome: cancelled.outcome, data: cancelled }
          : { outcome: cancelled.outcome ?? 'blocked', data: cancelled, error: { code: cancelled.code, message: cancelled.code } };
      }

      case 'run.evaluateCompletion': {
        const evaluated = await evaluateRunCompletion({
          sql,
          hookDispatcher: hooks,
          projectId,
          ownerAuthId,
          runId: payload.runId,
          requiredReceipts: payload.requiredReceipts ?? [],
          spanContext,
        });
        return evaluated.ok
          ? { outcome: 'applied', data: evaluated }
          : {
              outcome: 'blocked',
              data: evaluated,
              error: { code: evaluated.code ?? 'run_incomplete', message: `Run status is ${evaluated.status}` },
            };
      }

      case 'hooks.list':
        return { outcome: 'applied', data: { hooks: hooks.listDefinitions() } };

      case 'hooks.readReceipt': {
        const receipt = await hooks.readReceipt({
          projectId,
          ownerAuthId,
          receiptId: payload.receiptId,
        });
        return receipt
          ? { outcome: 'applied', data: receipt }
          : { outcome: 'blocked', data: null, error: { code: 'hook_receipt_not_found', message: 'Receipt not found' } };
      }

      case 'diagnostics.explain':
        return {
          outcome: 'applied',
          data: {
            projectId,
            traceId: spanContext.traceId,
            spanId: spanContext.spanId,
            detail: sanitizeTelemetryPayload(payload),
          },
        };

      default: {
        const handler = domainHandlers[operation];
        if (typeof handler === 'function') {
          const domainOut = await handler(command, authContext, { spanContext, hookDispatcher: hooks });
          return {
            outcome: domainOut?.outcome ?? 'applied',
            data: domainOut?.data ?? domainOut,
            error: domainOut?.error ?? null,
            revision: domainOut?.revision ?? 0,
          };
        }

        const activePorts = { ...v2Ports, ...(authContext.v2Ports ?? {}) };
        const state = activeProjectStore.getProject(projectId);

        switch (operation) {
          case 'concierge.guidedQueue': {
            const mergedState = {
              ...state,
              ...(payload.projectState && typeof payload.projectState === 'object' ? payload.projectState : {}),
              projectId,
            };
            return { outcome: 'applied', data: buildGuidedHarnessQueue(mergedState) };
          }

          case 'concierge.harnessSubmit': {
            const evalRes = evaluateHarnessSubmission(state, payload);
            if (!evalRes.ok) {
              if (evalRes.status === 'pending') {
                const next = {
                  ...state,
                  pendingSubmissions: [...(state.pendingSubmissions ?? []), evalRes],
                };
                activeProjectStore.saveProject(projectId, next);
                return { outcome: 'applied', data: evalRes };
              }
              return {
                outcome: 'blocked',
                data: evalRes,
                error: { code: evalRes.code ?? 'harness_submission_refused', message: evalRes.message ?? 'Harness submission refused' },
              };
            }
            return { outcome: 'applied', data: evalRes };
          }

          case 'concierge.synthesizeCards': {
            const synthesized = typeof activePorts.story?.synthesizeCards === 'function'
              ? await activePorts.story.synthesizeCards({ projectId, state, payload })
              : synthesizeEngineMadeCards({ ...state, ...(payload.medium ? { medium: payload.medium } : {}) });
            activeProjectStore.saveProject(projectId, {
              ...state,
              medium: payload.medium ?? state.medium,
              cards: synthesized.cards,
              inverse_links: synthesized.inverse_links,
            });
            return { outcome: 'applied', data: synthesized };
          }

          case 'concierge.intakeScript': {
            const extracted = await extractIntakeScript({
              ...payload,
              docxExtractor: activePorts.docxExtractor ?? activeAdapters.docxExtractor ?? null,
              pdfExtractor: activePorts.pdfExtractor ?? activeAdapters.pdfExtractor ?? null,
            });
            let portResult = null;
            if (typeof activePorts.story?.onIntake === 'function') {
              portResult = await activePorts.story.onIntake({ projectId, extracted, payload, state });
            }
            const nextSources = [...(state.sources ?? []), {
              sourceId: `src_${extracted.sha256.slice(0, 12)}`,
              fileName: extracted.fileName,
              format: extracted.format,
              sha256: extracted.sha256,
              wordCount: extracted.wordCount,
              estimatedTimePoints: extracted.estimatedTimePoints,
              text: extracted.text,
              ingestedAt: new Date().toISOString(),
            }];
            activeProjectStore.saveProject(projectId, {
              ...state,
              ...(portResult && typeof portResult === 'object' ? portResult : {}),
              sources: nextSources,
            });
            return { outcome: 'applied', data: { ...extracted, sourceCount: nextSources.length, ...(portResult ? { portResult } : {}) } };
          }

          case 'story.comprehend':
          case 'story.prepareLexicon':
          case 'story.resumeTimeGraph':
          case 'story.readComprehension':
          case 'story.adoptComprehension':
          case 'story.patchTimePoint':
          case 'story.inspect':
          case 'story.patchCard': {
            const method = {
              'story.comprehend': 'comprehend',
              'story.prepareLexicon': 'prepareLexicon',
              'story.resumeTimeGraph': 'resumeTimeGraph',
              'story.readComprehension': 'readComprehension',
              'story.adoptComprehension': 'adoptComprehension',
              'story.patchTimePoint': 'patchTimePoint',
              'story.inspect': 'inspect',
              'story.patchCard': 'patchCard',
            }[operation];
            const storyOperation = activePorts.story?.[method];
            if (typeof storyOperation !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'story_port_not_configured', message: 'The Story Atom operation is unavailable.' },
              };
            }
            const result = await storyOperation({ projectId, payload, ownerAuthId, principalId, requestId, command });
            return {
              outcome: result?.outcome ?? 'applied',
              data: result?.data ?? result,
              error: result?.error ?? null,
              revision: result?.revision ?? 0,
            };
          }

          case 'spatial.buildPrevis':
          case 'spatial.patchScene':
          case 'spatial.checkScene':
          case 'spatial.renderCapture': {
            const methodMap = {
              'spatial.buildPrevis': 'buildPrevis',
              'spatial.patchScene': 'patchScene',
              'spatial.checkScene': 'checkScene',
              'spatial.renderCapture': 'renderCapture',
            };
            const fn = activePorts.spatial?.[methodMap[operation]];
            if (typeof fn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'spatial_port_not_configured', message: `SpatialLang adapter port (${methodMap[operation]}) is not configured` },
              };
            }
            const out = await fn({ projectId, payload, state, requestId, command, context: { ownerAuthId, principalId, projectId } });
            const nextSpatial = {
              ...(state.spatial ?? {}),
              ...(out?.worldBundle ? { worldBundle: out.worldBundle } : {}),
              ...(out?.checkReport ? { checkReport: out.checkReport } : {}),
              ...(out?.locationGrid ? { locationGrid: out.locationGrid } : {}),
              ...(out?.blockingStills ? { blockingStills: out.blockingStills } : {}),
              ...(out?.previsMp4s ? { previsMp4s: out.previsMp4s } : {}),
              ...(out?.mediaAssets ? { mediaAssets: { ...(state.spatial?.mediaAssets ?? {}), ...out.mediaAssets } } : {}),
            };
            activeProjectStore.saveProject(projectId, { ...state, spatial: nextSpatial });
            return { outcome: 'applied', data: out };
          }

          case 'references.prepare':
          case 'references.restamp':
          case 'references.validateOrthogonality':
          case 'references.applyPatch': {
            if (operation === 'references.prepare' && typeof activePorts.media?.prepareReferences === 'function') {
              const out = await activePorts.media.prepareReferences({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                styleSheet: out?.styleSheet ?? state.styleSheet,
                references: out?.references ?? state.references,
              });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.restamp' && typeof activePorts.media?.restampReference === 'function') {
              const out = await activePorts.media.restampReference({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.validateOrthogonality' && typeof activePorts.skills?.validateOrthogonality === 'function') {
              const out = await activePorts.skills.validateOrthogonality({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                conflictAlerts: out?.alerts ?? state.conflictAlerts,
              });
              return { outcome: 'applied', data: out };
            }
            if (operation === 'references.applyPatch' && typeof (activePorts.skills?.applyPatch ?? activePorts.story?.applyPatch) === 'function') {
              const fn = activePorts.skills?.applyPatch ?? activePorts.story?.applyPatch;
              const out = await fn({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'domain_port_not_configured', message: `Domain port for "${operation}" is not configured` },
            };
          }

          case 'concierge.videoQualityEstimate': {
            const shotDurations = Array.isArray(payload.shotDurations)
              ? payload.shotDurations
              : (state.timePoints ?? []).map((t) => Number(t.duration_seconds || 4));
            const table = estimateVideoQualityTable({
              projectId,
              durationSeconds: payload.durationSeconds ?? null,
              shotDurations,
              modelId: payload.modelId ?? 'seedance_2_5',
              usdPerCredit: payload.usdPerCredit ?? 0.05,
            });
            return { outcome: 'applied', data: table };
          }

          case 'concierge.videoQualityApprove': {
            const shotDurations = (state.timePoints ?? []).map((t) => Number(t.duration_seconds || 4));
            const summed = shotDurations.reduce((a, b) => a + b, 0);
            const durationSeconds = Number(payload.durationSeconds ?? (summed > 0 ? summed : 8));
            const approval = issueVideoQualityApproval({
              projectId,
              resolution: payload.resolution,
              durationSeconds,
              ownerAuthId,
              usdPerCredit: payload.usdPerCredit ?? 0.05,
            });
            activeProjectStore.saveProject(projectId, { ...state, videoQualityGate: approval });
            return { outcome: 'applied', data: approval };
          }

          case 'concierge.spendStatus':
          case 'concierge.spendRecord':
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'byo_provider_billing', message: 'Usage and billing are managed by the connected provider.' },
            };

          case 'media.compileShot': {
            const kind = String(payload.kind ?? payload.medium ?? state.medium ?? 'film_cut');
            if (!activePorts.media?.enforcesPreparedMedia && kind !== 'comic_book') {
              const gate3d = checkSpatialPrevisGrounding(state);
              if (!gate3d.ok) {
                return {
                  outcome: 'blocked',
                  data: gate3d,
                  error: { code: gate3d.code, message: gate3d.message },
                };
              }
            }
            const compileFn = activePorts.media?.compileShot;
            if (typeof compileFn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'media_compile_port_not_configured', message: 'Media/skills compileShot port is not configured' },
              };
            }
            const compiled = await compileFn({ projectId, payload, state, ownerAuthId, principalId, requestId, command });
            activeProjectStore.saveProject(projectId, {
              ...state,
              production: {
                ...(state.production ?? {}),
                compiledShots: [...(state.production?.compiledShots ?? []), compiled],
              },
            });
            return { outcome: 'applied', data: compiled };
          }

          case 'media.submitPrepared':
          case 'media.prepareShot': {
            const kind = String(payload.kind ?? payload.medium ?? state.medium ?? 'film_cut');
            const isVideo = kind === 'clip' || kind === 'film_cut' || kind === 'trailer' || kind === 'music_video' || payload.mediaKind === 'video';
            const isStoryboard = kind === 'storyboard' || payload.mediaKind === 'storyboard';
            if (!activePorts.media?.enforcesPreparedMedia && (isVideo || isStoryboard)) {
              const gate3d = checkSpatialPrevisGrounding(state);
              if (!gate3d.ok) {
                return {
                  outcome: 'blocked',
                  data: gate3d,
                  error: { code: gate3d.code, message: gate3d.message },
                };
              }
            }
            if (!activePorts.media?.enforcesPreparedMedia && isVideo) {
              const gateCheck = verifyVideoQualityGate({
                projectId,
                resolution: payload.resolution ?? state.videoQualityGate?.resolution,
                durationSeconds: payload.durationSeconds ?? payload.duration_seconds,
                approvalToken: payload.approvalToken ?? payload.approval_token ?? state.videoQualityGate?.approval_token,
                storedApproval: state.videoQualityGate,
              });
              if (!gateCheck.ok) {
                return {
                  outcome: 'blocked',
                  data: gateCheck,
                  error: { code: gateCheck.code, message: gateCheck.message },
                };
              }
            }
            const dispatchFn = activePorts.media?.dispatchGeneration ?? activePorts.media?.prepareShot;
            if (typeof dispatchFn !== 'function') {
              return {
                outcome: 'blocked',
                data: null,
                error: { code: 'media_dispatch_port_not_configured', message: 'Media dispatch port is not configured' },
              };
            }
            const dispatched = await dispatchFn({ projectId, payload, state, ownerAuthId, principalId, requestId, command });
            return { outcome: 'applied', data: dispatched };
          }

          case 'media.generateAudioFirst':
          case 'media.attachSuppliedAudio': {
            const fn=operation==='media.generateAudioFirst'?activePorts.media?.generateAudioFirst:activePorts.media?.attachSuppliedAudio;
            if(typeof fn!=='function')return {outcome:'blocked',data:null,error:{code:'media_audio_owner_unavailable',message:'The owned Media audio operation is unavailable'}};
            return {outcome:'applied',data:await fn({projectId,payload,state,ownerAuthId,principalId,requestId,command})};
          }

          case 'media.readJob':
          case 'media.reconcileJob': {
            const fn = operation === 'media.readJob' ? activePorts.media?.readJob : activePorts.media?.reconcileJob;
            if (typeof fn !== 'function') return { outcome: 'blocked', data: null,
              error: { code: 'media_execution_owner_unavailable', message: 'Media-owned read/reconciliation port is unavailable' } };
            const receipt = await fn({ projectId, payload, state, ownerAuthId, principalId, requestId, command });
            return { outcome: 'applied', data: receipt };
          }

          case 'media.comicBalloonPatch': {
            if (typeof activePorts.media?.applyComicBalloonPatch === 'function') {
              const out = await activePorts.media.applyComicBalloonPatch({ projectId, payload, state });
              return { outcome: 'applied', data: out };
            }
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'media_comic_port_not_configured', message: 'The Media comic correction operation is unavailable.' },
            };
          }

          case 'media.comicFlipbook': {
            if (typeof activePorts.media?.buildFlipbook === 'function') {
              const out = await activePorts.media.buildFlipbook({ projectId, payload, state });
              activeProjectStore.saveProject(projectId, {
                ...state,
                production: { ...(state.production ?? {}), flipbook: out?.flipbook ?? out },
              });
              return { outcome: 'applied', data: out };
            }
            return {
              outcome: 'blocked',
              data: null,
              error: { code: 'media_flipbook_port_not_configured', message: 'Media flipbook port is not configured' },
            };
          }

          case 'delivery.scorecard': {
            if (typeof activePorts.media?.getDeliveryScorecard === 'function') {
              const out = await activePorts.media.getDeliveryScorecard({
                projectId,
                state,
              });
              return { outcome: 'applied', data: out };
            }
            const scorecard = buildDeliveryScorecard(state);
            return { outcome: 'applied', data: scorecard };
          }

          default:
            return {
              outcome: 'blocked',
              data: null,
              error: {
                code: 'domain_handler_not_configured',
                message: `No domain handler configured for "${operation}"`,
              },
            };
        }
      }
    }
  }

  async function dispatch(rawCommand, authContext = {}) {
    const spanContext = authContext.spanContext ?? createSpanContext();
    const requestId = rawCommand?.requestId ?? `req_${crypto.randomUUID()}`;

    const cmdCheck = validateContract('runtime.command/1', rawCommand);
    if (!cmdCheck.valid) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: 'invalid_command_contract',
          jsonPath: cmdCheck.errors[0]?.jsonPath ?? '$',
          message: cmdCheck.errors[0]?.message ?? 'Command does not satisfy runtime.command/1',
        },
      });
    }

    const operationSpec = OPERATION_BY_NAME[rawCommand.operation] ?? null;

    // 1. work.admission (<250ms pure guard)
    const admission = await hooks.dispatchBoundary({
      boundary: 'work.admission',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: { command: rawCommand, authContext, operationSpec },
      spanContext,
    });
    if (!admission.ok) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: admission.denialCode ?? 'work_admission_denied',
          message: admission.blockDetail?.detail?.reason ?? 'Work admission guard rejected command',
        },
      });
    }

    // 2. agent.tool.requested (<250ms D12 jobScopedTools & project scope guard)
    const toolGuard = await hooks.dispatchBoundary({
      boundary: 'agent.tool.requested',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: { command: rawCommand, authContext },
      spanContext,
    });
    if (!toolGuard.ok) {
      return makeResult({
        requestId,
        outcome: 'blocked',
        error: {
          code: toolGuard.denialCode ?? 'tool_request_denied',
          message: toolGuard.blockDetail?.detail?.reason ?? 'Tool request guard rejected command',
        },
      });
    }

    const requestDigestSha256 = computeRequestDigest(rawCommand);

    try{
      const committed=await lookupCommitted({operationSpec,authContext,command:rawCommand,requestDigestSha256});
      if(committed)return finishCommitted(rawCommand,authContext,requestDigestSha256,committed);
    }catch(error){return makeResult({requestId,requestDigestSha256,outcome:'failed',error:{code:error.code??'command_receipt_lookup_failed',message:error.message}});}

    // 3. command.precommit (<250ms pure revision/generation guard)
    const precommit = await hooks.dispatchBoundary({
      boundary: 'command.precommit',
      projectId: rawCommand.projectId,
      ownerAuthId: authContext.ownerAuthId,
      runId: rawCommand.payload?.runId ?? 'run_none',
      input: {
        command: rawCommand,
        currentRevisions: authContext.currentRevisions ?? rawCommand.payload?.currentRevisions ?? null,
        expectedGeneration: rawCommand.payload?.expectedGeneration,
        actualGeneration: authContext.actualGeneration,
        currentAggregateRevision: authContext.currentAggregateRevision,
      },
      spanContext,
    });
    if (!precommit.ok) {
      return makeResult({
        requestId,
        requestDigestSha256,
        outcome: precommit.denialCode?.includes('conflict') || precommit.denialCode?.includes('stale')
          ? 'conflict'
          : 'blocked',
        error: {
          code: precommit.denialCode ?? 'precommit_guard_failed',
          message: precommit.blockDetail?.detail?.reason ?? 'Precommit guard rejected command',
        },
      });
    }

    // 4. effect.prestart for external_effect operations
    if (operationSpec.effectClass === 'external_effect') {
      const effectGuard = await hooks.dispatchBoundary({
        boundary: 'effect.prestart',
        projectId: rawCommand.projectId,
        ownerAuthId: authContext.ownerAuthId,
        runId: rawCommand.payload?.runId ?? 'run_none',
        input: {
          pinnedSnapshot: authContext.pinnedSnapshot ?? rawCommand.payload?.pinnedSnapshot ?? null,
          liveSnapshot: authContext.liveSnapshot ?? rawCommand.payload?.liveSnapshot ?? null,
          policyContext: authContext.policyContext ?? rawCommand.payload?.policyContext ?? null,
          effectKind: 'providerCall',
        },
        spanContext,
      });
      if (!effectGuard.ok) {
        return makeResult({
          requestId,
          requestDigestSha256,
          outcome: 'blocked',
          error: {
            code: effectGuard.denialCode ?? 'effect_policy_denied',
            message: effectGuard.blockDetail?.detail?.reason ?? 'Policy denied external effect',
          },
        });
      }
    }

    // 5. Execute with transactional idempotency
    try {
      const idem = await checkOrRecordIdempotency({
        operationSpec,
        authContext,
        command: rawCommand,
        requestDigestSha256,
        executeFn: () => executeOperation(rawCommand, authContext, spanContext),
      });

      return finishCommitted(rawCommand,authContext,requestDigestSha256,idem);
    } catch (err) {
      return makeResult({
        requestId,
        requestDigestSha256,
        outcome: 'failed',
        error: {
          code: err?.code ?? 'command_execution_failed',
          message: err?.message ?? 'Unhandled runtime command error',
          retryable: false,
        },
      });
    }
  }

  return {
    dispatch,
    hooks,
    registry: hookRegistry,
    lifecycleDiagnostics,
    deliverPendingLifecycle:options=>safeDeliverPendingOutbox({sql,hookDispatcher:hooks,onTelemetryEvent,...options}),
    v2Context: {
      projectStore: activeProjectStore,
      v2Ports,
    },
  };
}
