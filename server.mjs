import { createServer } from 'node:http';
import { randomBytes, randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { dirname, extname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { performance } from 'node:perf_hooks';
import { loadPrivateEnv } from './src/env.mjs';
import { AGENT_REQUEST_LIMITS, XAI_MODEL } from './src/agent.mjs';
import { AgentValidationError, generateValidatedScene, MAX_GENERATION_ATTEMPTS } from './src/agent-pipeline.mjs';
import { loadRegistry } from './src/registry.mjs';
import { compileSpatialLang, SpatialLangSemanticError } from './src/mtl/compiler.mjs';
import { SpatialLangSyntaxError } from './src/mtl/parser.mjs';
import { buildStoryboard } from './src/render/softpng.mjs';
import { buildPortableBundle } from './src/bundle/writer.mjs';
import { requestOriginAllowed, redactLogFields } from './src/security/policy.mjs';

const ROOT_DIR = dirname(fileURLToPath(import.meta.url));
loadPrivateEnv(ROOT_DIR);

const PORT = Number(process.env.PORT ?? 4173);
const HOST = process.env.HOST ?? '0.0.0.0';
const API_TOKEN = randomBytes(24).toString('base64url');
const registry = await loadRegistry();
const rateBuckets = new Map();

const STATIC_FILES = new Map([
  ['/', resolve(ROOT_DIR, 'public/index.html')],
  ['/index.html', resolve(ROOT_DIR, 'public/index.html')],
  ['/styles.css', resolve(ROOT_DIR, 'public/styles.css')],
  ['/app.js', resolve(ROOT_DIR, 'public/app.js')],
  ['/renderer.js', resolve(ROOT_DIR, 'public/renderer.js')],
  ['/named-cast-skeleton-preset.js', resolve(ROOT_DIR, 'public/named-cast-skeleton-preset.js')],
  ['/cutaway-policy.js', resolve(ROOT_DIR, 'public/cutaway-policy.js')],
  ['/label-policy.js', resolve(ROOT_DIR, 'public/label-policy.js')],
  ['/world-glb-export.js', resolve(ROOT_DIR, 'public/world-glb-export.js')],
  ['/assets/named-cast-mannequin.glb', resolve(ROOT_DIR, 'public/assets/named-cast-mannequin.glb')],
  ['/vendor/three.module.js', resolve(ROOT_DIR, 'node_modules/three/build/three.module.js')],
  ['/vendor/three.core.js', resolve(ROOT_DIR, 'node_modules/three/build/three.core.js')],
  ['/vendor/examples/jsm/loaders/GLTFLoader.js', resolve(ROOT_DIR, 'node_modules/three/examples/jsm/loaders/GLTFLoader.js')],
  ['/vendor/examples/jsm/exporters/GLTFExporter.js', resolve(ROOT_DIR, 'node_modules/three/examples/jsm/exporters/GLTFExporter.js')],
  ['/vendor/examples/jsm/utils/BufferGeometryUtils.js', resolve(ROOT_DIR, 'node_modules/three/examples/jsm/utils/BufferGeometryUtils.js')],
  ['/vendor/examples/jsm/utils/SkeletonUtils.js', resolve(ROOT_DIR, 'node_modules/three/examples/jsm/utils/SkeletonUtils.js')],
]);

const THREE_ADDON_FILES = new Set([
  '/vendor/examples/jsm/loaders/GLTFLoader.js',
  '/vendor/examples/jsm/exporters/GLTFExporter.js',
  '/vendor/examples/jsm/utils/BufferGeometryUtils.js',
  '/vendor/examples/jsm/utils/SkeletonUtils.js',
]);

const CONTENT_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.glb': 'model/gltf-binary',
};

function setSecurityHeaders(response) {
  response.setHeader(
    'Content-Security-Policy',
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; font-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
  );
  response.setHeader('X-Content-Type-Options', 'nosniff');
  response.setHeader('Referrer-Policy', 'no-referrer');
  response.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  response.setHeader('X-Frame-Options', 'DENY');
  response.setHeader(
    'Permissions-Policy',
    'camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), midi=(), xr-spatial-tracking=()',
  );
  response.setHeader('Cache-Control', 'no-store');
}

function sendJson(response, status, body, traceId) {
  const payload = Buffer.from(JSON.stringify(body));
  response.statusCode = status;
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.setHeader('Content-Length', payload.length);
  response.setHeader('X-Trace-Id', traceId);
  response.end(payload);
}

const REQUESTS_PER_MINUTE = Number(process.env.REQUESTS_PER_MINUTE ?? 30);

function consumeRateLimit(request) {
  const address = request.socket.remoteAddress ?? 'unknown';
  const now = Date.now();
  const prior = rateBuckets.get(address) ?? [];
  const recent = prior.filter((timestamp) => now - timestamp < 60000);
  if (recent.length >= REQUESTS_PER_MINUTE) return false;
  recent.push(now);
  rateBuckets.set(address, recent);
  return true;
}

async function readJson(request, maxBytes) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > maxBytes) {
      const error = new Error('Request body exceeds limit');
      error.code = 'BODY_TOO_LARGE';
      throw error;
    }
    chunks.push(chunk);
  }
  if (size === 0) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    const error = new Error('Request body must be valid JSON');
    error.code = 'INVALID_JSON';
    throw error;
  }
}

async function serveStatic(pathname, response, traceId) {
  const filePath = STATIC_FILES.get(pathname);
  if (!filePath) return false;
  try {
    let content = await readFile(filePath);
    // Three's example modules use the package-only bare specifier `three`.
    // The browser build has no import map, so rewrite that one dependency to
    // the already-published, same-origin core module as the addon is served.
    if (THREE_ADDON_FILES.has(pathname)) {
      content = Buffer.from(
        content.toString('utf8').replace("from 'three';", "from '/vendor/three.module.js';"),
        'utf8',
      );
    }
    response.statusCode = 200;
    response.setHeader('Content-Type', CONTENT_TYPES[extname(filePath)] ?? 'application/octet-stream');
    response.setHeader('Content-Length', content.length);
    response.setHeader('X-Trace-Id', traceId);
    if (pathname.startsWith('/vendor/')) response.setHeader('Cache-Control', 'public, max-age=31536000, immutable');
    response.end(content);
  } catch {
    sendJson(response, 404, { error: { code: 'NOT_FOUND', message: 'Asset not found' } }, traceId);
  }
  return true;
}

function safeLog(fields) {
  process.stdout.write(
    JSON.stringify({ timestamp: new Date().toISOString(), ...redactLogFields(fields) }) + '\n',
  );
}

const server = createServer(async (request, response) => {
  const started = performance.now();
  const traceId = String(request.headers['x-trace-id'] ?? randomUUID()).slice(0, 128);
  setSecurityHeaders(response);
  let status = 500;
  try {
    const url = new URL(request.url ?? '/', 'http://localhost');
    const pathname = url.pathname;
    if (request.method === 'GET' && pathname === '/health') {
      status = 200;
      sendJson(
        response,
        status,
        {
          status: 'ok',
          api_version: '1.0.0',
          app: 'spatiallang',
          model: XAI_MODEL,
          agentConfigured: Boolean(process.env.XAI_API_KEY),
        },
        traceId,
      );
      return;
    }
    if (request.method === 'GET' && pathname === '/api/status') {
      status = 200;
      sendJson(
        response,
        status,
        {
          model: XAI_MODEL,
          agentConfigured: Boolean(process.env.XAI_API_KEY),
          registry: registry.id + '@' + registry.version,
          profile: 'spatiallang.web.lowram@3.8.0',
          requestToken: API_TOKEN,
          limits: {
            promptCharacters: 8000,
            expandedEntities: 5000,
            requestsPerMinute: REQUESTS_PER_MINUTE,
          },
        },
        traceId,
      );
      return;
    }
    if (request.method === 'POST' && pathname.startsWith('/api/')) {
      if (!requestOriginAllowed(request)) {
        status = 403;
        sendJson(response, status, { error: { code: 'ORIGIN_DENIED', message: 'Cross-site request denied' } }, traceId);
        return;
      }
      if (request.headers['x-spatiallang-token'] !== API_TOKEN) {
        status = 403;
        sendJson(response, status, { error: { code: 'TOKEN_REQUIRED', message: 'Request token is missing or invalid' } }, traceId);
        return;
      }
      if (!consumeRateLimit(request)) {
        status = 429;
        sendJson(response, status, { error: { code: 'RATE_LIMIT', message: 'Request limit reached; retry in one minute' } }, traceId);
        return;
      }
      if (pathname === '/api/compile') {
        const body = await readJson(request, 300000);
        const source = typeof body.source === 'string' ? body.source : typeof body.mtl === 'string' ? body.mtl : '';
        const presentationMaxShots = Math.min(24, Number(body.maxShots) || 20);
        const compiled = compileSpatialLang(source, registry, {
          presentationTour: true,
          presentationMaxShots,
        });
        const wantStoryboard = body.storyboard !== false && body.includeStoryboard !== false;
        let storyboard = null;
        if (wantStoryboard) {
          storyboard = buildStoryboard(compiled.scene, {
            width: Math.min(640, Number(body.width) || 480),
            height: Math.min(360, Number(body.height) || 270),
            maxShots: presentationMaxShots,
          });
        }
        status = 200;
        sendJson(
          response,
          status,
          {
            scene: compiled.scene,
            diagnostics: compiled.diagnostics,
            validation: compiled.validation,
            canonicalSource: compiled.canonicalSource,
            resolutionManifest: compiled.resolutionManifest,
            resourcePlan: compiled.resourcePlan,
            worldHash: compiled.worldHash,
            storyboard,
          },
          traceId,
        );
        return;
      }
      if (pathname === '/api/storyboard') {
        const body = await readJson(request, 300000);
        const source = typeof body.source === 'string' ? body.source : '';
        const presentationMaxShots = Math.min(24, Number(body.maxShots) || 20);
        const compiled = compileSpatialLang(source, registry, {
          presentationTour: true,
          presentationMaxShots,
        });
        const storyboard = buildStoryboard(compiled.scene, {
          width: Math.min(960, Number(body.width) || 640),
          height: Math.min(540, Number(body.height) || 360),
          maxShots: presentationMaxShots,
        });
        status = 200;
        sendJson(
          response,
          status,
          {
            storyboard,
            validation: compiled.validation,
            canonicalSource: compiled.canonicalSource,
            cameras: compiled.scene.cameras,
            worldHash: compiled.worldHash,
          },
          traceId,
        );
        return;
      }
      if (pathname === '/api/bundle') {
        const body = await readJson(request, 300000);
        const source = typeof body.source === 'string' ? body.source : '';
        const compiled = compileSpatialLang(source, registry);
        const bundle = buildPortableBundle(compiled, {
          includeStoryboard: body.storyboard !== false,
          includePngBase64: body.includePngBase64 !== false,
          storyboardWidth: Math.min(640, Number(body.width) || 320),
          storyboardHeight: Math.min(360, Number(body.height) || 180),
          maxShots: Math.min(12, Number(body.maxShots) || 6),
        });
        status = 200;
        sendJson(
          response,
          status,
          {
            bundle,
            validation: compiled.validation,
            worldHash: compiled.worldHash,
          },
          traceId,
        );
        return;
      }
      if (pathname === '/api/agent/generate') {
        const body = await readJson(request, 20000);
        const prompt = typeof body.prompt === 'string' ? body.prompt : '';
        let generated;
        try {
          generated = await generateValidatedScene({
            apiKey: process.env.XAI_API_KEY,
            prompt,
            registry,
            traceId,
          });
        } catch (error) {
          if (!(error instanceof AgentValidationError)) throw error;
          const agent = error.agent;
          status = 422;
          safeLog({
            traceId,
            method: request.method,
            route: request.url,
            status,
            durationMs: Math.round(performance.now() - started),
            errorCode: error.code,
            rejectedSourceBytes: Buffer.byteLength(agent.source, 'utf8'),
            generationAttempts: agent.generationAttempts,
          });
          sendJson(
            response,
            status,
            {
              error: {
                code: error.code,
                message: error.message,
                repairLine: error.repairLine,
              },
              agent: {
                title: agent.title,
                summary: agent.summary,
                source: agent.source,
                warnings: agent.warnings,
                model: agent.model,
                usage: agent.usage,
                generationAttempts: agent.generationAttempts,
                zeroDataRetention: agent.zeroDataRetention,
              },
            },
            traceId,
          );
          return;
        }
        const { agent, compiled } = generated;
        const presented = compileSpatialLang(compiled.canonicalSource, registry, {
          presentationTour: true,
          presentationMaxShots: 20,
        });
        const storyboard = buildStoryboard(presented.scene, {
          width: 640,
          height: 360,
          maxShots: 20,
        });
        status = 200;
        sendJson(
          response,
          status,
          {
            agent: {
              title: agent.title,
              summary: agent.summary,
              source: agent.source,
              warnings: agent.warnings,
              model: agent.model,
              responseId: agent.responseId,
              usage: agent.usage,
              generationAttempts: agent.generationAttempts,
              zeroDataRetention: agent.zeroDataRetention,
            },
            scene: presented.scene,
            diagnostics: compiled.diagnostics,
            validation: compiled.validation,
            canonicalSource: compiled.canonicalSource,
            storyboard,
          },
          traceId,
        );
        return;
      }
    }
    if (request.method === 'GET' && (await serveStatic(pathname, response, traceId))) {
      status = response.statusCode;
      return;
    }
    status = 404;
    sendJson(response, status, { error: { code: 'NOT_FOUND', message: 'Route not found' } }, traceId);
  } catch (error) {
    if (error instanceof SpatialLangSyntaxError || error instanceof SpatialLangSemanticError) status = 400;
    else if (error.code === 'INVALID_JSON' || error.code === 'INVALID_PROMPT') status = 400;
    else if (error.code === 'BODY_TOO_LARGE') status = 413;
    else if (String(error.code ?? '').startsWith('XAI_') || error.code === 'AGENT_NOT_CONFIGURED') status = 502;
    else status = 500;
    sendJson(
      response,
      status,
      {
        error: {
          code: error.code ?? 'INTERNAL_ERROR',
          message: status === 500 ? 'Internal server error' : error.message,
          ...(error.repairLine ? { repairLine: error.repairLine } : {}),
        },
      },
      traceId,
    );
    safeLog({
      traceId,
      method: request.method,
      route: request.url,
      status,
      durationMs: Math.round(performance.now() - started),
      errorCode: error.code ?? 'INTERNAL_ERROR',
      errorName: String(error.name ?? 'Error').slice(0, 80),
      errorMessage: String(error.message ?? 'Unknown error').slice(0, 500),
    });
  } finally {
    if (status < 400) {
      safeLog({
        traceId,
        method: request.method,
        route: request.url,
        status,
        durationMs: Math.round(performance.now() - started),
      });
    }
  }
});

// A validated generation may legitimately consume all bounded model attempts.
// Keep the HTTP envelope wider than that internal cap so Node does not sever a
// repair cycle that the agent pipeline still owns.
server.requestTimeout = AGENT_REQUEST_LIMITS.attemptTimeoutMs * MAX_GENERATION_ATTEMPTS + 30000;
server.headersTimeout = 10000;
server.keepAliveTimeout = 5000;

server.listen(PORT, HOST, () => {
  safeLog({
    event: 'server_started',
    host: HOST,
    port: PORT,
    model: XAI_MODEL,
    agentConfigured: Boolean(process.env.XAI_API_KEY),
    envKeys: ['XAI_API_KEY'],
  });
});
