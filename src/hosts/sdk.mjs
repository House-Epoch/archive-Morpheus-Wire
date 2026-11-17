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
      'x-morpheus-owner-auth-id': authContext.ownerAuthId ?? '',
      ...(authContext.projectId ? { 'x-morpheus-project-id': authContext.projectId } : {}),
      ...(authContext.spanContext ? injectTraceHeaders(authContext.spanContext) : {}),
    };

    try {
      const response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/v1/projects/${encodeURIComponent(projectId)}/commands`, {
        method: 'POST',
        headers,
        body: JSON.stringify(command),
        signal: options.signal,
      });
      return await response.json();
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
    hooks: {
      list: (options) => dispatch('hooks.list', {}, options),
      readReceipt: (receiptId, options) => dispatch('hooks.readReceipt', { receiptId }, options),
    },
  };
}
