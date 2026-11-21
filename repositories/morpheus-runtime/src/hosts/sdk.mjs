import crypto from 'node:crypto';
import { injectTraceHeaders } from '../observability/trace-and-report.mjs';

/**
 * Creates a typed `@morpheus/runtime` SDK client over either an in-process `dispatcher`
 * or an HTTP `baseUrl`. Never performs hidden retries on timeout; returns `uncertain`
 * with the stable `requestId` so the caller can inspect/reconcile safely.
 */
export function createRuntimeClient({
  dispatcher = null,
  baseUrl = null,
  authContext = {},
  defaultProjectId = null,
  fetchImpl = globalThis.fetch,
} = {}) {
  if (!dispatcher && !baseUrl) {
    throw new Error('createRuntimeClient requires either dispatcher (in-process) or baseUrl (HTTP)');
  }

  async function dispatch(operation, payload = {}, options = {}) {
    const projectId = options.projectId ?? defaultProjectId ?? authContext.projectId ?? 'proj_default';
    const requestId = options.requestId ?? `req_sdk_${crypto.randomUUID()}`;
    const command = {
      contract: 'runtime.command/1',
      projectId,
      requestId,
      operation,
      contractVersion: options.contractVersion ?? '1.0.0',
      ...(options.expectedRevision !== undefined ? { expectedRevision: options.expectedRevision } : {}),
      ...(options.readSet ? { readSet: options.readSet } : {}),
      ...(options.limits ? { limits: options.limits } : {}),
      payload,
    };

    if (dispatcher) {
      return dispatcher.dispatch(command, {
        ...authContext,
        ...(options.authContext ?? {}),
      });
    }

    const headers = {
      'content-type': 'application/json',
      ...(authContext.bearerToken ? {authorization:'Bearer '+authContext.bearerToken} : {}),
      ...(authContext.ownerAuthId ? {'x-morpheus-owner-auth-id':authContext.ownerAuthId} : {}),
      ...(authContext.projectId ? { 'x-morpheus-project-id': authContext.projectId } : {}),
      ...(authContext.spanContext ? injectTraceHeaders(authContext.spanContext) : {}),
    };

    try {
      const response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/v1/projects/${encodeURIComponent(projectId)}/commands`, {
        method: 'POST',
        headers,
        body: JSON.stringify(command),
        signal: options.signal,
        redirect: 'error',
      });
      const result=await response.json();
      if (result?.contract==='runtime.result/1') return result;
      if (response.ok) throw new Error('Runtime response missing its result contract');
      return {contract:'runtime.result/1',requestId,outcome:[401,403].includes(response.status)?'blocked':'failed',data:null,
        error:{code:result?.error?.code ?? 'runtime_http_'+response.status,message:'Runtime returned HTTP '+response.status,retryable:false}};

    } catch (err) {
      return {
        contract: 'runtime.result/1',
        requestId,
        outcome: 'uncertain',
        data: null,
        error: {
          code: err?.name === 'AbortError' ? 'sdk_request_timeout_uncertain' : 'sdk_transport_uncertain',
          jsonPath: '$',
          message: err?.message ?? 'Transport interrupted; reconcile using requestId before retrying',
          retryable: false,
        },
      };
    }
  }

  return {
    dispatch,
    capabilities: (options) => dispatch('runtime.capabilities', {}, options),
    listCatalog: (kind, options) => dispatch('catalog.list', { kind }, options),
    story: {
      inspect:(payload={},options)=>dispatch('story.inspect',payload,options),
      prepareLexicon:(payload,options)=>dispatch('story.prepareLexicon',payload,options),
      resumeTimeGraph:(payload,options)=>dispatch('story.resumeTimeGraph',payload,options),
      comprehend:(payload,options)=>dispatch('story.comprehend',payload,options),
      readComprehension:(input,options)=>dispatch('story.readComprehension',typeof input==='string'?{proposalId:input}:input,options),
      adoptComprehension:(input,options)=>dispatch('story.adoptComprehension',typeof input==='string'?{proposalId:input}:input,options),
      patchTimePoint:(payload,options)=>dispatch('story.patchTimePoint',payload,options),
      patchCard:(payload,options)=>dispatch('story.patchCard',payload,options),
    },
    skills: {
      discover: (payload = {}, options) => dispatch('skills.discover', payload, options),
      read: (payload, options) => dispatch('skills.read', payload, options),
    },
    connections: {
      set: (payload, options) => dispatch('connections.set', payload, options),
      list: (options) => dispatch('connections.list', {}, options),
      verify: (provider, options) => dispatch('connections.verify', { provider, ...(options?.verifyPayload ?? {}) }, options),
      remove: (provider, options) => dispatch('connections.remove', { provider }, options),
    },
    context: {
      select: (payload, options) => dispatch('context.select', payload, options),
      assemble: (payload, options) => dispatch('context.assemble', payload, options),
    },
    runs: {
      start: (payload, options) => dispatch('run.start', payload, options),
      read: (runId, options) => dispatch('run.read', { runId }, options),
      readEvents: (payload, options) => dispatch('run.readEvents', payload, options),
      resume: (payload, options) => dispatch('run.resume', payload, options),
      requestCancel: (payload, options) => dispatch('run.requestCancel', payload, options),
      evaluateCompletion: (payload, options) => dispatch('run.evaluateCompletion', payload, options),
    },
    agents: {
      describeHost: (payload, options) => dispatch('agent.describeHost', payload, options),
      attachSession: (payload, options) => dispatch('agent.attachSession', payload, options),
      readSession: (sessionId, options) => dispatch('agent.readSession', { sessionId }, options),
      prepareTurn: (payload, options) => dispatch('agent.prepareTurn', payload, options),
      reportEvent: (payload, options) => dispatch('agent.reportEvent', payload, options),
      checkpoint: (payload, options) => dispatch('agent.checkpoint', payload, options),
      handoff: (payload, options) => dispatch('agent.handoff', payload, options),
      detachSession: (payload, options) => dispatch('agent.detachSession', payload, options),
    },
    media: {
      compileShot: (payload, options) => dispatch('media.compileShot', payload, options),
      submitPrepared: (payload, options) => dispatch('media.submitPrepared', payload, options),
      /** @deprecated Legacy alias. Prefer submitPrepared; identical owner and permit. */
      prepareShot: (payload, options) => dispatch('media.prepareShot', payload, options),
      generateAudioFirst:(payload,options)=>dispatch('media.generateAudioFirst',payload,options),
      attachSuppliedAudio:(payload,options)=>dispatch('media.attachSuppliedAudio',payload,options),
      readJob: (query, options) => dispatch('media.readJob', query, options),
      reconcileJob: (query, options) => dispatch('media.reconcileJob', query, options),
    },
    hooks: {
      list: (options) => dispatch('hooks.list', {}, options),
      readReceipt: (receiptId, options) => dispatch('hooks.readReceipt', { receiptId }, options),
    },
  };
}
