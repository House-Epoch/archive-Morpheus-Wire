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
exports.MuseProviderDriver = void 0;
exports.parseMuseStreamLine = parseMuseStreamLine;
exports.extractMuseResponseText = extractMuseResponseText;
exports.findMuseSessionId = findMuseSessionId;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const access_1 = require("../../process/access");
const crypto = __importStar(require("crypto"));
const binary_locator_1 = require("../../maintenance/binary-locator");
const browser_launcher_1 = require("../../maintenance/browser-launcher");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
/** Every process this driver starts inherits the OS basics and muse's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('muse');
const long_prompt_1 = require("../../process/long-prompt");
const MUSE_PATHS_SPEC = {
    provider: 'muse',
    binaryNames: {
        win32: ['muse.cmd', 'muse.exe', 'muse'],
        posix: ['muse'],
    },
    knownPaths: {
        win32: [
            '%LOCALAPPDATA%\\Programs\\muse\\muse.cmd',
            '%LOCALAPPDATA%\\Programs\\muse\\muse.exe',
            '%USERPROFILE%\\.local\\bin\\muse.exe',
            '%APPDATA%\\npm\\muse.cmd',
        ],
        darwin: [
            '~/.local/bin/muse',
            '/opt/homebrew/bin/muse',
            '/usr/local/bin/muse',
        ],
        linux: [
            '~/.local/bin/muse',
            '/usr/local/bin/muse',
            '/usr/bin/muse',
        ],
    },
    versionArgs: ['--version'],
};
function parseMuseStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        // Muse exec --json emits MSP records: the session id rides on `stream` of every session record.
        const sessionId = obj.stream?.kind === 'session' && typeof obj.stream?.id === 'string'
            ? obj.stream.id
            : obj.session_id || obj.sessionId;
        const payloadType = typeof obj.payload_type === 'string' ? obj.payload_type : '';
        const payload = obj.payload ?? {};
        if (sessionId && obj.sequence === 1 && obj.stream?.kind === 'session') {
            events.push({
                provider: 'muse',
                type: 'session_init',
                sessionId,
                raw: obj,
            });
        }
        if (payloadType === 'run.terminal.completed' && typeof payload.text === 'string') {
            events.push({
                provider: 'muse',
                type: 'result',
                text: payload.text,
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (payloadType.startsWith('run.terminal.') &&
            typeof payload.terminal === 'string' &&
            payload.terminal !== 'completed') {
            events.push({
                provider: 'muse',
                type: 'error',
                text: typeof payload.reason === 'string' && payload.reason
                    ? payload.reason
                    : typeof payload.text === 'string' && payload.text
                        ? payload.text
                        : `muse run ${payload.terminal}`,
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (payloadType === 'run.output.delta' && typeof payload.text === 'string') {
            events.push({
                provider: 'muse',
                type: 'text_delta',
                text: payload.text,
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (payloadType.includes('error')) {
            events.push({
                provider: 'muse',
                type: 'error',
                text: typeof payload.message === 'string' ? payload.message : typeof payload.text === 'string' ? payload.text : payloadType,
                sessionId,
                raw: obj,
            });
            return events;
        }
        events.push({
            provider: 'muse',
            type: 'raw',
            sessionId,
            raw: obj,
        });
        return events;
    }
    catch {
        return [
            {
                provider: 'muse',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
function extractMuseResponseText(events, rawStdout, rawStderr = '') {
    const resultEvent = [...events].reverse().find((e) => e.type === 'result' && e.text);
    if (resultEvent?.text)
        return resultEvent.text.trim();
    // Streamed deltas with an object raw are JSON output pieces; non-JSON lines fall through as plain text below.
    const jsonDeltas = events
        .filter((e) => e.type === 'text_delta' && e.text && typeof e.raw === 'object' && e.raw !== null)
        .map((e) => e.text);
    if (jsonDeltas.length > 0)
        return jsonDeltas.join('').trim();
    const messages = events.filter((e) => e.type === 'message' && e.text).map((e) => e.text);
    if (messages.length > 0)
        return messages.join('\n').trim();
    const errorEvent = [...events].reverse().find((e) => e.type === 'error' && e.text);
    if (errorEvent?.text)
        return `[Muse Error] ${errorEvent.text.trim()}`;
    // Muse writes diagnostics to stderr on every run, so stderr is only an error surface when stdout has no records.
    const plainStdout = rawStdout.trim();
    if (plainStdout && !plainStdout.startsWith('{'))
        return plainStdout;
    if (plainStdout)
        return '';
    if (rawStderr.trim()) {
        return `[Muse Error] ${rawStderr.trim()}`;
    }
    return '';
}
function findMuseSessionId(text) {
    for (const line of text.split(/\r?\n/)) {
        for (const ev of parseMuseStreamLine(line)) {
            if (ev.sessionId)
                return ev.sessionId;
        }
    }
    return undefined;
}
class MuseProviderDriver {
    provider = 'muse';
    displayName = 'Muse CLI';
    confinement = 'os-sandbox';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('muse');
    supportsEffort = true;
    // Muse has no per-call MCP loading flag on `exec` (survey in SURVEY.md), so MCP stays unadvertised.
    mcpCapable = false;
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(MUSE_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(MUSE_PATHS_SPEC, customBinaryPath);
    }
    async install(onProgress) {
        onProgress?.('[muse] Muse has no verified scripted installer; reporting manual install.');
        const discovery = await this.discover();
        if (discovery.installed) {
            return { success: true, output: `Muse is already installed at ${discovery.binaryPath} (${discovery.version || 'version unknown'}).` };
        }
        return {
            success: false,
            output: 'No install command is set for Muse CLI on this OS (no verified installer in the survey). Install Muse by hand, then re-run discover.',
        };
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'muse';
        onProgress?.('[muse] Muse updates itself through its launcher; checking the installed version...');
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['--version'],
            timeoutMs: 30_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        return {
            success: res.exitCode === 0,
            alreadyUpToDate: res.exitCode === 0,
            output: `${output}\n[muse] No update subcommand: the launcher version-pins and self-updates the binary on launch.`.trim(),
        };
    }
    async checkAuth(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'muse';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['usage', '--json'],
            timeoutMs: 15_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const lower = output.toLowerCase();
        try {
            const firstJsonLine = res.stdout.split(/\r?\n/).find((l) => l.trim().startsWith('{'));
            if (firstJsonLine) {
                const usage = JSON.parse(firstJsonLine);
                if (usage && typeof usage === 'object' && 'allowance' in usage) {
                    return { authenticated: res.exitCode === 0 && usage.allowance != null, authenticationState: res.exitCode === 0 && usage.allowance != null ? 'authenticated' : 'unknown', credentialMode: 'subscription', entitlementState: usage.allowance != null ? 'available' : 'unknown', detail: output };
                }
            }
        }
        catch {
            // fall through to the text test
        }
        return { authenticated: false, authenticationState: /not logged in|not signed in|unauthenticated|please log in/i.test(output) ? 'unauthenticated' : 'unknown', entitlementState: 'unknown', detail: `${output}\n[muse] Authentication is unknown without a recognized allowance`.trim() };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'muse';
        return (0, browser_launcher_1.runScriptedBrowserLogin)({
            provider: 'muse',
            executable: bin,
            args: ['login'],
            openBrowser: options?.openBrowser,
            onAuthPrompt: options?.onAuthPrompt,
            onProgress: options?.onProgress,
        });
    }
    commonExecArgs(build, turn, cwd) {
        const args = ['exec', '--json', '--workspace', cwd];
        if (build.model) {
            args.push('--model', build.model);
        }
        if (build.reasoningEffort) {
            args.push('--reasoning-effort', build.reasoningEffort);
        }
        // A headless call cannot answer approval prompts; auto-grant maps to disabling them for this run only.
        // The OS sandbox stays on and the workspace stays untrusted (its skills/rules are not loaded).
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--disable-approval');
        }
        if (build.sandboxPolicy === 'read-only') {
            args.push('--disable-write', '--disable-shell', '--disable-web-tools');
        }
        for (const media of turn.mediaFiles) {
            if (media.kind === 'image') {
                args.push('--image', media.absolutePath);
            }
        }
        args.push(...(0, isolation_js_1.isolationArgs)('muse', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        return args;
    }
    /** How a prompt reaches this CLI: a long prompt goes in a --prompt-file. */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'file', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: false, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const cwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const args = this.commonExecArgs(build, turn, cwd);
        // Muse has no system-prompt flag on exec, so the one-off call carries the full envelope as its prompt.
        // A long prompt goes in a temp file (muse exec --prompt-file) instead of the argument.
        const staged = (0, long_prompt_1.stageLongPrompt)('muse', turn.fullPromptEnvelope, true, { launcherPath: binaryPath });
        args.push(...(staged ? ['--prompt-file', staged.path] : [turn.fullPromptEnvelope]));
        return {
            executable: binaryPath,
            args,
            cwd,
            env: (0, isolation_js_1.isolationEnv)('muse', build),
            cleanup: staged?.cleanup,
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        if (turn.turnNumber > 1 && (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId)))
            throw Object.assign(new Error('Exact continuation requires a provider session ID'), { code: 'exact_session_unavailable' });
        const cwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const args = this.commonExecArgs(build, turn, cwd);
        // Turn 1 lets Muse issue the session id (read back from the JSON records); later turns continue that
        // session by passing it to a fresh `exec` with --session-id (verified against `muse exec --help`).
        if (turn.turnNumber > 1 && providerSessionId) {
            args.push('--session-id', providerSessionId);
        }
        const promptForTurn = turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia;
        const staged = (0, long_prompt_1.stageLongPrompt)('muse', promptForTurn, true, { launcherPath: binaryPath });
        args.push(...(staged ? ['--prompt-file', staged.path] : [promptForTurn]));
        return {
            executable: binaryPath,
            args,
            cwd,
            env: (0, isolation_js_1.isolationEnv)('muse', build),
            cleanup: staged?.cleanup,
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'muse';
        const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
        const events = [];
        let sessionId;
        const procResult = await runSupervisedSingleProcess({
            executable: cmd.executable,
            args: cmd.args,
            cwd: cmd.cwd,
            env: cmd.env,
            stdinText: cmd.stdinText,
            cleanup: cmd.cleanup,
            timeoutMs: build.timeoutMs,
            signal: input.signal,
            onSpawn: input.onProcessStart,
            onStdout: input.onStdoutChunk,
            onStderr: input.onStderrChunk,
            onLine: (line) => {
                const parsed = parseMuseStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        sessionId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'muse',
            buildId: build.id,
            model: build.model,
            reasoningEffort: build.reasoningEffort,
            mode: 'single-call',
            turnNumber: 1,
            text: extractMuseResponseText(events, procResult.stdout, procResult.stderr),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: sessionId,
            exitCode: procResult.exitCode,
            durationMs: procResult.durationMs,
            processKilled: procResult.killedCleanly,
            mediaFiles: turn.mediaFiles,
            grantedDirs: turn.allowedDirs,
            commandSpec: {
                executable: cmd.executable,
                args: cmd.args,
                cwd: cmd.cwd,
            },
        };
    }
    createSession(build) {
        return new MuseSessionDriver(this, build);
    }
}
exports.MuseProviderDriver = MuseProviderDriver;
class MuseSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `muse exec --json <prompt>` process with the prompt as the last argument and stdin not connected, so there is no pipe to write a follow-up message to.';
    sessionId;
    provider = 'muse';
    providerSessionId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `muse-session-${crypto.randomUUID()}`;
        this.providerSessionId = ''; // issued by Muse on Turn 1
    }
    getProviderSessionId() {
        return this.providerSessionId || undefined;
    }
    getTurnCount() {
        return this.turnCount;
    }
    hydrateState(providerSessionId, turnCount) {
        this.providerSessionId = providerSessionId;
        this.turnCount = turnCount;
    }
    isClosed() {
        return this.closed;
    }
    async sendTurn(turn, input) {
        if (this.closed) {
            throw new Error(`Conversational session ${this.sessionId} is already closed.`);
        }
        const discovery = await (0, marker_1.discoverForExecution)(this.driver, this.build);
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'muse';
        const cmd = this.driver.buildConversationalTurnCommand(binaryPath, this.build, turn, this.providerSessionId);
        const events = [];
        const procResult = await runSupervisedSingleProcess({
            executable: cmd.executable,
            args: cmd.args,
            cwd: cmd.cwd,
            env: cmd.env,
            stdinText: cmd.stdinText,
            cleanup: cmd.cleanup,
            timeoutMs: this.build.timeoutMs,
            signal: input.signal,
            onSpawn: input.onProcessStart,
            onStdout: input.onStdoutChunk,
            onStderr: input.onStderrChunk,
            onLine: (line) => {
                const parsed = parseMuseStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId) {
                        this.providerSessionId = ev.sessionId;
                    }
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        this.turnCount++;
        return {
            provider: 'muse',
            buildId: this.build.id,
            model: this.build.model,
            reasoningEffort: this.build.reasoningEffort,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractMuseResponseText(events, procResult.stdout, procResult.stderr),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: this.providerSessionId || undefined,
            exitCode: procResult.exitCode,
            durationMs: procResult.durationMs,
            processKilled: false,
            mediaFiles: turn.mediaFiles,
            grantedDirs: turn.allowedDirs,
            commandSpec: {
                executable: cmd.executable,
                args: cmd.args,
                cwd: cmd.cwd,
            },
        };
    }
    async close() {
        this.closed = true;
    }
}
//# sourceMappingURL=index.js.map