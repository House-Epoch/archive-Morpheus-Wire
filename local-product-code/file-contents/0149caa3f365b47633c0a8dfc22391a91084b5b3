import crypto from 'node:crypto';
import http from 'node:http';
import {
  createChildSpanContext,
  createSpanContext,
  extractTraceContext,
  injectTraceHeaders,
  sanitizeTelemetryPayload,
} from '../observability/trace-and-report.mjs';
import { handleV2HttpRoute } from './v2-routes.mjs';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function outcomeToHttpStatus(outcome, errorCode = null) {
  if (outcome === 'applied' || outcome === 'prepared' || outcome === 'unchanged') return 200;
  if (outcome === 'uncertain') return 202;
  if (outcome === 'conflict') return 409;
  if (outcome === 'blocked') {
    if (errorCode === 'unauthenticated_caller') return 401;
    if (errorCode === 'budget_cap_exceeded') return 402;
    if (errorCode?.includes('cross_project') || errorCode?.includes('denied')) return 403;
    if (errorCode?.includes('not_found')) return 404;
    if (errorCode === 'video_quality_gate_required' || errorCode === 'missing_spatial_previs_grounding') return 412;
    return 422;
  }
  return 500;
}

async function readJsonBody(req) {
  const chunks = [];
  for await (const chunk of req) {
    chunks.push(chunk);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  if (!raw) return {};
  return JSON.parse(raw);
}

function sendJson(res, statusCode, body, spanContext = null) {
  const headers = {
    'content-type': 'application/json; charset=utf-8',
    ...(spanContext ? injectTraceHeaders(spanContext) : {}),
  };
  res.writeHead(statusCode, headers);
  res.end(JSON.stringify(sanitizeTelemetryPayload(body)));
}

function defaultAuthenticateRequest(req) {
  const ownerAuthId = req.headers['x-morpheus-owner-auth-id'];
  if (typeof ownerAuthId !== 'string' || !UUID_RE.test(ownerAuthId.trim())) {
    return null;
  }
  const projectHeader = typeof req.headers['x-morpheus-project-id'] === 'string'
    ? req.headers['x-morpheus-project-id'].trim()
    : null;
  const principalId = typeof req.headers['x-morpheus-principal-id'] === 'string'
    ? req.headers['x-morpheus-principal-id'].trim()
    : ownerAuthId.trim();

  return {
    ownerAuthId: ownerAuthId.trim(),
    principalId,
    ...(projectHeader ? { projectId: projectHeader } : {}),
  };
}

async function runCustomRoutes(customRoutes, ctx) {
  if (!customRoutes) return false;
  if (typeof customRoutes === 'function') {
    return Boolean(await customRoutes(ctx));
  }
  if (Array.isArray(customRoutes)) {
    for (const route of customRoutes) {
      if (!route || typeof route.handler !== 'function') continue;
      if (route.method && route.method.toUpperCase() !== ctx.method) continue;
      if (typeof route.pattern === 'string' && route.pattern === ctx.pathname) {
        await route.handler({ ...ctx, match: null });
        return true;
      }
      if (route.pattern instanceof RegExp) {
        const match = route.pattern.exec(ctx.pathname);
        if (match) {
          await route.handler({ ...ctx, match });
          return true;
        }
      }
    }
  }
  return false;
}

/**
 * Creates a Node HTTP request handler implementing all `/v1/*` and `/v2/*` Morpheus Runtime routes
 * backed by the single command dispatcher.
 */
export function createHttpHandler({
  dispatcher,
  authenticateRequest = defaultAuthenticateRequest,
  assetPort = null,
  v2Ports = {},
  customRoutes = null,
} = {}) {
  return async function handleHttpRequest(req, res) {
    const incomingTrace = extractTraceContext(req.headers ?? {});
    const spanContext = incomingTrace
      ? createChildSpanContext(incomingTrace.traceparent)
      : createSpanContext();

    try {
      const url = new URL(req.url ?? '/', 'http://127.0.0.1');
      const rawPathname = url.pathname;
      const pathname = rawPathname.startsWith('/studio-api/')
        ? rawPathname.slice('/studio-api'.length)
        : rawPathname;
      const method = (req.method ?? 'GET').toUpperCase();

      const authBase = await authenticateRequest(req);
      if (!authBase || !authBase.ownerAuthId) {
        sendJson(res, 401, { error: { code: 'unauthenticated', message: 'Valid caller identity is required' } }, spanContext);
        return;
      }

      const authContext = { ...authBase, spanContext };

      if (
        await runCustomRoutes(customRoutes, {
          req,
          res,
          method,
          pathname,
          url,
          authContext,
          dispatcher,
          readJsonBody,
          sendJson,
          replyJson: (statusCode, body) => sendJson(res, statusCode, body, spanContext),
          spanContext,
        })
      ) {
        return;
      }

      if (
        await handleV2HttpRoute({
          req,
          res,
          method,
          pathname,
          url,
          authContext,
          dispatcher,
          v2Ports,
          readJsonBody,
          sendJson,
          outcomeToStatus: outcomeToHttpStatus,
          spanContext,
        })
      ) {
        return;
      }

      if (method === 'GET' && pathname === '/v1/capabilities') {
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId: authContext.projectId ?? 'proj_capabilities',
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'runtime.capabilities',
            contractVersion: '1.0.0',
            payload: {},
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const catalogMatch = /^\/v1\/catalog\/(tools|contracts|skills|workflows|hooks)$/.exec(pathname);
      if (method === 'GET' && catalogMatch) {
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId: authContext.projectId ?? 'proj_catalog',
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'catalog.list',
            contractVersion: '1.0.0',
            payload: { kind: catalogMatch[1] },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const projMatch = /^\/v1\/projects\/([^/]+)\/(.+)$/.exec(pathname);
      if (!projMatch) {
        sendJson(res, 404, { error: { code: 'not_found', message: `Unknown route ${method} ${pathname}` } }, spanContext);
        return;
      }

      const projectId = decodeURIComponent(projMatch[1]);
      const subPath = projMatch[2];

      if (authContext.projectId && authContext.projectId !== projectId) {
        sendJson(res, 403, { error: { code: 'cross_project_denied', message: 'Token project scope mismatch' } }, spanContext);
        return;
      }

      if (method === 'POST' && subPath === 'commands') {
        const body = await readJsonBody(req);
        const cmd = {
          contract: 'runtime.command/1',
          contractVersion: '1.0.0',
          requestId: `req_http_${crypto.randomUUID()}`,
          ...body,
          projectId: body.projectId ?? projectId,
        };
        if (cmd.projectId !== projectId) {
          sendJson(res, 403, { error: { code: 'cross_project_denied', message: 'Body projectId mismatches URL projectId' } }, spanContext);
          return;
        }
        const result = await dispatcher.dispatch(cmd, authContext);
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const runMatch = /^runs\/([^/]+)$/.exec(subPath);
      if (method === 'GET' && runMatch) {
        const runId = decodeURIComponent(runMatch[1]);
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'run.read',
            contractVersion: '1.0.0',
            payload: { runId },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      if (method === 'GET' && subPath === 'events') {
        const after = Number(url.searchParams.get('after') ?? 0);
        const limit = Number(url.searchParams.get('limit') ?? 50);
        const runId = url.searchParams.get('runId') ?? null;
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'run.readEvents',
            contractVersion: '1.0.0',
            payload: { runId, after, limit },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      if (method === 'GET' && subPath === 'context') {
        const handle = url.searchParams.get('handle') ?? null;
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'context.select',
            contractVersion: '1.0.0',
            payload: { handle, items: [] },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      if (subPath === 'connections' && method === 'GET') {
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'connections.list',
            contractVersion: '1.0.0',
            payload: {},
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      if (subPath === 'connections' && method === 'POST') {
        const body = await readJsonBody(req);
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: body.requestId ?? `req_http_${crypto.randomUUID()}`,
            operation: 'connections.set',
            contractVersion: '1.0.0',
            payload: body,
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const verifyConnMatch = /^connections\/([^/]+)\/verify$/.exec(subPath);
      if (verifyConnMatch && method === 'POST') {
        const provider = decodeURIComponent(verifyConnMatch[1]);
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'connections.verify',
            contractVersion: '1.0.0',
            payload: { provider },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const delConnMatch = /^connections\/([^/]+)$/.exec(subPath);
      if (delConnMatch && method === 'DELETE') {
        const provider = decodeURIComponent(delConnMatch[1]);
        const result = await dispatcher.dispatch(
          {
            contract: 'runtime.command/1',
            projectId,
            requestId: `req_http_${crypto.randomUUID()}`,
            operation: 'connections.remove',
            contractVersion: '1.0.0',
            payload: { provider },
          },
          authContext,
        );
        sendJson(res, outcomeToHttpStatus(result.outcome, result.error?.code), result, spanContext);
        return;
      }

      const assetMatch = /^assets\/([^/]+)\/(metadata|content)$/.exec(subPath);
      if (method === 'GET' && assetMatch) {
        const assetId = decodeURIComponent(assetMatch[1]);
        const mode = assetMatch[2];
        if (!assetPort) {
          sendJson(res, 501, { error: { code: 'asset_port_not_configured', message: 'AssetStorePort is not configured' } }, spanContext);
          return;
        }
        const assetRes = mode === 'metadata'
          ? await assetPort.getMetadata({ projectId, ownerAuthId: authContext.ownerAuthId, assetId })
          : await assetPort.getContent({ projectId, ownerAuthId: authContext.ownerAuthId, assetId });
        sendJson(res, assetRes ? 200 : 404, assetRes ?? { error: { code: 'asset_not_found', message: 'Asset not found' } }, spanContext);
        return;
      }

      sendJson(res, 404, { error: { code: 'not_found', message: `Unknown route ${method} ${pathname}` } }, spanContext);
    } catch (err) {
      sendJson(res, 500, {
        error: {
          code: 'http_handler_error',
          message: err?.message ?? 'Internal server error',
        },
      }, spanContext);
    }
  };
}

/**
 * Starts the HTTP server strictly bound to loopback `127.0.0.1` by default.
 */
export function startHttpServer({
  dispatcher,
  authenticateRequest,
  assetPort = null,
  v2Ports = {},
  customRoutes = null,
  host = '127.0.0.1',
  port = 0,
} = {}) {
  const handler = createHttpHandler({
    dispatcher,
    authenticateRequest,
    assetPort,
    v2Ports,
    customRoutes,
  });
  const server = http.createServer(handler);
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, () => {
      const addr = server.address();
      resolve({
        server,
        host: addr.address,
        port: addr.port,
        baseUrl: `http://${addr.address}:${addr.port}`,
        close: () => new Promise((resClose) => server.close(resClose)),
      });
    });
  });
}
