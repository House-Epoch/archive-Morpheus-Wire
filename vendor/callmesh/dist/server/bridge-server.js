"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.CallmeshBridgeServer = exports.DEFAULT_MAX_BODY_BYTES = void 0;
exports.resolveMaxBodyBytes = resolveMaxBodyBytes;
exports.readBodyLimited = readBodyLimited;
const http = __importStar(require("http"));
const router_1 = require("../router");
const mcp_server_1 = require("../operators/mcp-server");
const call_receipts_1 = require("../operators/call-receipts");
const resolve_1 = require("../selection/resolve");
const conversation_1 = require("../surface/conversation");
const inputs_1 = require("../surface/inputs");
const legacy_name_1 = require("../migration/legacy-name");
const registry_1 = require("../ops/registry");
const access_1 = require("../process/access");
const session_store_1 = require("../operators/session-store");
const limits_1 = require("./limits");
Object.defineProperty(exports, "DEFAULT_MAX_BODY_BYTES", { enumerable: true, get: function () { return limits_1.DEFAULT_MAX_BODY_BYTES; } });
/** The byte limit for request bodies: the option wins, then CALLMESH_MAX_BODY_BYTES, then the default. Only positive integers count. */
function resolveMaxBodyBytes(option, env = process.env) {
    const isLimit = (n) => typeof n === 'number' && Number.isInteger(n) && n > 0;
    if (isLimit(option))
        return option;
    const raw = (env.CALLMESH_MAX_BODY_BYTES || '').trim();
    const fromEnv = /^\d+$/.test(raw) ? Number(raw) : NaN;
    return isLimit(fromEnv) ? fromEnv : limits_1.DEFAULT_MAX_BODY_BYTES;
}
/**
 * Reads a request body as UTF-8 text, counting bytes as the chunks arrive. Once the total passes `limit` it stops reading,
 * drops what it has and fails with payload_too_large, so an endless body never fills memory.
 */
function readBodyLimited(req, limit) {
    return new Promise((resolve, reject) => {
        const chunks = [];
        let total = 0;
        let settled = false;
        const cleanUp = () => {
            req.removeListener('data', onData);
            req.removeListener('end', onEnd);
            req.pause();
        };
        const onData = (chunk) => {
            if (settled)
                return;
            total += typeof chunk === 'string' ? Buffer.byteLength(chunk) : chunk.length;
            if (total > limit) {
                settled = true;
                chunks.length = 0;
                cleanUp();
                reject(new registry_1.OperationError('payload_too_large', `The request body is over the limit of ${limit} bytes.`));
                return;
            }
            chunks.push(typeof chunk === 'string' ? Buffer.from(chunk, 'utf8') : chunk);
        };
        const onEnd = () => {
            if (settled)
                return;
            settled = true;
            resolve(Buffer.concat(chunks).toString('utf8'));
        };
        req.on('data', onData);
        req.on('end', onEnd);
        req.on('error', (err) => {
            if (settled)
                return;
            settled = true;
            reject(err);
        });
    });
}
/** Host name from a Host header value ('127.0.0.1:4317' -> '127.0.0.1', '[::1]:4317' -> '[::1]'). */
function hostNameOf(hostHeader) {
    if (!hostHeader)
        return undefined;
    const bracketed = hostHeader.match(/^\[[^\]]+\]/);
    return bracketed ? bracketed[0] : hostHeader.split(':')[0].toLowerCase();
}
/**
 * Unified HTTP / SSE Bridge, Cloud MCP Server, and Communication Hub Server.
 * Exposes:
 * - `POST /mcp` (Streamable HTTP JSON-RPC 2.0 MCP endpoint for Cloud MCP & remote agents)
 * - `GET /events` (Server-Sent Events real-time stream of CommunicationHub & conversation events)
 * - `POST /dispatch` & `GET /actions` (ProgrammableHandler execution & introspection)
 * - `POST /hub/publish`, `GET /hub/messages`, `POST /hub/handoff` (Multi-agent Communication Hub)
 * - `POST /call`, `POST /conversations`, `POST /conversations/:id/send`, `DELETE /conversations/:id` (CLI-to-App Adapter)
 */
const ANY = {};
/** What POST /call takes. Any other field is refused with invalid_input before anything is admitted or launched. */
const CALL_BODY_SCHEMA = {
    type: 'object',
    properties: { build: ANY, input: ANY, cd: ANY, cwd: ANY, idempotencyKey: ANY, operationId: ANY, operationKey: ANY },
};
/** What a build sent over HTTP may carry (a build named by id is a registered build and carries nothing). */
const BUILD_SCHEMA = {
    type: 'object',
    properties: {
        id: ANY, provider: ANY, mode: ANY, systemInstruction: ANY, operation: ANY, model: ANY, reasoningEffort: ANY, selection: ANY,
        family: ANY, weight: ANY, effort: ANY, nativeEffort: ANY, cd: ANY, cwd: ANY, createCwdIfMissing: ANY, env: ANY, allowedDirs: ANY,
        binaryPath: ANY, noHooks: ANY, extraArgs: ANY, providerOptions: ANY, timeoutMs: ANY, stopGraceMs: ANY,
        ...(0, access_1.accessProperties)(),
    },
};
/** The turn input an HTTP caller may send (callbacks and signals cannot travel over HTTP). */
const TURN_INPUT_SCHEMA = { type: 'object', properties: { userInput: ANY, cd: ANY, cwd: ANY, media: ANY, extraDirs: ANY } };
/** What POST /conversations takes when opening from a registered build id or inline build. */
const CONVERSATION_BUILD_BODY_SCHEMA = {
    type: 'object',
    properties: {
        build: ANY,
        cd: { type: 'string' },
        cwd: { type: 'string' },
        createCwdIfMissing: { type: 'boolean' },
        initialPrompt: { type: 'string' },
        media: { type: 'array', items: { type: 'string' } },
    },
};
/** What POST /conversations takes when opening directly by provider. Any other field is refused with invalid_input. */
const CONVERSATION_OPEN_BODY_SCHEMA = {
    type: 'object',
    properties: {
        provider: { type: 'string' },
        systemInstruction: { type: 'string' },
        operationType: { type: 'string' },
        operationInstructions: { type: 'string' },
        model: ANY, family: ANY, weight: ANY, effort: ANY, nativeEffort: ANY,
        env: ANY,
        cd: { type: 'string' },
        cwd: { type: 'string' },
        createCwdIfMissing: { type: 'boolean' },
        initialPrompt: { type: 'string' },
        media: { type: 'array', items: { type: 'string' } },
        providerOptions: { type: 'object', additionalProperties: true },
        ...(0, access_1.accessProperties)(),
    },
};
/** What POST /conversations/:id/send takes. Any other field is refused with invalid_input. */
const CONVERSATION_SEND_BODY_SCHEMA = {
    type: 'object',
    properties: {
        input: ANY,
        userInput: { type: 'string' },
        cd: { type: 'string' },
        cwd: { type: 'string' },
        media: { type: 'array', items: { type: 'string' } },
        conversationId: { type: 'string' },
        sessionId: { type: 'string' },
    },
};
function refuseUnknown(value, schema, at) {
    const reason = (0, registry_1.checkSchema)(value, schema, at);
    if (reason)
        throw new registry_1.OperationError('invalid_input', reason);
}
class CallmeshBridgeServer {
    router;
    mcpServer;
    server;
    boundPort;
    host;
    requestedPort;
    apiKey;
    allowedOrigins;
    callReceipts;
    maxBodyBytes;
    constructor(options = {}) {
        this.router = options.router || new router_1.CallmeshRouter();
        this.mcpServer = new mcp_server_1.CallmeshMcpServer(this.router, undefined, options.surfaces);
        this.callReceipts = options.callReceipts || new call_receipts_1.CallReceiptStore();
        this.maxBodyBytes = resolveMaxBodyBytes(options.maxBodyBytes);
        this.host = options.host || '127.0.0.1';
        this.requestedPort = options.port ?? 4317;
        this.apiKey = options.apiKey || process.env.CALLMESH_API_KEY;
        this.allowedOrigins = options.allowedOrigins
            ?? (process.env.CALLMESH_ALLOWED_ORIGINS || '').split(',').map((s) => s.trim()).filter(Boolean);
        if (!['127.0.0.1', '::1', 'localhost'].includes(this.host) && !this.apiKey) {
            throw new Error('Callmesh requires an API key when bound beyond loopback');
        }
    }
    getPort() {
        return this.boundPort;
    }
    async start() {
        (0, legacy_name_1.assertNoOldVariables)(); // an old API key or token must never leave the server running with no key
        if (this.server && this.boundPort) {
            return { host: this.host, port: this.boundPort, url: `http://${this.host}:${this.boundPort}` };
        }
        return new Promise((resolve, reject) => {
            const srv = http.createServer((req, res) => {
                void this.handleRequest(req, res);
            });
            srv.on('error', reject);
            srv.listen(this.requestedPort, this.host, () => {
                const addr = srv.address();
                const port = typeof addr === 'object' && addr ? addr.port : this.requestedPort;
                this.server = srv;
                this.boundPort = port;
                resolve({ host: this.host, port, url: `http://${this.host}:${port}` });
            });
        });
    }
    async stop() {
        await this.router.closeAllSessions();
        if (!this.server)
            return;
        return new Promise((resolve) => {
            this.server.close(() => {
                this.server = undefined;
                this.boundPort = undefined;
                resolve();
            });
        });
    }
    async handleRequest(req, res) {
        // Browser guard. This server runs agent CLIs with file and shell access, so a web page the user happens to have
        // open must never be able to reach it. Non-browser clients (apps, scripts, MCP clients) send no Origin header and
        // are unaffected. A browser page is allowed only from this machine or from an origin the operator listed.
        const origin = typeof req.headers.origin === 'string' ? req.headers.origin : undefined;
        if (origin !== undefined) {
            if (!this.isAllowedOrigin(origin)) {
                this.sendJson(res, 403, { code: 'origin_not_allowed', error: 'This origin may not call Callmesh. List it in CALLMESH_ALLOWED_ORIGINS to allow it.' });
                return;
            }
            res.setHeader('Access-Control-Allow-Origin', origin);
            res.setHeader('Vary', 'Origin');
        }
        // DNS-rebinding guard: when listening on loopback only, the request must have been addressed to loopback.
        if (CallmeshBridgeServer.isLoopbackName(this.host) && !CallmeshBridgeServer.isLoopbackName(hostNameOf(req.headers.host))) {
            this.sendJson(res, 403, { code: 'host_not_allowed', error: 'Callmesh is bound to this machine only.' });
            return;
        }
        res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS');
        res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Accept, Authorization');
        if (req.method === 'OPTIONS') {
            res.writeHead(204);
            res.end();
            return;
        }
        // Optional Bearer token check when apiKey is configured for Cloud MCP
        if (this.apiKey) {
            const authHeader = req.headers.authorization || '';
            if (authHeader !== `Bearer ${this.apiKey}`) {
                this.sendJson(res, 401, { error: 'Unauthorized: invalid or missing Bearer token' });
                return;
            }
        }
        const url = new URL(req.url || '/', `http://${this.host}:${this.boundPort || 4317}`);
        const pathname = url.pathname;
        // every route (and every exemption) is decided on the normalised path; a raw path that normalises to something
        // else (dot segments, backslashes) is refused, so no raw prefix can stand in for another route
        const rawPath = (req.url || '/').split('?')[0];
        if (rawPath !== pathname) {
            this.sendJson(res, 400, { error: 'The request path is not in normal form', code: 'invalid_input' });
            return;
        }
        // set when a body read this request was refused for size; the answer is then 413 whatever a surface returns
        let bodyRefused;
        try {
            // GET /health
            if (req.method === 'GET' && pathname === '/health') {
                this.sendJson(res, 200, {
                    status: 'ok',
                    activeSessions: this.router.listActiveSessions().length,
                    registeredActions: this.router.handler.listActions().length,
                });
                return;
            }
            // POST /mcp — Streamable HTTP JSON-RPC 2.0 MCP Endpoint (for Cloud MCP & Remote Connectors)
            if (req.method === 'POST' && pathname === '/mcp') {
                const body = await this.readJsonBody(req);
                if (Array.isArray(body)) {
                    const responses = [];
                    for (const item of body) {
                        const r = await this.mcpServer.handleRequest(item);
                        if (r)
                            responses.push(r);
                    }
                    this.sendJson(res, 200, responses);
                    return;
                }
                const rpcResponse = await this.mcpServer.handleRequest(body);
                if (!rpcResponse) {
                    res.writeHead(202);
                    res.end();
                    return;
                }
                this.sendJson(res, 200, rpcResponse);
                return;
            }
            // GET /events — Server-Sent Events (SSE) Live Communication Hub Stream
            if (req.method === 'GET' && pathname === '/events') {
                const channel = url.searchParams.get('channel') || undefined;
                res.writeHead(200, {
                    'Content-Type': 'text/event-stream; charset=utf-8',
                    'Cache-Control': 'no-cache, no-transform',
                    Connection: 'keep-alive',
                });
                res.write(`event: connected\ndata: ${JSON.stringify({ status: 'connected', channel: channel || 'all' })}\n\n`);
                const unsubscribe = this.router.hub.subscribe((msg) => {
                    res.write(`event: message\ndata: ${JSON.stringify(msg)}\n\n`);
                }, channel);
                req.on('close', () => {
                    unsubscribe();
                });
                return;
            }
            // GET /actions & POST /dispatch — Programmable Handler
            if (req.method === 'GET' && pathname === '/actions') {
                this.sendJson(res, 200, { actions: this.router.handler.listActions() });
                return;
            }
            if (req.method === 'POST' && pathname === '/dispatch') {
                const body = (await this.readJsonBody(req));
                let dispatched;
                try {
                    dispatched = await this.router.handler.dispatch(body.action, body);
                }
                catch (err) {
                    if (err.code !== 'invalid_input')
                        throw err;
                    this.sendJson(res, 400, { error: err.message, code: 'invalid_input' });
                    return;
                }
                this.sendJson(res, 200, (0, conversation_1.conversationOut)(dispatched, (0, conversation_1.usedOldSpelling)(body)));
                return;
            }
            // POST /hub/publish, GET /hub/messages, POST /hub/handoff — Multi-Agent Communication Hub
            if (req.method === 'POST' && pathname === '/hub/publish') {
                const body = (await this.readJsonBody(req));
                const message = this.router.hub.publish(body);
                this.sendJson(res, 201, { message });
                return;
            }
            if (req.method === 'GET' && pathname === '/hub/messages') {
                const messages = this.router.hub.read({
                    channel: url.searchParams.get('channel') || undefined,
                    recipient: url.searchParams.get('recipient') || undefined,
                    sender: url.searchParams.get('sender') || undefined,
                    since: url.searchParams.get('since') || undefined,
                    limit: url.searchParams.get('limit') ? Number(url.searchParams.get('limit')) : undefined,
                });
                this.sendJson(res, 200, { messages });
                return;
            }
            if (req.method === 'POST' && pathname === '/hub/handoff') {
                const body = (await this.readJsonBody(req));
                let handoffResult;
                try {
                    handoffResult = await this.router.hub.handoff(body);
                }
                catch (err) {
                    if (err.code !== 'invalid_input')
                        throw err;
                    this.sendJson(res, 400, { error: err.message, code: 'invalid_input' });
                    return;
                }
                this.sendJson(res, 200, (0, conversation_1.conversationOut)(handoffResult, (0, conversation_1.usedOldSpelling)(body, 'targetSessionId')));
                return;
            }
            // GET /discover
            if (req.method === 'GET' && (pathname === '/discover' || pathname === '/doctor')) {
                const providers = await this.router.discoverAll();
                this.sendJson(res, 200, { providers });
                return;
            }
            // POST /maintain
            if (req.method === 'POST' && pathname === '/maintain') {
                const body = (await this.readJsonBody(req));
                if (body.provider) {
                    const report = await this.router.ensureReady(body.provider, body.options);
                    this.sendJson(res, 200, { report });
                }
                else {
                    const reports = await this.router.maintainAll(body.options);
                    this.sendJson(res, 200, { reports });
                }
                return;
            }
            // GET /builds & POST /builds
            if (pathname === '/builds') {
                if (req.method === 'GET') {
                    this.sendJson(res, 200, { builds: this.router.builds.list() });
                    return;
                }
                if (req.method === 'POST') {
                    const build = (await this.readJsonBody(req));
                    const registered = this.router.registerBuild(build);
                    this.sendJson(res, 201, { build: registered });
                    return;
                }
            }
            // POST /call (Single-Off execution: runs once and kills terminal on completion)
            if (req.method === 'POST' && (pathname === '/call' || pathname === '/run')) {
                const body = (await this.readJsonBody(req));
                refuseUnknown(body, CALL_BODY_SCHEMA, 'body');
                if (body.input && typeof body.input === 'object')
                    refuseUnknown(body.input, TURN_INPUT_SCHEMA, 'body.input');
                body.build = this.withSelection(body.build);
                const run = () => this.router.call(body.build, body.input, { cd: body.cd || body.cwd });
                // With a key, a repeat returns the first call's stored result instead of running the tool again.
                const key = (0, call_receipts_1.readIdempotencyKey)(body.idempotencyKey, body.operationId, body.operationKey);
                let result;
                try {
                    result = key
                        ? await this.callReceipts.run(key, { build: body.build, input: body.input, cd: body.cd || body.cwd }, run)
                        : await run();
                }
                catch (err) {
                    if (err.code !== 'idempotency_conflict')
                        throw err;
                    this.sendJson(res, 409, { error: err.message, code: 'idempotency_conflict' });
                    return;
                }
                this.sendJson(res, 200, { result });
                return;
            }
            // The conversation routes. /sessions is the old spelling of the same routes: it is accepted and routed to the same code,
            // and answers with both names so a caller that reads sessionId keeps working. Every conversation operation goes through
            // the shared operator and persistent conversation store.
            const legacyRoute = pathname === '/sessions' || pathname.startsWith('/sessions/');
            const route = legacyRoute ? pathname.replace(/^\/sessions/, '/conversations') : pathname;
            const operator = this.mcpServer.operator;
            // GET /conversations (List saved conversations across all doors)
            if (req.method === 'GET' && route === '/conversations') {
                (0, conversation_1.pickIdSpelling)(url.searchParams.get('conversationId'), url.searchParams.get('sessionId'), 'conversationId', 'sessionId');
                const parseBoolQuery = (raw, field) => {
                    if (raw === null || raw === '')
                        return undefined;
                    if (raw === 'true' || raw === '1')
                        return true;
                    if (raw === 'false' || raw === '0')
                        return false;
                    throw new registry_1.OperationError('invalid_input', `${field} must be true or false.`);
                };
                const includeClosed = Boolean(parseBoolQuery(url.searchParams.get('includeClosed'), 'includeClosed') ??
                    parseBoolQuery(url.searchParams.get('all'), 'all'));
                const listed = operator.listSessionsWithDamaged(includeClosed);
                this.sendJson(res, 200, (0, conversation_1.conversationOut)({
                    sessions: listed.sessions.map((s) => ({
                        sessionId: s.sessionId,
                        provider: s.provider,
                        providerSessionId: s.providerSessionId,
                        cwd: s.build?.cd || s.build?.cwd,
                        turnCount: s.history.length,
                        revision: s.revision,
                        closed: s.closed,
                        createdAt: s.createdAt,
                        updatedAt: s.updatedAt,
                    })),
                    ...(listed.damaged.length ? { damaged: listed.damaged } : {}),
                }, legacyRoute));
                return;
            }
            // POST /conversations (Open a persistent conversation)
            if (req.method === 'POST' && route === '/conversations') {
                const parsedBody = await this.readJsonBody(req);
                if (!parsedBody || typeof parsedBody !== 'object' || Array.isArray(parsedBody)) {
                    throw new registry_1.OperationError('invalid_input', 'POST /conversations requires a JSON object body.');
                }
                const body = parsedBody;
                const legacy = legacyRoute;
                let opened;
                if (body.build !== undefined) {
                    refuseUnknown(body, CONVERSATION_BUILD_BODY_SCHEMA, 'body');
                    if (typeof body.build !== 'string' && (!body.build || typeof body.build !== 'object' || Array.isArray(body.build))) {
                        throw new registry_1.OperationError('invalid_input', 'body.build must be a registered build id or build object.');
                    }
                    const targetCd = typeof body.cd === 'string' ? body.cd : typeof body.cwd === 'string' ? body.cwd : undefined;
                    const initialPrompt = typeof body.initialPrompt === 'string' ? body.initialPrompt : undefined;
                    const media = Array.isArray(body.media) ? body.media : undefined;
                    const createCwdIfMissing = typeof body.createCwdIfMissing === 'boolean' ? body.createCwdIfMissing : undefined;
                    opened = await operator.openBuildSession(this.withSelection(body.build), { cd: targetCd, createCwdIfMissing, initialPrompt, media });
                }
                else {
                    refuseUnknown(body, CONVERSATION_OPEN_BODY_SCHEMA, 'body');
                    const access = (0, access_1.accessFrom)(body, 'body');
                    if (typeof body.provider !== 'string' || body.provider.length === 0) {
                        throw new registry_1.OperationError('invalid_input', 'POST /conversations requires build or provider.');
                    }
                    let env;
                    try {
                        env = (0, inputs_1.parseEnvObject)(body.env);
                    }
                    catch (err) {
                        throw new registry_1.OperationError('invalid_input', err.message);
                    }
                    const targetCd = typeof body.cd === 'string' ? body.cd : typeof body.cwd === 'string' ? body.cwd : undefined;
                    const initialPrompt = typeof body.initialPrompt === 'string' ? body.initialPrompt : undefined;
                    const media = Array.isArray(body.media) ? body.media : undefined;
                    const createCwdIfMissing = typeof body.createCwdIfMissing === 'boolean' ? body.createCwdIfMissing : undefined;
                    opened = await operator.openSession({
                        provider: body.provider,
                        systemInstruction: typeof body.systemInstruction === 'string' ? body.systemInstruction : undefined,
                        operationType: typeof body.operationType === 'string' ? body.operationType : undefined,
                        operationInstructions: typeof body.operationInstructions === 'string' ? body.operationInstructions : undefined,
                        ...(0, inputs_1.argSelection)(body),
                        ...access,
                        env,
                        providerOptions: body.providerOptions,
                        cd: targetCd,
                        cwd: targetCd,
                        createCwdIfMissing,
                        initialPrompt,
                        media,
                    });
                }
                this.sendJson(res, 201, (0, conversation_1.conversationOut)((0, inputs_1.hideEnvValues)({
                    sessionId: opened.sessionId,
                    provider: opened.provider,
                    providerSessionId: opened.providerSessionId,
                    cwd: opened.cwd,
                    turnCount: opened.turnCount,
                    revision: opened.revision,
                    ...(opened.firstTurnResult ? { firstTurnResult: opened.firstTurnResult } : {}),
                    selection: opened.selection,
                    access: opened.access,
                    build: opened.build,
                }), legacy));
                return;
            }
            // GET /conversations/:id & GET /conversations/:id/history (Read saved conversation and turn history)
            const conversationHistoryMatch = route.match(/^\/conversations\/([^/]+)(?:\/history)?$/);
            if (req.method === 'GET' && conversationHistoryMatch) {
                const conversationId = decodeURIComponent(conversationHistoryMatch[1]);
                const bodyOrQueryId = (0, conversation_1.pickIdSpelling)(url.searchParams.get('conversationId'), url.searchParams.get('sessionId'), 'conversationId', 'sessionId');
                if (bodyOrQueryId !== null && bodyOrQueryId !== undefined && bodyOrQueryId !== conversationId) {
                    throw new registry_1.OperationError('invalid_input', 'The id in the query does not match the conversation id in the path.');
                }
                const data = operator.getSessionData(conversationId);
                if (!data) {
                    this.sendJson(res, 404, { error: `Conversation '${conversationId}' not found.` });
                    return;
                }
                this.sendJson(res, 200, (0, conversation_1.conversationOut)((0, inputs_1.hideEnvValues)({
                    ...data,
                    cwd: data.build?.cd || data.build?.cwd,
                    turnCount: data.history.length,
                }), legacyRoute));
                return;
            }
            // POST /conversations/:id/send (Send next turn in an open or saved conversation)
            const conversationSendMatch = route.match(/^\/conversations\/([^/]+)\/(?:send|message)$/);
            if (req.method === 'POST' && conversationSendMatch) {
                const conversationId = decodeURIComponent(conversationSendMatch[1]);
                const parsedBody = await this.readJsonBody(req);
                if (!parsedBody || typeof parsedBody !== 'object' || Array.isArray(parsedBody)) {
                    throw new registry_1.OperationError('invalid_input', 'Conversation send requires a JSON object body.');
                }
                const body = parsedBody;
                refuseUnknown(body, CONVERSATION_SEND_BODY_SCHEMA, 'body');
                const bodyId = (0, conversation_1.pickIdSpelling)(body.conversationId, body.sessionId, 'conversationId', 'sessionId');
                if (bodyId !== undefined && bodyId !== conversationId) {
                    throw new registry_1.OperationError('invalid_input', 'The conversation id in the request body does not match the conversation id in the path.');
                }
                const legacy = legacyRoute || (0, conversation_1.usedOldSpelling)(body);
                const stored = operator.getSessionData(conversationId);
                if (!stored && !this.router.getSession(conversationId)) {
                    this.sendJson(res, 404, { error: `Conversation '${conversationId}' not found.` });
                    return;
                }
                if (stored?.closed) {
                    await this.router.closeSession(conversationId);
                    this.sendJson(res, 409, { error: `Conversation '${conversationId}' is already closed.` });
                    return;
                }
                const overrideCd = typeof body.cd === 'string' ? body.cd : typeof body.cwd === 'string' ? body.cwd : undefined;
                const rawInput = body.input;
                const bodyMedia = Array.isArray(body.media) ? body.media : undefined;
                let turnInput;
                if (typeof rawInput === 'string') {
                    turnInput = { userInput: rawInput, cd: overrideCd, media: bodyMedia };
                }
                else if (rawInput && typeof rawInput === 'object' && !Array.isArray(rawInput)) {
                    refuseUnknown(rawInput, TURN_INPUT_SCHEMA, 'body.input');
                    if (typeof rawInput.userInput !== 'string') {
                        throw new registry_1.OperationError('invalid_input', 'body.input.userInput must be a string.');
                    }
                    const typed = rawInput;
                    turnInput = { ...typed, cd: overrideCd ?? typed.cd ?? typed.cwd, media: typed.media ?? bodyMedia };
                }
                else if (typeof body.userInput === 'string') {
                    turnInput = { userInput: body.userInput, cd: overrideCd, media: bodyMedia };
                }
                else {
                    throw new registry_1.OperationError('invalid_input', 'Conversation send requires input (a string or { userInput }) or userInput.');
                }
                const sent = await operator.sendSessionTurn({
                    sessionId: conversationId,
                    userInput: turnInput.userInput,
                    cd: overrideCd,
                    media: bodyMedia,
                    turnInput,
                });
                this.sendJson(res, 200, (0, conversation_1.conversationOut)((0, inputs_1.hideEnvValues)({
                    sessionId: sent.sessionId,
                    provider: sent.provider,
                    providerSessionId: sent.providerSessionId,
                    cwd: sent.cwd,
                    turnCount: sent.history.length,
                    turnNumber: sent.turnNumber,
                    revision: sent.revision,
                    continuity: sent.continuity,
                    selection: sent.selection,
                    access: sent.access,
                    history: sent.history,
                    result: sent.result,
                }), legacy));
                return;
            }
            // DELETE /conversations/:id (Close the conversation in memory and in the store)
            const conversationDeleteMatch = route.match(/^\/conversations\/([^/]+)$/);
            if (req.method === 'DELETE' && conversationDeleteMatch) {
                const conversationId = decodeURIComponent(conversationDeleteMatch[1]);
                const queryId = (0, conversation_1.pickIdSpelling)(url.searchParams.get('conversationId'), url.searchParams.get('sessionId'), 'conversationId', 'sessionId');
                if (queryId !== null && queryId !== undefined && queryId !== conversationId) {
                    throw new registry_1.OperationError('invalid_input', 'The id in the query does not match the conversation id in the path.');
                }
                const closed = await operator.closeSession(conversationId);
                this.sendJson(res, 200, (0, conversation_1.conversationOut)(closed, legacyRoute));
                return;
            }
            // Feature surfaces (jobs, rooms, extensions, ...). The body is read once and shared by every surface.
            let bodyText;
            const readText = () => (bodyText ??= readBodyLimited(req, this.maxBodyBytes).catch((err) => {
                if (err instanceof registry_1.OperationError && err.code === 'payload_too_large')
                    bodyRefused = err;
                throw err;
            }));
            for (const surface of this.mcpServer.surfaces) {
                const handled = await surface.handleHttp({
                    method: req.method || 'GET',
                    pathname,
                    query: url.searchParams,
                    readJson: async () => {
                        const raw = await readText();
                        if (!raw.trim())
                            return {};
                        try {
                            return JSON.parse(raw);
                        }
                        catch (err) {
                            throw new Error(`Invalid JSON request body: ${err.message}`);
                        }
                    },
                    readText,
                    headers: req.headers,
                });
                if (bodyRefused) {
                    this.sendPayloadTooLarge(res, bodyRefused);
                    return;
                }
                if (handled) {
                    this.sendJson(res, handled.status, handled.body);
                    return;
                }
            }
            this.sendJson(res, 404, { error: `Route not found: ${req.method} ${pathname}` });
        }
        catch (err) {
            if (bodyRefused) {
                this.sendPayloadTooLarge(res, bodyRefused);
                return;
            }
            if (err instanceof registry_1.OperationError && err.code === 'payload_too_large') {
                this.sendPayloadTooLarge(res, err);
                return;
            }
            // a request the selection rules refuse: a word outside the contract, a conflict, a model the connector does not offer, no profile
            if (err instanceof registry_1.OperationError && (err.code === 'invalid_input' || err.code === 'capability_unknown' || err.code === 'model_unavailable')) {
                this.sendJson(res, 400, { error: err.message, code: err.code });
                return;
            }
            // a request the provider cannot hold exactly (a read-only level its tool has no switch for): refused, never widened
            if (err?.code === 'unsupported_confinement') {
                this.sendJson(res, 400, { error: err.message, code: 'unsupported_confinement' });
                return;
            }
            // a conversation store error: its own status, its code and its facts, the same ones the command and MCP carry
            if (err instanceof session_store_1.ConversationStoreError) {
                this.sendJson(res, err.httpStatus, { error: err.message, code: err.code, ...(err.details ? { details: err.details } : {}) });
                return;
            }
            const continuityCode = err?.code;
            if (continuityCode === 'outcome_unknown' || continuityCode === 'exact_session_unavailable' || continuityCode === 'delivery_journal_failed') {
                this.sendJson(res, continuityCode === 'delivery_journal_failed' ? 500 : 409, { error: err.message, code: continuityCode });
                return;
            }
            const message = err instanceof Error ? err.message : String(err);
            this.sendJson(res, 500, { error: message });
        }
    }
    /**
     * A build given inline asks for its model and effort in the owner's words: `selection`, or the same words (`model`,
     * `family`, `weight`, `effort`, `nativeEffort`) directly on the build. Every word is checked here, so a wrong one is a 400,
     * and the router resolves them once. A build named by id is a registered build and is used as registered.
     */
    withSelection(build) {
        if (!build || typeof build !== 'object')
            return build;
        refuseUnknown(build, BUILD_SCHEMA, 'build');
        const raw = build;
        const fromBuild = { ...raw.selection };
        for (const key of ['family', 'weight', 'effort', 'nativeEffort']) {
            if (raw[key] !== undefined)
                fromBuild[key] = raw[key];
            delete raw[key];
        }
        if (build.model !== undefined && fromBuild.model === undefined)
            fromBuild.model = build.model;
        if (build.reasoningEffort !== undefined) {
            if (typeof build.reasoningEffort !== 'string')
                throw new registry_1.OperationError('invalid_input', 'reasoningEffort must be a string: the program\'s own level name');
            if (fromBuild.effort === undefined && fromBuild.nativeEffort === undefined)
                fromBuild.nativeEffort = build.reasoningEffort;
        }
        const selection = (0, resolve_1.selectionFrom)(fromBuild);
        const out = { ...build, selection };
        delete out.model;
        delete out.reasoningEffort;
        // the access controls on the build are checked by the one reader every door uses
        return (0, access_1.withAccess)(out, out, 'build');
    }
    static isLoopbackName(name) {
        return name === 'localhost' || name === '127.0.0.1' || name === '::1' || name === '[::1]';
    }
    isAllowedOrigin(origin) {
        if (this.allowedOrigins.includes('*') || this.allowedOrigins.includes(origin))
            return true;
        try {
            return CallmeshBridgeServer.isLoopbackName(new URL(origin).hostname);
        }
        catch {
            return false; // 'null' (sandboxed frames, file pages) and malformed origins
        }
    }
    sendJson(res, status, payload) {
        const data = JSON.stringify(payload, null, 2);
        res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(data);
    }
    /** Answers 413 with a structured body and closes the connection, so the rest of an oversized body is not read. */
    sendPayloadTooLarge(res, err) {
        res.setHeader('Connection', 'close');
        this.sendJson(res, 413, { code: 'payload_too_large', error: err.message });
    }
    async readJsonBody(req) {
        const raw = await readBodyLimited(req, this.maxBodyBytes);
        if (!raw.trim())
            return {};
        try {
            return JSON.parse(raw);
        }
        catch (err) {
            throw new Error(`Invalid JSON request body: ${err.message}`);
        }
    }
}
exports.CallmeshBridgeServer = CallmeshBridgeServer;
//# sourceMappingURL=bridge-server.js.map