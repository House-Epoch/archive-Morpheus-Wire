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
exports.GrokProviderDriver = void 0;
exports.parseGrokStreamLine = parseGrokStreamLine;
exports.extractGrokResponseText = extractGrokResponseText;
exports.parseGrokModels = parseGrokModels;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const access_1 = require("../../process/access");
const crypto = __importStar(require("crypto"));
const binary_locator_1 = require("../../maintenance/binary-locator");
const browser_launcher_1 = require("../../maintenance/browser-launcher");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
/** Every process this driver starts inherits the OS basics and grok's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('grok');
const long_prompt_1 = require("../../process/long-prompt");
const GROK_PATHS_SPEC = {
    provider: 'grok',
    binaryNames: {
        win32: ['grok.exe', 'grok.cmd', 'grok'],
        posix: ['grok'],
    },
    knownPaths: {
        win32: [
            '%USERPROFILE%\\.grok\\bin\\grok.exe',
            '%APPDATA%\\npm\\grok.cmd',
            '%USERPROFILE%\\.local\\bin\\grok.exe',
        ],
        darwin: [
            '~/.grok/bin/grok',
            '/opt/homebrew/bin/grok',
            '/usr/local/bin/grok',
            '~/.local/bin/grok',
        ],
        linux: [
            '~/.grok/bin/grok',
            '/usr/local/bin/grok',
            '/usr/bin/grok',
            '~/.local/bin/grok',
        ],
    },
    versionArgs: ['--version'],
};
function parseGrokStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        const sessionId = obj.session_id || obj.sessionId;
        if (sessionId && typeof sessionId === 'string') {
            events.push({
                provider: 'grok',
                type: 'session_init',
                sessionId,
                raw: obj,
            });
        }
        if (obj.type === 'error' && typeof obj.message === 'string') {
            events.push({
                provider: 'grok',
                type: 'error',
                text: obj.message,
                sessionId,
                raw: obj,
            });
            return events;
        }
        // streaming-json: the answer arrives as {"type":"text","data":"<piece>"}; {"type":"thought"} is reasoning, not answer
        if (obj.type === 'text' && typeof obj.data === 'string') {
            events.push({ provider: 'grok', type: 'text_delta', text: obj.data, sessionId, raw: obj });
            return events;
        }
        if (typeof obj.result === 'string') {
            events.push({
                provider: 'grok',
                type: 'result',
                text: obj.result,
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (typeof obj.text === 'string' || typeof obj.content === 'string') {
            events.push({
                provider: 'grok',
                type: 'message',
                text: (obj.text || obj.content),
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (obj.message?.content && Array.isArray(obj.message.content)) {
            for (const block of obj.message.content) {
                if (block.type === 'text' && typeof block.text === 'string') {
                    events.push({
                        provider: 'grok',
                        type: 'message',
                        text: block.text,
                        sessionId,
                        raw: obj,
                    });
                }
            }
            if (events.length > 0)
                return events;
        }
        events.push({
            provider: 'grok',
            type: 'raw',
            raw: obj,
        });
        return events;
    }
    catch {
        return [
            {
                provider: 'grok',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
function extractGrokResponseText(events, rawStdout, rawStderr = '') {
    const resultEvent = [...events].reverse().find((e) => e.type === 'result' && e.text);
    if (resultEvent?.text)
        return resultEvent.text.trim();
    const messages = events.filter((e) => e.type === 'message' && e.text).map((e) => e.text);
    if (messages.length > 0)
        return messages.join('\n').trim();
    // streamed answer pieces (parsed JSON text events only; unparsed plain lines keep falling through to raw output)
    const pieces = events.filter((e) => e.type === 'text_delta' && typeof e.raw === 'object' && e.text !== undefined);
    if (pieces.length > 0)
        return pieces.map((e) => e.text).join('').trim();
    const errEvent = [...events].reverse().find((e) => e.type === 'error' && e.text);
    if (errEvent?.text)
        return `[Grok Error] ${errEvent.text.trim()}`;
    return (rawStdout || rawStderr).trim();
}
/** Reads the output of `grok models`: the model lines under "Available models:" and the "Default model:" line. */
function parseGrokModels(text) {
    const models = [];
    let defaultId;
    let inList = false;
    for (const rawLine of String(text || '').split(/\r?\n/)) {
        const line = rawLine.trim();
        const dm = line.match(/^default model:\s*(\S+)/i);
        if (dm) {
            defaultId = dm[1];
            continue;
        }
        if (/^available models:?$/i.test(line)) {
            inList = true;
            continue;
        }
        if (!inList)
            continue;
        const m = line.match(/^[*-]\s+(\S+)(.*)$/);
        if (!m)
            continue;
        const model = { id: m[1] };
        if (/\(default\)/i.test(m[2]))
            model.isDefault = true;
        models.push(model);
    }
    if (defaultId) {
        for (const model of models)
            if (model.id === defaultId)
                model.isDefault = true;
    }
    return models;
}
class GrokProviderDriver {
    provider = 'grok';
    displayName = 'Grok CLI';
    confinement = 'folder-only';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('grok');
    supportsEffort = true;
    async listModels(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'grok';
        const res = await runSupervisedSingleProcess({ executable: bin, args: ['models'], timeoutMs: 20_000 });
        if (res.exitCode !== 0) {
            throw new Error(`grok models failed (exit ${res.exitCode}): ${`${res.stdout}\n${res.stderr}`.trim().slice(0, 200)}`);
        }
        const models = parseGrokModels(res.stdout);
        if (models.length === 0)
            throw new Error('grok models printed no models');
        return { provider: 'grok', models, complete: true, source: 'grok models', fetchedAt: new Date().toISOString() };
    }
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(GROK_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(GROK_PATHS_SPEC, customBinaryPath);
    }
    async install(onProgress) {
        onProgress?.('[grok] Installing Grok CLI...');
        if (process.platform === 'win32') {
            const res = await runSupervisedSingleProcess({
                executable: 'powershell.exe',
                args: ['-NoProfile', '-Command', 'irm https://cli.x.ai/install.ps1 | iex'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
        else {
            const res = await runSupervisedSingleProcess({
                executable: 'sh',
                args: ['-c', 'curl -fsSL https://cli.x.ai/install.sh | sh'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'grok';
        onProgress?.('[grok] Running `grok update`...');
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['update'],
            timeoutMs: 120_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const lower = output.toLowerCase();
        const alreadyUpToDate = lower.includes('already') ||
            lower.includes('up to date') ||
            lower.includes('up-to-date') ||
            lower.includes('latest');
        return {
            success: res.exitCode === 0 || alreadyUpToDate,
            alreadyUpToDate,
            output,
        };
    }
    async checkAuth(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'grok';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['models'],
            timeoutMs: 15_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const lower = output.toLowerCase();
        const authenticated = res.exitCode === 0 &&
            !lower.includes('not logged in') &&
            !lower.includes('unauthenticated') &&
            !lower.includes('not authenticated') &&
            !lower.includes('please run `grok login`');
        return { authenticated: false, detail: output, authenticationState: /not logged in|unauthenticated|not authenticated/i.test(output) ? 'unauthenticated' : 'unknown' };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'grok';
        return (0, browser_launcher_1.runScriptedBrowserLogin)({
            provider: 'grok',
            executable: bin,
            args: ['login', '--oauth'],
            openBrowser: options?.openBrowser,
            onAuthPrompt: options?.onAuthPrompt,
            onProgress: options?.onProgress,
        });
    }
    /** How a prompt reaches this CLI: a long prompt goes in a --prompt-file; the system prompt is a --system-prompt-override argument. */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'file', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: true, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const args = ['--output-format', 'streaming-json'];
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--always-approve', '--permission-mode', 'bypassPermissions');
        }
        if (build.model) {
            args.push('-m', build.model);
        }
        if (build.reasoningEffort) {
            args.push('--reasoning-effort', build.reasoningEffort);
        }
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        args.push('--cwd', resolvedCwd);
        if (turn.systemInstruction) {
            args.push('--system-prompt-override', turn.systemInstruction);
        }
        const rulesParts = [];
        if (turn.operation?.operationType) {
            rulesParts.push(`Operation Type: ${turn.operation.operationType}`);
        }
        if (turn.operation?.instructions) {
            rulesParts.push(turn.operation.instructions);
        }
        if (turn.allowedDirs.length > 0) {
            rulesParts.push(`Permitted Local Directories: ${turn.allowedDirs.join(', ')}`);
        }
        if (rulesParts.length > 0) {
            args.push('--rules', rulesParts.join('\n'));
        }
        if (turn.operation?.jsonSchema) {
            args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
        }
        args.push(...(0, isolation_js_1.isolationArgs)('grok', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // a long prompt goes in a temp file (grok --prompt-file) instead of the -p argument
        const staged = (0, long_prompt_1.stageLongPrompt)('grok', turn.userPromptWithMedia, true, { launcherPath: binaryPath });
        args.push(...(staged ? ['--prompt-file', staged.path] : ['-p', turn.userPromptWithMedia]));
        return {
            executable: binaryPath,
            args,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('grok', build),
            cleanup: staged?.cleanup,
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const args = ['--output-format', 'streaming-json'];
        if (turn.turnNumber > 1 && (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId)))
            throw Object.assign(new Error('Exact continuation requires a provider session ID'), { code: 'exact_session_unavailable' });
        if (turn.turnNumber === 1) {
            // Turn 1: Create new session UUID and inject System Instruction + Operation Framing once!
            args.push('-s', providerSessionId);
            if (turn.systemInstruction) {
                args.push('--system-prompt-override', turn.systemInstruction);
            }
            const rulesParts = [];
            if (turn.operation?.operationType) {
                rulesParts.push(`Operation Type: ${turn.operation.operationType}`);
            }
            if (turn.operation?.instructions) {
                rulesParts.push(turn.operation.instructions);
            }
            if (turn.allowedDirs.length > 0) {
                rulesParts.push(`Permitted Local Directories: ${turn.allowedDirs.join(', ')}`);
            }
            if (rulesParts.length > 0) {
                args.push('--rules', rulesParts.join('\n'));
            }
            if (turn.operation?.jsonSchema) {
                args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
            }
        }
        else {
            // Turn 2+: Resume session UUID; system prompt is already bound to session!
            args.push('-r', providerSessionId);
        }
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--always-approve', '--permission-mode', 'bypassPermissions');
        }
        if (build.model) {
            args.push('-m', build.model);
        }
        // sent on every turn, resumed ones included (checked live: `grok -r <id> --reasoning-effort <level>` is accepted)
        if (build.reasoningEffort) {
            args.push('--reasoning-effort', build.reasoningEffort);
        }
        args.push('--cwd', resolvedCwd);
        args.push(...(0, isolation_js_1.isolationArgs)('grok', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        const staged = (0, long_prompt_1.stageLongPrompt)('grok', turn.userPromptWithMedia, true, { launcherPath: binaryPath });
        args.push(...(staged ? ['--prompt-file', staged.path] : ['-p', turn.userPromptWithMedia]));
        return {
            executable: binaryPath,
            args,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('grok', build),
            cleanup: staged?.cleanup,
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'grok';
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
                const parsed = parseGrokStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        sessionId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'grok',
            buildId: build.id,
            mode: 'single-call',
            turnNumber: 1,
            text: extractGrokResponseText(events, procResult.stdout),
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
        return new GrokSessionDriver(this, build);
    }
}
exports.GrokProviderDriver = GrokProviderDriver;
class GrokSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `grok -p <prompt>` process with the prompt as an argument and stdin not connected, so there is no pipe to write a follow-up message to.';
    sessionId;
    provider = 'grok';
    providerSessionId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `grok-session-${crypto.randomUUID()}`;
        this.providerSessionId = crypto.randomUUID();
    }
    getProviderSessionId() {
        return this.providerSessionId;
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
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'grok';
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
                const parsed = parseGrokStreamLine(line);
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
            provider: 'grok',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractGrokResponseText(events, procResult.stdout),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: this.providerSessionId,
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