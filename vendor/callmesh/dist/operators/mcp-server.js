"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.CallmeshMcpServer = void 0;
const cli_operator_1 = require("./cli-operator");
const session_store_1 = require("./session-store");
const conversation_1 = require("../surface/conversation");
const call_receipts_1 = require("./call-receipts");
const surface_1 = require("../surface");
const inputs_1 = require("../surface/inputs");
const registry_1 = require("../ops/registry");
const access_1 = require("../process/access");
const mcp_profile_1 = require("./mcp-profile");
/**
 * The old spelling of a conversation id (`sessionId` for `conversationId`, `targetSessionId` for `targetConversationId`) is
 * still read by the handlers, so it is accepted. The id is required under either spelling. The engine tools do not name the
 * old word in their list (they say conversation only); the old-spelling alias tools list it, and the check uses this form.
 */
function withOldSpelling(schema) {
    const props = schema.properties;
    if (!('conversationId' in props) && !('targetConversationId' in props))
        return schema;
    const properties = { ...props };
    if ('conversationId' in props)
        properties.sessionId = { type: 'string', description: 'The old spelling of conversationId.' };
    if ('targetConversationId' in props)
        properties.targetSessionId = { type: 'string', description: 'The old spelling of targetConversationId.' };
    const required = schema.required ?? [];
    if (!required.includes('conversationId'))
        return { ...schema, properties };
    return {
        ...schema,
        properties,
        required: required.filter((k) => k !== 'conversationId'),
        anyOf: [{ required: ['conversationId'] }, { required: ['sessionId'] }],
    };
}
/**
 * MCP (Model Context Protocol) Operator Server over stdio.
 * Allows any MCP-compatible agent (Claude Code, Claude Desktop, Cursor, Antigravity, Codex, Grok, Kimi)
 * to operate `callmesh` as an MCP tool provider.
 *
 * Supports both NDJSON (newline-delimited JSON-RPC, MCP 2024-11-05+) and Content-Length framed stdio.
 */
class CallmeshMcpServer {
    operator;
    /** Feature surfaces (jobs, rooms, extensions, ...) whose tools are served next to the core tools. */
    surfaces;
    constructor(router, sessionStore, surfaces) {
        this.operator = new cli_operator_1.ExternalCliOperator(router, sessionStore);
        this.surfaces = surfaces ?? (0, surface_1.createFeatureSurfaces)(this.operator.router);
    }
    /** Provider ids for tool schemas: read from the router so extensions appear without a code change. */
    providerEnum() {
        return this.operator.router.listProviders();
    }
    /**
     * Returns the MCP tool definitions exposed to external agents.
     */
    getToolsList() {
        const core = this.coreTools();
        return [...core, ...this.aliasTools(core), ...this.surfaces.flatMap((surface) => surface.mcpTools())];
    }
    /** The old tool names (callmesh_session_*): still served, listed as one line each, and answered through the same code. */
    aliasTools(core) {
        return core
            .filter((t) => t.name.startsWith('callmesh_conversation_'))
            .map((t) => ({ name: t.name.replace('callmesh_conversation_', 'callmesh_session_'), description: `Alias of ${t.name}.`, inputSchema: withOldSpelling(t.inputSchema) }));
    }
    coreTools() {
        return (0, mcp_profile_1.coreToolDefinitions)(this.providerEnum());
    }
    /**
     * Handles a single JSON-RPC 2.0 request and returns a JSON-RPC 2.0 response (or undefined for notifications).
     */
    async handleRequest(req) {
        // Notifications do not have an id and do not expect a response
        if (req.id === undefined || req.id === null) {
            return undefined;
        }
        try {
            switch (req.method) {
                case 'initialize': {
                    const requested = req.params?.protocolVersion;
                    // a version we do not support (or none at all) is answered with the newest one we do support
                    const answered = requested !== undefined && mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS.includes(requested)
                        ? requested
                        : mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS[mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS.length - 1];
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: {
                            protocolVersion: answered,
                            capabilities: {
                                tools: { listChanged: false },
                            },
                            serverInfo: {
                                name: 'callmesh',
                                version: '1.0.0',
                            },
                            instructions: mcp_profile_1.MCP_INSTRUCTIONS,
                        },
                    };
                }
                case 'ping': {
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: {},
                    };
                }
                case 'tools/list': {
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: {
                            tools: this.getToolsList(),
                        },
                    };
                }
                case 'resources/list': {
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: { resources: [] },
                    };
                }
                case 'prompts/list': {
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: { prompts: [] },
                    };
                }
                case 'tools/call': {
                    const toolName = req.params?.name;
                    const args = (req.params?.arguments || {});
                    const toolResult = (0, inputs_1.hideEnvValues)(await this.executeToolCall(toolName, args));
                    // a tool that declares an outputSchema is answered with its result as structuredContent too
                    const declared = this.surfaces.some((sf) => sf.mcpTools().some((tool) => tool.name === toolName && tool.outputSchema !== undefined));
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        result: {
                            content: [
                                {
                                    type: 'text',
                                    text: JSON.stringify(toolResult, null, 2),
                                },
                            ],
                            ...(declared && toolResult && typeof toolResult === 'object' && !Array.isArray(toolResult) ? { structuredContent: toolResult } : {}),
                            isError: false,
                        },
                    };
                }
                default: {
                    return {
                        jsonrpc: '2.0',
                        id: req.id,
                        error: {
                            code: -32601,
                            message: `Method not found: ${req.method}`,
                        },
                    };
                }
            }
        }
        catch (err) {
            const message = err instanceof Error ? err.message : String(err);
            const code = err?.code;
            if (req.method === 'tools/call') {
                // an engine error carries a machine-readable code (OperationError); the text stays the same JSON object, with code added after error
                const thrownCode = err?.code;
                const code = err instanceof Error && typeof thrownCode === 'string' && thrownCode ? thrownCode : undefined;
                // a conversation store error also carries its facts (the current revision, the damaged file and why)
                const details = err instanceof session_store_1.ConversationStoreError ? err.details : undefined;
                return {
                    jsonrpc: '2.0',
                    id: req.id,
                    result: {
                        content: [
                            {
                                type: 'text',
                                text: JSON.stringify({ error: message, ...(code !== undefined ? { code } : {}), ...(details ? { details } : {}) }, null, 2),
                            },
                        ],
                        isError: true,
                        structuredContent: { error: { code: code ?? 'error', message, ...(details ? { details } : {}) } },
                    },
                };
            }
            return {
                jsonrpc: '2.0',
                id: req.id,
                error: {
                    code: -32000,
                    message,
                },
            };
        }
    }
    async executeToolCall(name, args) {
        // the old tool names run the same code; a request that used the old input names is answered in both words
        const aliased = name.startsWith('callmesh_session_');
        const canonical = aliased ? 'callmesh_conversation_' + name.slice('callmesh_session_'.length) : name;
        // a core tool (an old-spelling alias is checked against the tool it aliases) checks its input against its own schema
        // before anything runs: a wrong type, a missing field or an unknown field is refused as invalid_input
        const tool = this.coreTools().find((t) => t.name === canonical);
        if (tool) {
            const reason = (0, registry_1.checkSchema)(args, withOldSpelling(tool.inputSchema), 'input');
            if (reason)
                throw new registry_1.OperationError('invalid_input', `${name}: ${reason}`);
        }
        const out = await this.runTool(canonical, args);
        if (canonical.startsWith('callmesh_conversation_'))
            return (0, conversation_1.conversationOut)(out, aliased);
        if (canonical === 'callmesh_hub_handoff')
            return (0, conversation_1.conversationOut)(out, (0, conversation_1.usedOldSpelling)(args, 'targetSessionId'));
        if (canonical === 'callmesh_dispatch')
            return (0, conversation_1.conversationOut)(out, (0, conversation_1.usedOldSpelling)(args));
        return out;
    }
    async runTool(name, args) {
        switch (name) {
            case 'callmesh_discover': {
                const provider = args.provider;
                if (provider) {
                    return this.operator.router.discoverProvider(provider);
                }
                return this.operator.router.discoverAll();
            }
            case 'callmesh_maintain': {
                const provider = args.provider;
                const options = {
                    autoInstall: args.autoInstall ?? true,
                    autoUpdate: args.autoUpdate ?? true,
                    autoLogin: args.autoLogin ?? false,
                };
                if (provider) {
                    return this.operator.router.ensureReady(provider, options);
                }
                return this.operator.router.maintainAll(options);
            }
            case 'callmesh_single_call': {
                const targetCd = (args.cd || args.cwd);
                const res = await this.operator.runSingleCall({
                    provider: args.provider,
                    userInput: String(args.userInput || ''),
                    systemInstruction: args.systemInstruction,
                    operationType: args.operationType,
                    operationInstructions: args.operationInstructions,
                    media: Array.isArray(args.media) ? args.media : undefined,
                    ...(0, inputs_1.argSelection)(args),
                    ...(0, access_1.accessFrom)(args),
                    env: (0, inputs_1.parseEnvObject)(args.env),
                    cd: targetCd,
                    cwd: targetCd,
                    idempotencyKey: (0, call_receipts_1.readIdempotencyKey)(args.idempotencyKey, args.operationId, args.operationKey),
                });
                return (0, inputs_1.hideEnvValues)({
                    ...(res.deduplicated ? { deduplicated: true } : {}),
                    provider: res.provider,
                    mode: res.mode,
                    text: res.text,
                    processKilled: res.processKilled,
                    durationMs: res.durationMs,
                    grantedDirs: res.grantedDirs,
                    mediaFiles: res.mediaFiles,
                    selection: res.selection,
                    access: res.access,
                    // the command without its arguments (they can carry the prompt or a secret): the same on a first call and a retry
                    commandSpec: res.commandSpec
                        ? {
                            executable: res.commandSpec.executable,
                            args: [],
                            cwd: res.commandSpec.cwd,
                            ...(res.commandSpec.env !== undefined ? { env: res.commandSpec.env } : {}),
                        }
                        : res.commandSpec,
                });
            }
            case 'callmesh_conversation_open': {
                const targetCd = (args.cd || args.cwd);
                const opened = await this.operator.openSession({
                    provider: args.provider,
                    systemInstruction: args.systemInstruction,
                    operationType: args.operationType,
                    operationInstructions: args.operationInstructions,
                    initialPrompt: args.initialPrompt,
                    media: Array.isArray(args.media) ? args.media : undefined,
                    ...(0, inputs_1.argSelection)(args),
                    ...(0, access_1.accessFrom)(args),
                    env: (0, inputs_1.parseEnvObject)(args.env),
                    cd: targetCd,
                    cwd: targetCd,
                });
                return {
                    sessionId: opened.sessionId,
                    provider: opened.provider,
                    providerSessionId: opened.providerSessionId,
                    cwd: opened.cwd,
                    turnCount: opened.turnCount,
                    firstTurnText: opened.firstTurnResult?.text,
                    selection: opened.selection,
                    access: opened.access,
                };
            }
            case 'callmesh_conversation_send': {
                const turnRes = await this.operator.sendSessionTurn({
                    sessionId: String((0, conversation_1.conversationIdIn)(args)),
                    userInput: String(args.userInput || ''),
                    cd: (args.cd || args.cwd),
                    media: Array.isArray(args.media) ? args.media : undefined,
                });
                return {
                    sessionId: turnRes.sessionId,
                    provider: turnRes.provider,
                    providerSessionId: turnRes.providerSessionId,
                    cwd: turnRes.cwd,
                    turnNumber: turnRes.turnNumber,
                    revision: turnRes.revision,
                    continuity: turnRes.continuity,
                    text: turnRes.result.text,
                    durationMs: turnRes.result.durationMs,
                    grantedDirs: turnRes.result.grantedDirs,
                    selection: turnRes.selection,
                    access: turnRes.access,
                };
            }
            case 'callmesh_conversation_list': {
                const listed = this.operator.listSessionsWithDamaged(Boolean(args.includeClosed));
                return {
                    sessions: listed.sessions.map((s) => ({
                        sessionId: s.sessionId,
                        provider: s.provider,
                        providerSessionId: s.providerSessionId,
                        turnCount: s.history.length,
                        closed: s.closed,
                        updatedAt: s.updatedAt,
                    })),
                    // records that could not be listed (damaged or unreadable), each with its file and the reason; present only when there are some
                    ...(listed.damaged.length ? { damaged: listed.damaged } : {}),
                };
            }
            case 'callmesh_conversation_history': {
                const id = String((0, conversation_1.conversationIdIn)(args));
                const data = this.operator.getSessionData(id);
                if (!data) {
                    throw new Error(`Conversation '${id}' not found.`);
                }
                return (0, inputs_1.hideEnvValues)({
                    ...data,
                    cwd: data.build?.cd || data.build?.cwd,
                    turnCount: data.history.length,
                });
            }
            case 'callmesh_conversation_close': {
                return this.operator.closeSession(String((0, conversation_1.conversationIdIn)(args)));
            }
            case 'callmesh_hub_publish': {
                return this.operator.router.hub.publish({
                    channel: args.channel,
                    sender: String(args.sender),
                    recipient: args.recipient,
                    text: String(args.text),
                    media: Array.isArray(args.media) ? args.media : undefined,
                });
            }
            case 'callmesh_hub_read': {
                return {
                    messages: this.operator.router.hub.read({
                        channel: args.channel,
                        recipient: args.recipient,
                        sender: args.sender,
                        limit: typeof args.limit === 'number' ? args.limit : 25,
                    }),
                };
            }
            case 'callmesh_hub_handoff': {
                return this.operator.router.hub.handoff({
                    from: String(args.from),
                    toProvider: args.toProvider,
                    mode: args.mode || 'single-call',
                    targetConversationId: (0, conversation_1.pickIdSpelling)(args.targetConversationId, args.targetSessionId, 'targetConversationId', 'targetSessionId'),
                    cd: args.cd,
                    systemInstruction: args.systemInstruction,
                    operationType: args.operationType,
                    userInput: String(args.userInput),
                    ...(0, inputs_1.argSelection)(args),
                    ...(0, access_1.accessFrom)(args),
                    contextPayload: args.contextPayload,
                    media: Array.isArray(args.media) ? args.media : undefined,
                });
            }
            case 'callmesh_dispatch': {
                return this.operator.router.handler.dispatch(String(args.action), {
                    userInput: String(args.userInput),
                    provider: args.provider,
                    conversationId: (0, conversation_1.conversationIdIn)(args),
                    cd: args.cd,
                    systemInstruction: args.systemInstruction,
                    operationType: args.operationType,
                    ...(0, inputs_1.argSelection)(args),
                    ...(0, access_1.accessFrom)(args),
                    media: Array.isArray(args.media) ? args.media : undefined,
                });
            }
            default: {
                const surface = this.surfaces.find((sf) => sf.mcpTools().some((tool) => tool.name === name));
                if (surface)
                    return surface.callMcpTool(name, args);
                throw new Error(`Unknown MCP tool: ${name}`);
            }
        }
    }
    /**
     * Serves JSON-RPC 2.0 requests from `input` onto `output` strictly in arrival order (FIFO),
     * slicing complete NDJSON or Content-Length frames synchronously across arbitrary chunk boundaries.
     */
    serve(input, output) {
        let rawBuffer = Buffer.alloc(0);
        let defaultMode = 'ndjson';
        let queue = Promise.resolve();
        const writeFrame = (res, mode) => {
            const serialized = JSON.stringify(res);
            if (mode === 'content-length') {
                const byteLength = Buffer.byteLength(serialized, 'utf8');
                output.write(`Content-Length: ${byteLength}\r\n\r\n${serialized}`);
            }
            else {
                output.write(`${serialized}\n`);
            }
        };
        const extractNextFrame = () => {
            while (rawBuffer.length > 0 && (rawBuffer[0] === 0x0d || rawBuffer[0] === 0x0a)) {
                rawBuffer = rawBuffer.subarray(1);
            }
            if (rawBuffer.length === 0)
                return null;
            const probeLen = Math.min(rawBuffer.length, 32);
            const headLower = rawBuffer.subarray(0, probeLen).toString('utf8').toLowerCase();
            if ('content-length:'.startsWith(headLower) && headLower.length < 'content-length:'.length) {
                return null;
            }
            if (headLower.startsWith('content-length:')) {
                defaultMode = 'content-length';
                const headerEnd = rawBuffer.indexOf('\r\n\r\n');
                if (headerEnd === -1)
                    return null;
                const headerText = rawBuffer.subarray(0, headerEnd).toString('utf8');
                const match = headerText.match(/Content-Length:\s*(\d+)/i);
                if (!match) {
                    rawBuffer = rawBuffer.subarray(headerEnd + 4);
                    return extractNextFrame();
                }
                const contentLength = parseInt(match[1], 10);
                const bodyStart = headerEnd + 4;
                if (rawBuffer.length < bodyStart + contentLength) {
                    return null;
                }
                const body = rawBuffer.subarray(bodyStart, bodyStart + contentLength).toString('utf8');
                rawBuffer = rawBuffer.subarray(bodyStart + contentLength);
                return { body, mode: 'content-length' };
            }
            const newlineIdx = rawBuffer.indexOf(0x0a);
            if (newlineIdx === -1)
                return null;
            const lineStr = rawBuffer.subarray(0, newlineIdx).toString('utf8').trim();
            rawBuffer = rawBuffer.subarray(newlineIdx + 1);
            if (lineStr.length === 0)
                return extractNextFrame();
            defaultMode = 'ndjson';
            return { body: lineStr, mode: defaultMode };
        };
        input.on('data', (chunk) => {
            const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk), 'utf8');
            rawBuffer = rawBuffer.length > 0 ? Buffer.concat([rawBuffer, buf]) : buf;
            let frame;
            while ((frame = extractNextFrame()) !== null) {
                const { body, mode } = frame;
                queue = queue
                    .then(async () => {
                    let parsed;
                    try {
                        parsed = JSON.parse(body);
                    }
                    catch (err) {
                        writeFrame({
                            jsonrpc: '2.0',
                            id: null,
                            error: {
                                code: -32700,
                                message: `Parse error: ${err.message}`,
                            },
                        }, mode);
                        return;
                    }
                    const response = await this.handleRequest(parsed);
                    if (response) {
                        writeFrame(response, mode);
                    }
                })
                    .catch(() => undefined);
            }
        });
    }
    /**
     * Starts listening on process.stdin and writing responses on process.stdout.
     */
    startStdio() {
        this.serve(process.stdin, process.stdout);
    }
}
exports.CallmeshMcpServer = CallmeshMcpServer;
//# sourceMappingURL=mcp-server.js.map