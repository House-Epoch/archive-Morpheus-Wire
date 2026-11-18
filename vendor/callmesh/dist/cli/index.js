#!/usr/bin/env node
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
exports.parseArgs = parseArgs;
const legacy_name_1 = require("../migration/legacy-name");
const conversation_1 = require("../surface/conversation");
const readline = __importStar(require("readline"));
const router_1 = require("../router");
const claude_1 = require("../providers/claude");
const codex_1 = require("../providers/codex");
const agy_1 = require("../providers/agy");
const grok_1 = require("../providers/grok");
const kimi_1 = require("../providers/kimi");
const muse_1 = require("../providers/muse");
const health_1 = require("../connectors/health");
const bridge_server_1 = require("../server/bridge-server");
const cli_operator_1 = require("../operators/cli-operator");
const session_store_1 = require("../operators/session-store");
const call_receipts_1 = require("../operators/call-receipts");
const mcp_server_1 = require("../operators/mcp-server");
const surface_1 = require("../surface");
const registry_1 = require("../ops/registry");
const inputs_1 = require("../surface/inputs");
function parseArgs(argv) {
    const [command = 'help', ...rest] = argv;
    const flags = {};
    const positionals = [];
    for (let i = 0; i < rest.length; i++) {
        const token = rest[i];
        if (token.startsWith('--')) {
            const key = token.slice(2);
            const next = rest[i + 1];
            if (!next || next.startsWith('--')) {
                flags[key] = true;
            }
            else {
                i++;
                if (flags[key] !== undefined) {
                    const prev = flags[key];
                    flags[key] = Array.isArray(prev) ? [...prev, next] : [String(prev), next];
                }
                else {
                    flags[key] = next;
                }
            }
        }
        else {
            positionals.push(token);
        }
    }
    return { command, flags, positionals };
}
function toStringArray(val) {
    if (!val || typeof val === 'boolean')
        return [];
    return Array.isArray(val) ? val : [val];
}
async function main() {
    const parsed = parseArgs(process.argv.slice(2));
    if (parsed.command === 'doctor' && parsed.flags['read-only'] !== undefined) {
        if (parsed.flags['read-only'] !== true)
            throw new Error('--read-only does not take a value');
        (0, inputs_1.refuseUnknownFlags)(parsed.flags, ['read-only'], 'doctor');
        if (parsed.positionals.length)
            throw new Error('Usage: doctor --read-only [--json]');
        const drivers = [new claude_1.ClaudeProviderDriver(), new codex_1.CodexProviderDriver(), new agy_1.AgyProviderDriver(), new grok_1.GrokProviderDriver(), new kimi_1.KimiProviderDriver(), new muse_1.MuseProviderDriver()];
        const providers = Object.fromEntries(await Promise.all(drivers.map(async (driver) => [driver.provider, await (0, health_1.assessConnector)(driver)])));
        console.log(JSON.stringify({ providers }, null, 2));
        return;
    }
    // a machine that ran the engine under its former name: a setting under the old name is never dropped silently (the process
    // refuses to run before anything starts), and the saved state moves once
    (0, legacy_name_1.refuseOldVariables)();
    try {
        (0, legacy_name_1.migrateLegacyState)();
    }
    catch (err) {
        // two state folders and no way to tell which is current, or a move that did not arrive intact: nothing starts
        process.stderr.write((err instanceof Error ? err.message : String(err)) + String.fromCharCode(10));
        process.exit(1);
    }
    const { command, flags, positionals } = parseArgs(process.argv.slice(2));
    const jsonOutput = Boolean(flags.json);
    // 0. Engine eval (`callmesh eval [--up-to-step N] [--only E8,E14] [--live]`): keyless unless --live
    if (command === 'eval') {
        const { runEvalCommand } = await Promise.resolve().then(() => __importStar(require('../eval/command')));
        process.exitCode = await runEvalCommand(flags);
        return;
    }
    const router = new router_1.CallmeshRouter();
    const operator = new cli_operator_1.ExternalCliOperator(router);
    const providerChoices = `<${router.listProviders().join('|')}>`;
    const surfaces = (0, surface_1.createFeatureSurfaces)(router);
    // 1. MCP Operator Server over stdio (`callmesh mcp`)
    if (command === 'mcp') {
        const mcpServer = new mcp_server_1.CallmeshMcpServer(router, undefined, surfaces);
        mcpServer.startStdio();
        return;
    }
    // 1a. Feature surfaces (`callmesh job|room|extension ...`)
    const surface = surfaces.find((sf) => sf.cliCommands().includes(command));
    if (surface) {
        await surface.handleCli({
            command,
            positionals,
            flags,
            json: jsonOutput,
            print: (value) => console.log(jsonOutput || typeof value !== 'string' ? JSON.stringify(value, null, 2) : value),
        });
        return;
    }
    // 1b. Responsive provider status (`callmesh status [--json]`)
    if (command === 'status') {
        const st = await router.statusAll();
        // --live: prove sign-in with a real one-word call (install/auth commands can lie)
        if (flags.live) {
            await Promise.all(Object.entries(st).map(async ([id, s]) => {
                if (s.state !== 'connected')
                    return;
                try {
                    const r = await operator.runSingleCall({ provider: id, userInput: 'Reply with exactly: OK' });
                    const all = `${r.text}\n${r.rawStderr || ''}`.toLowerCase();
                    if (!/\bok\b/.test(r.text.toLowerCase()) || /not signed in|not logged in|no model configured|\/login|unauthenticated|not authenticated/.test(all)) {
                        s.state = 'needs_auth';
                        s.detail = (r.text || r.rawStderr || '').slice(0, 300);
                    }
                }
                catch (e) {
                    s.state = 'needs_auth';
                    s.detail = String(e?.message || e).slice(0, 300);
                }
            }));
        }
        if (jsonOutput) {
            console.log(JSON.stringify({ providers: st }, null, 2));
            return;
        }
        const label = { not_installed: 'INSTALL', needs_auth: 'AUTHORIZE', connected: 'CONNECTED' };
        for (const [id, s] of Object.entries(st))
            console.log(`[${id.toUpperCase()}] ${s.state} -> button: ${label[s.state]}${s.version ? '  (' + s.version + ')' : ''}`);
        return;
    }
    // 2. Doctor / Discovery (`callmesh doctor [--json]`)
    if (command === 'doctor' || command === 'discover') {
        const results = await router.discoverAll();
        if (jsonOutput) {
            console.log(JSON.stringify({ providers: results }, null, 2));
            return;
        }
        console.log('=== callmesh Cross-Platform Provider Discovery ===\n');
        for (const [id, info] of Object.entries(results)) {
            const status = info.installed ? 'INSTALLED' : 'MISSING';
            console.log(`[${id.toUpperCase()}] ${status}`);
            if (info.installed) {
                console.log(`  Binary Path : ${info.binaryPath}`);
                console.log(`  Detected Via: ${info.detectedVia}`);
                console.log(`  Version     : ${info.version || 'N/A'}`);
            }
            else {
                console.log(`  Searched    : ${info.searchedPaths.join(', ')}`);
            }
            console.log('');
        }
        return;
    }
    // 3. Automatic Maintenance (`callmesh maintain [provider] [--login] [--json]`)
    if (command === 'maintain') {
        const targetProvider = (positionals[0] || flags.provider);
        const autoLogin = Boolean(flags.login);
        const autoUpdate = flags['no-update'] ? false : true;
        const autoInstall = flags['no-install'] ? false : true;
        const providers = targetProvider
            ? [targetProvider]
            : router.listProviders();
        const reports = {};
        if (!jsonOutput) {
            console.log(`=== callmesh Automatic Maintenance (${providers.join(', ')}) ===\n`);
        }
        for (const provider of providers) {
            const report = await router.ensureReady(provider, {
                autoInstall,
                autoUpdate,
                autoLogin,
                onProgress: jsonOutput ? undefined : (msg) => console.log(`  ${msg}`),
            });
            reports[provider] = report;
            if (!jsonOutput) {
                console.log(`[${provider.toUpperCase()}] Ready: ${report.ready}`);
                console.log(`  Installed        : ${report.installed} (${report.binaryPath || 'N/A'})`);
                console.log(`  Version          : ${report.versionBefore || 'N/A'} -> ${report.versionAfter || 'N/A'}`);
                console.log(`  Update Attempted : ${report.updateAttempted} (Already Up-to-Date: ${report.alreadyUpToDate})`);
                console.log(`  Authenticated    : ${report.authenticated}`);
                if (report.error) {
                    console.log(`  Error            : ${report.error}`);
                }
                console.log('');
            }
        }
        if (jsonOutput) {
            console.log(JSON.stringify({ reports }, null, 2));
        }
        return;
    }
    // 4. Scripted Browser Login (`callmesh login <provider> [--json]`)
    if (command === 'login') {
        const provider = (positionals[0] || flags.provider);
        if (!provider) {
            console.error('Usage: callmesh login ' + providerChoices + ' [--json]');
            process.exit(1);
        }
        if (!jsonOutput) {
            console.log(`Starting browser login confirmation for ${provider}...`);
        }
        const res = await router.loginProvider(provider, {
            openBrowser: true,
            onAuthPrompt: jsonOutput
                ? undefined
                : (info) => {
                    if (info.url)
                        console.log(`Verification URL: ${info.url}`);
                    if (info.deviceCode)
                        console.log(`Device Code     : ${info.deviceCode}`);
                },
            onProgress: jsonOutput ? undefined : (msg) => console.log(msg),
        });
        if (jsonOutput) {
            console.log(JSON.stringify(res, null, 2));
        }
        else {
            console.log(`Login Result: ${res.success ? 'CONFIRMED' : 'FAILED'}`);
            if (res.output)
                console.log(res.output);
        }
        return;
    }
    // 5. External CLI Operator: Single-Off Call (`callmesh call --provider <p> --prompt "<text>" [--media <path>] [--json]`)
    if (command === 'call' || command === 'run') {
        (0, inputs_1.refuseUnknownFlags)(flags, ['provider', 'prompt', 'prompt-file', 'system', 'operation', 'instructions', 'model', 'weight', 'family', 'effort', 'native-effort', 'media', 'cd', 'cwd', 'create-cd', 'create-cwd', 'idempotency-key', 'operation-id', ...inputs_1.ACCESS_FLAGS], command);
        const provider = (flags.provider || 'claude');
        const prompt = (0, inputs_1.flagTextOrFile)(flags, 'prompt', 'prompt-file') || positionals.join(' ');
        if (!prompt) {
            console.error('Usage: callmesh call --provider ' + providerChoices + ' (--prompt "<text>" | --prompt-file <path>) [--system "<sys>"] [--operation "<type>"] [--instructions "<rules>"] ' + inputs_1.SELECTION_USAGE + ' ' + inputs_1.ACCESS_USAGE + ' [--media <path>] [--json]');
            process.exit(1);
        }
        const targetCd = typeof flags.cd === 'string'
            ? flags.cd
            : typeof flags.cwd === 'string'
                ? flags.cwd
                : undefined;
        const result = await operator.runSingleCall({
            provider,
            userInput: prompt,
            systemInstruction: typeof flags.system === 'string' ? flags.system : undefined,
            operationType: typeof flags.operation === 'string' ? flags.operation : undefined,
            operationInstructions: typeof flags.instructions === 'string' ? flags.instructions : undefined,
            ...(0, inputs_1.flagSelection)(flags),
            toolless: false,
            ...(0, inputs_1.flagAccess)(flags),
            cd: targetCd,
            cwd: targetCd,
            createCwdIfMissing: Boolean(flags['create-cd'] || flags['create-cwd']),
            media: toStringArray(flags.media),
            idempotencyKey: (0, call_receipts_1.readIdempotencyKey)(flags['idempotency-key'], flags['operation-id']),
        });
        if (jsonOutput) {
            console.log(JSON.stringify(result, null, 2));
        }
        else {
            console.log(result.text);
        }
        return;
    }
    // 6. External CLI Operator: retained conversations for terminal agents (`callmesh conversation <open|send|list|history|close>`).
    // `session` is the old spelling of the same command: accepted, routed here, and answered in both words.
    if (command === 'conversation' || command === 'session') {
        const legacy = command === 'session';
        const show = (value) => console.log(JSON.stringify((0, conversation_1.conversationOut)((0, inputs_1.hideEnvValues)(value), legacy), null, 2));
        const subcommand = positionals[0] || 'list';
        if (subcommand === 'open') {
            (0, inputs_1.refuseUnknownFlags)(flags, ['provider', 'system', 'operation', 'instructions', 'model', 'weight', 'family', 'effort', 'native-effort', 'cd', 'cwd', 'create-cd', 'create-cwd', 'prompt', 'prompt-file', 'media', ...inputs_1.ACCESS_FLAGS], `${command} open`);
            const provider = (flags.provider || 'claude');
            const targetCd = typeof flags.cd === 'string'
                ? flags.cd
                : typeof flags.cwd === 'string'
                    ? flags.cwd
                    : undefined;
            const opened = await operator.openSession({
                provider,
                systemInstruction: typeof flags.system === 'string' ? flags.system : undefined,
                operationType: typeof flags.operation === 'string' ? flags.operation : undefined,
                operationInstructions: typeof flags.instructions === 'string' ? flags.instructions : undefined,
                ...(0, inputs_1.flagSelection)(flags),
                ...(0, inputs_1.flagAccess)(flags),
                cd: targetCd,
                cwd: targetCd,
                createCwdIfMissing: Boolean(flags['create-cd'] || flags['create-cwd']),
                initialPrompt: (0, inputs_1.flagTextOrFile)(flags, 'prompt', 'prompt-file'),
                media: toStringArray(flags.media),
            });
            if (jsonOutput) {
                show(opened);
            }
            else {
                console.log(`Conversation ID     : ${opened.sessionId}`);
                console.log(`Provider           : ${opened.provider}`);
                console.log(`Working Directory  : ${opened.cwd}`);
                console.log(`Provider session id: ${opened.providerSessionId || 'N/A'}`);
                console.log(`Completed Turns    : ${opened.turnCount}`);
                if (opened.firstTurnResult) {
                    console.log(`\n[Turn 1 Response]\n${opened.firstTurnResult.text}`);
                }
            }
            return;
        }
        if (subcommand === 'send') {
            const sessionId = (0, conversation_1.pickFlagId)(flags.id, flags.conversation, flags.session) || positionals[1];
            const prompt = (0, inputs_1.flagTextOrFile)(flags, 'prompt', 'prompt-file') || positionals.slice(2).join(' ');
            if (!sessionId || !prompt) {
                console.error('Usage: callmesh conversation send --id <conversationId> (--prompt "<text>" | --prompt-file <path>) [--cd <dir>] [--media <path>] [--json]');
                process.exit(1);
            }
            const overrideCd = typeof flags.cd === 'string'
                ? flags.cd
                : typeof flags.cwd === 'string'
                    ? flags.cwd
                    : undefined;
            const turnRes = await operator.sendSessionTurn({
                sessionId,
                userInput: prompt,
                cd: overrideCd,
                media: toStringArray(flags.media),
            });
            if (jsonOutput) {
                show(turnRes);
            }
            else {
                console.log(turnRes.result.text);
            }
            return;
        }
        if (subcommand === 'list') {
            const { sessions, damaged } = operator.listSessionsWithDamaged(Boolean(flags.all));
            if (jsonOutput) {
                // the answer keeps its shape for a healthy store: `damaged` appears only when a record could not be listed
                show(damaged.length ? { sessions, damaged } : { sessions });
            }
            else {
                if (sessions.length === 0)
                    console.log('No active conversations.');
                for (const s of sessions) {
                    console.log(`${s.sessionId} | provider=${s.provider} | turns=${s.history.length} | closed=${s.closed} | updated=${s.updatedAt}`);
                }
                // a record that could not be listed is shown, with its file and why, never left out
                for (const d of damaged)
                    console.log(`${d.file} | ${d.state === 'damaged' ? 'DAMAGED' : 'UNREADABLE'} | ${d.reason}`);
            }
            return;
        }
        if (subcommand === 'history') {
            const sessionId = (0, conversation_1.pickFlagId)(flags.id, flags.conversation, flags.session) || positionals[1];
            if (!sessionId) {
                console.error('Usage: callmesh conversation history --id <conversationId> [--json]');
                process.exit(1);
            }
            const data = operator.getSessionData(sessionId);
            if (!data) {
                console.error(`Conversation '${sessionId}' not found.`);
                process.exit(1);
            }
            if (jsonOutput) {
                show(data);
            }
            else {
                console.log(`Conversation ${data.sessionId} (${data.provider}) — ${data.history.length} turn(s)`);
                for (const t of data.history) {
                    console.log(`\n--- Turn ${t.turnNumber} (${t.timestamp}) ---`);
                    console.log(`User: ${t.userInput}`);
                    console.log(`Agent: ${t.result.text}`);
                }
            }
            return;
        }
        if (subcommand === 'close') {
            const sessionId = (0, conversation_1.pickFlagId)(flags.id, flags.conversation, flags.session) || positionals[1];
            if (!sessionId) {
                console.error('Usage: callmesh conversation close --id <conversationId> [--json]');
                process.exit(1);
            }
            const res = await operator.closeSession(sessionId);
            if (jsonOutput) {
                show(res);
            }
            else {
                console.log(`Conversation ${res.sessionId} closed: ${res.closed}`);
            }
            return;
        }
    }
    // 6b. Multi-Agent Communication Hub (`callmesh hub <publish|read|handoff>`)
    if (command === 'hub') {
        const subcommand = positionals[0] || 'read';
        if (subcommand === 'publish') {
            const sender = flags.sender || 'cli-agent';
            const text = flags.text || flags.prompt || positionals.slice(1).join(' ');
            if (!text) {
                console.error('Usage: callmesh hub publish --sender <name> --text "<message>" [--channel <ch>] [--recipient <to>] [--json]');
                process.exit(1);
            }
            const msg = router.hub.publish({
                channel: typeof flags.channel === 'string' ? flags.channel : 'general',
                sender,
                recipient: typeof flags.recipient === 'string' ? flags.recipient : undefined,
                text,
                media: toStringArray(flags.media),
            });
            console.log(JSON.stringify(msg, null, 2));
            return;
        }
        if (subcommand === 'read') {
            const messages = router.hub.read({
                channel: typeof flags.channel === 'string' ? flags.channel : undefined,
                recipient: typeof flags.recipient === 'string' ? flags.recipient : undefined,
                sender: typeof flags.sender === 'string' ? flags.sender : undefined,
                limit: typeof flags.limit === 'string' ? Number(flags.limit) : 25,
            });
            console.log(JSON.stringify({ messages }, null, 2));
            return;
        }
        if (subcommand === 'handoff') {
            const from = flags.from || 'cli-agent';
            const toProvider = (flags.to || flags.provider || 'claude');
            const userInput = flags.prompt || positionals.slice(1).join(' ');
            if (!userInput) {
                console.error('Usage: callmesh hub handoff --from <agent> --to ' + providerChoices + ' --prompt "<task>" [--context "<ctx>"] [--cd <dir>] [--json]');
                process.exit(1);
            }
            const res = await router.hub.handoff({
                from,
                toProvider,
                mode: flags.conversational ? 'conversational' : 'single-call',
                targetConversationId: (0, conversation_1.pickIdSpelling)(typeof flags.conversation === 'string' ? flags.conversation : undefined, typeof flags.session === 'string' ? flags.session : undefined, 'targetConversationId', 'targetSessionId'),
                cd: typeof flags.cd === 'string' ? flags.cd : typeof flags.cwd === 'string' ? flags.cwd : undefined,
                systemInstruction: typeof flags.system === 'string' ? flags.system : undefined,
                operationType: typeof flags.operation === 'string' ? flags.operation : undefined,
                userInput,
                ...(0, inputs_1.flagSelection)(flags),
                contextPayload: typeof flags.context === 'string' ? flags.context : undefined,
                media: toStringArray(flags.media),
            });
            if (jsonOutput) {
                console.log(JSON.stringify(res, null, 2));
            }
            else {
                console.log(res.result.text);
            }
            return;
        }
    }
    // 6c. Programmable Handler Dispatch (`callmesh dispatch --action <name> --prompt "<text>"`)
    if (command === 'dispatch') {
        const action = flags.action || positionals[0];
        const userInput = flags.prompt || positionals.slice(1).join(' ');
        if (!action || !userInput) {
            console.error('Usage: callmesh dispatch --action <actionName> --prompt "<text>" [--provider <p>] [--cd <dir>] [--json]');
            process.exit(1);
        }
        const dispatched = await router.handler.dispatch(action, {
            userInput,
            provider: typeof flags.provider === 'string' ? flags.provider : undefined,
            conversationId: (0, conversation_1.pickIdSpelling)(typeof flags.conversation === 'string' ? flags.conversation : undefined, typeof flags.session === 'string' ? flags.session : undefined, 'conversationId', 'sessionId'),
            cd: typeof flags.cd === 'string' ? flags.cd : typeof flags.cwd === 'string' ? flags.cwd : undefined,
            systemInstruction: typeof flags.system === 'string' ? flags.system : undefined,
            operationType: typeof flags.operation === 'string' ? flags.operation : undefined,
            ...(0, inputs_1.flagSelection)(flags),
            media: toStringArray(flags.media),
        });
        console.log(JSON.stringify(dispatched, null, 2));
        return;
    }
    // 7. Interactive Terminal Chat Harness (`callmesh chat`)
    if (command === 'chat') {
        const provider = (flags.provider || 'claude');
        const build = {
            id: `cli-chat-${provider}`,
            provider,
            mode: 'conversational',
            systemInstruction: typeof flags.system === 'string' ? flags.system : undefined,
            operation: typeof flags.operation === 'string'
                ? { operationType: flags.operation }
                : undefined,
            model: typeof flags.model === 'string' ? flags.model : undefined,
            toolless: flags.toolless === true || flags.toolless === 'true',
            isolated: flags.isolated === 'false' ? false : undefined,
            autoGrantPermissions: true,
        };
        const session = await router.openSession(build);
        console.log(`Opened conversation (${session.sessionId}) with ${provider}.`);
        console.log(`System Instruction will be sent ONCE on Turn 1. Type '/exit' to close.\n`);
        const rl = readline.createInterface({
            input: process.stdin,
            output: process.stdout,
        });
        const askTurn = () => {
            rl.question(`[Turn ${session.getTurnCount() + 1}] You > `, async (line) => {
                const trimmed = line.trim();
                if (trimmed === '/exit' || trimmed === '/quit') {
                    await session.close();
                    rl.close();
                    return;
                }
                if (!trimmed) {
                    askTurn();
                    return;
                }
                try {
                    const res = await session.send({ userInput: trimmed });
                    console.log(`\n[${provider}] > ${res.text}\n`);
                }
                catch (err) {
                    console.error(`Error: ${err.message}`);
                }
                askTurn();
            });
        };
        askTurn();
        return;
    }
    // 8. Local HTTP Bridge Server (`callmesh serve [--port 4317]`)
    if (command === 'serve') {
        const port = typeof flags.port === 'string' ? Number(flags.port) : 4317;
        const host = typeof flags.host === 'string' ? flags.host : undefined;
        const server = new bridge_server_1.CallmeshBridgeServer({ port, host, router, surfaces });
        const info = await server.start();
        console.log(`callmesh local bridge daemon listening at ${info.url}`);
        return;
    }
    console.log(`callmesh — Agnostic Callmesh router, External CLI Operator & MCP Server

New here? Start with the operating guide: callmesh guide   (the same guide is the MCP tool callmesh_guide and GET /guide on the HTTP bridge)

Discovery & Maintenance:
  callmesh doctor [--json]                                         Auto-detect ${router.listProviders().join(', ')}
  callmesh maintain [provider] [--login] [--json]                  Auto-install, update, and verify auth
  callmesh login <provider> [--json]                               Launch scripted browser login confirmation

External CLI Operator (for Terminal Agents & Automation):
  callmesh call --provider <p> (--prompt "<text>" | --prompt-file <path>) ${inputs_1.SELECTION_USAGE} [--media <path>] [--system "<sys>"] [--idempotency-key <key>] ${inputs_1.ACCESS_USAGE} [--json]
  callmesh conversation open --provider <p> ${inputs_1.SELECTION_USAGE} [--system "<sys>"] [--operation "<type>"] [--prompt "<turn1>" | --prompt-file <path>] ${inputs_1.ACCESS_USAGE} [--json]
  callmesh conversation send --id <conversationId> (--prompt "<text>" | --prompt-file <path>) [--media <path>] [--json]
  callmesh conversation list [--all] [--json]
  callmesh conversation history --id <conversationId> [--json]
  callmesh conversation close --id <conversationId> [--json]

MCP Operator (for MCP-Compatible Agents):
  callmesh mcp                                                     Run as a Model Context Protocol (MCP) server over stdio

${surfaces.map((sf) => sf.cliHelp().trimEnd()).join('\n\n')}

Engine Eval:
  callmesh eval [--up-to-step <1-8>] [--only E8,E14] [--runs n] [--json]   Keyless cases, one line each; exit 1 on a failure
  callmesh eval --live                                             E10, the live case (real agent CLIs)

Interactive & Local Daemon:
  callmesh chat --provider <p> [--system "<sys>"]                  Interactive rolling terminal chat
  CALLMESH_API_KEY=<secret> callmesh serve [--port 4317] [--host <address>]   Start the local Route hub (a key is required beyond this machine)
`);
}
if (require.main === module) {
    main().catch((err) => {
        // a conversation store error carries a code the caller can act on: with --json it is one JSON object on stderr
        if (err instanceof session_store_1.ConversationStoreError) {
            console.error(process.argv.includes('--json')
                ? JSON.stringify({ error: { code: err.code, message: err.message, ...(err.details ? { details: err.details } : {}) } })
                : `callmesh: ${err.message} [${err.code}]`);
            process.exit(1);
        }
        // a plain message for the person or agent at the terminal; the stack only when asked for
        const code = err?.code;
        console.error(process.env.CALLMESH_DEBUG ? err : `callmesh: ${err instanceof Error ? err.message : String(err)}${(err instanceof registry_1.OperationError || code === 'unsupported_confinement' || code === 'idempotency_conflict') && typeof code === 'string' ? ` [${code}]` : ''}`);
        process.exit(1);
    });
}
//# sourceMappingURL=index.js.map