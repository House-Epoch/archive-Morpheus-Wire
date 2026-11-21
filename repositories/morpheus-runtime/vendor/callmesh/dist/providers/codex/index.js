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
exports.CodexProviderDriver = void 0;
exports.parseCodexStreamLine = parseCodexStreamLine;
exports.codexCatalogSupports = codexCatalogSupports;
exports.extractCodexResponseText = extractCodexResponseText;
exports.parseCodexModels = parseCodexModels;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const access_1 = require("../../process/access");
const crypto = __importStar(require("crypto"));
const long_prompt_1 = require("../../process/long-prompt");
const binary_locator_1 = require("../../maintenance/binary-locator");
const browser_launcher_1 = require("../../maintenance/browser-launcher");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
/** Every process this driver starts inherits the OS basics and codex's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('codex');
const CODEX_PATHS_SPEC = {
    provider: 'codex',
    binaryNames: {
        win32: ['codex.ps1', 'codex.cmd', 'codex.exe', 'codex'],
        posix: ['codex'],
    },
    knownPaths: {
        win32: [
            '%APPDATA%\\npm\\codex.ps1',
            '%APPDATA%\\npm\\codex.cmd',
            '%USERPROFILE%\\.local\\bin\\codex.exe',
            '%LOCALAPPDATA%\\pnpm\\codex.cmd',
            '%USERPROFILE%\\.cargo\\bin\\codex.exe',
        ],
        darwin: [
            '/opt/homebrew/bin/codex',
            '/usr/local/bin/codex',
            '~/.local/bin/codex',
            '~/.npm-global/bin/codex',
        ],
        linux: [
            '/usr/local/bin/codex',
            '~/.local/bin/codex',
            '/usr/bin/codex',
            '~/.npm-global/bin/codex',
        ],
    },
    versionArgs: ['--version'],
};
function parseCodexStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        if (obj.type === 'thread.started' && typeof obj.thread_id === 'string') {
            events.push({
                provider: 'codex',
                type: 'session_init',
                sessionId: obj.thread_id,
                raw: obj,
            });
            return events;
        }
        if (obj.session_id && typeof obj.session_id === 'string') {
            events.push({
                provider: 'codex',
                type: 'session_init',
                sessionId: obj.session_id,
                raw: obj,
            });
        }
        // Codex JSONL item.completed with agent_message
        if ((obj.type === 'item.completed' || obj.type === 'message') &&
            obj.item &&
            (obj.item.type === 'agent_message' || obj.item.role === 'assistant')) {
            const text = typeof obj.item.text === 'string'
                ? obj.item.text
                : Array.isArray(obj.item.content)
                    ? obj.item.content.map((c) => c.text || '').join('')
                    : undefined;
            if (text) {
                events.push({
                    provider: 'codex',
                    type: 'message',
                    text,
                    raw: obj,
                });
                return events;
            }
        }
        if (typeof obj.text === 'string') {
            events.push({
                provider: 'codex',
                type: 'message',
                text: obj.text,
                raw: obj,
            });
            return events;
        }
        const itemType = typeof obj.item?.type === 'string' ? obj.item.type : '';
        if (/command|tool|function|search|browser|computer|mcp/i.test(itemType) || /tool|command|function/i.test(String(obj.type || ''))) {
            events.push({ provider: 'codex', type: 'tool_use', raw: obj });
            return events;
        }
        events.push({
            provider: 'codex',
            type: 'raw',
            raw: obj,
        });
        return events;
    }
    catch {
        return [
            {
                provider: 'codex',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
function codexCatalogSupports(catalog, model, effort) {
    if (!catalog || typeof catalog !== 'object' || !Array.isArray(catalog.models))
        return false;
    const entry = catalog.models.find(item => item.slug === model);
    return Boolean(entry && Array.isArray(entry.supported_reasoning_levels) &&
        entry.supported_reasoning_levels.some(level => Boolean(level && typeof level === 'object' && level.effort === effort)));
}
async function verifyCodexCapability(binaryPath, model, effort) {
    const catalogResult = await runSupervisedSingleProcess({ executable: binaryPath, args: ['debug', 'models'], timeoutMs: 15000 });
    if (catalogResult.exitCode !== 0)
        throw new Error('Codex model catalog could not be verified; requested model/effort blocked');
    let catalog;
    try {
        catalog = JSON.parse(catalogResult.stdout);
    }
    catch {
        throw new Error('Codex model catalog could not be parsed; requested model/effort blocked');
    }
    // a model the catalog lists without its own level list is not contradicted by it: the level came from the selection data (src/selection/profiles.ts)
    const entry = Array.isArray(catalog?.models) ? catalog.models.find(item => item.slug === model) : undefined;
    if (entry && !Array.isArray(entry.supported_reasoning_levels))
        return;
    if (!codexCatalogSupports(catalog, model, effort))
        throw new Error(`Codex model/effort capability is unverified: ${model}/${effort}`);
}
function extractCodexResponseText(events, rawStdout) {
    const messages = events.filter((e) => e.type === 'message' && e.text).map((e) => e.text);
    if (messages.length > 0) {
        return messages[messages.length - 1].trim();
    }
    return rawStdout.trim();
}
/** Reads the parsed JSON of `codex debug models`: slug is the id, display_name the name, supported_reasoning_levels the efforts. */
function parseCodexModels(catalog) {
    if (!catalog || typeof catalog !== 'object')
        return [];
    const list = catalog.models;
    if (!Array.isArray(list))
        return [];
    const models = [];
    for (const item of list) {
        if (!item || typeof item !== 'object')
            continue;
        const entry = item;
        if (typeof entry.slug !== 'string' || !entry.slug)
            continue;
        const model = { id: entry.slug };
        if (typeof entry.display_name === 'string' && entry.display_name)
            model.name = entry.display_name;
        if (Array.isArray(entry.supported_reasoning_levels)) {
            const efforts = entry.supported_reasoning_levels
                .map((level) => (level && typeof level === 'object' ? level.effort : undefined))
                .filter((effort) => typeof effort === 'string' && effort !== '');
            if (efforts.length > 0)
                model.efforts = efforts;
        }
        models.push(model);
    }
    return models;
}
function codexSandboxAndApprovalArgs(build) {
    if (build.toolless) {
        return { topLevel: [], execLevel: [] };
    }
    // R8: a tools-on build with no declared policy is confined to its own folder (workspace-write). The bypass flag
    // is emitted only for an explicitly declared full-host policy, which a room grants only within a token's limit.
    const policy = build.sandboxPolicy ?? 'workspace-write';
    if (policy === 'workspace-write' || policy === 'read-only') {
        return {
            topLevel: ['-a', 'never', '--sandbox', policy],
            execLevel: (0, access_1.bypassAllowed)(build) ? ['--dangerously-bypass-hook-trust'] : [],
        };
    }
    if (policy === 'danger-full-access' && (0, access_1.bypassAllowed)(build)) {
        return {
            topLevel: [],
            execLevel: ['--dangerously-bypass-approvals-and-sandbox', '--dangerously-bypass-hook-trust'],
        };
    }
    return { topLevel: [], execLevel: [] };
}
class CodexProviderDriver {
    provider = 'codex';
    displayName = 'OpenAI Codex CLI';
    confinement = 'os-sandbox';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('codex');
    supportsEffort = true;
    async listModels(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'codex';
        const res = await runSupervisedSingleProcess({ executable: bin, args: ['debug', 'models'], timeoutMs: 20_000 });
        if (res.exitCode !== 0) {
            throw new Error(`codex debug models failed (exit ${res.exitCode}): ${`${res.stdout}\n${res.stderr}`.trim().slice(0, 200)}`);
        }
        let catalog;
        try {
            catalog = JSON.parse(res.stdout);
        }
        catch {
            throw new Error('codex debug models printed something that is not JSON');
        }
        const models = parseCodexModels(catalog);
        if (models.length === 0)
            throw new Error('codex debug models listed no models');
        return { provider: 'codex', models, complete: true, source: 'codex debug models', fetchedAt: new Date().toISOString() };
    }
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(CODEX_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(CODEX_PATHS_SPEC, customBinaryPath);
    }
    async inspectCapability(model, effort) {
        const discovery = await this.discover();
        const binaryPath = discovery.binaryPath || null;
        if (!binaryPath)
            return { binaryPath: null, version: null, supported: false, modelCount: 0, modelSlugs: [], supportedEfforts: [] };
        const [versionResult, catalogResult] = await Promise.all([
            runSupervisedSingleProcess({ executable: binaryPath, args: ['--version'], timeoutMs: 10000 }),
            runSupervisedSingleProcess({ executable: binaryPath, args: ['debug', 'models'], timeoutMs: 15000 }),
        ]);
        let catalog;
        try {
            catalog = JSON.parse(catalogResult.stdout);
        }
        catch {
            throw new Error('Codex model catalog could not be parsed');
        }
        const models = Array.isArray(catalog.models) ? catalog.models : [];
        const matching = models.find(item => item.slug === model);
        return {
            binaryPath, version: versionResult.exitCode === 0 ? versionResult.stdout.trim() : null,
            supported: catalogResult.exitCode === 0 && codexCatalogSupports(catalog, model, effort),
            modelCount: models.length, modelSlugs: models.map(item => String(item.slug || '')),
            supportedEfforts: Array.isArray(matching?.supported_reasoning_levels)
                ? matching.supported_reasoning_levels.map(item => String(item.effort || '')) : [],
        };
    }
    async install(onProgress) {
        onProgress?.('[codex] Installing @openai/codex via npm...');
        const npmBin = process.platform === 'win32' ? 'npm.cmd' : 'npm';
        const res = await runSupervisedSingleProcess({
            executable: npmBin,
            args: ['install', '-g', '@openai/codex@latest'],
            timeoutMs: 180_000,
        });
        return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'codex';
        onProgress?.('[codex] Running `codex update`...');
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
        const bin = binaryPath || (await this.discover()).binaryPath || 'codex';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['login', 'status'],
            timeoutMs: 15_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const lower = output.toLowerCase();
        const authenticated = res.exitCode === 0 && /logged in/.test(lower) &&
            !lower.includes('not logged in') &&
            !lower.includes('logged out');
        return { authenticated, detail: output, authenticationState: authenticated ? 'authenticated' : /not logged in|logged out/i.test(output) ? 'unauthenticated' : 'unknown' };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'codex';
        return (0, browser_launcher_1.runScriptedBrowserLogin)({
            provider: 'codex',
            executable: bin,
            args: ['login'],
            openBrowser: options?.openBrowser,
            onAuthPrompt: options?.onAuthPrompt,
            onProgress: options?.onProgress,
        });
    }
    /** How a prompt reaches this CLI: the prompt goes over stdin. */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'stdin', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: false, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const policy = codexSandboxAndApprovalArgs(build);
        const args = [...policy.topLevel, 'exec', '--ephemeral', '--json', '--skip-git-repo-check', ...policy.execLevel];
        if (build.model) {
            args.push('-m', build.model);
        }
        if (build.reasoningEffort) {
            if (!build.model)
                throw new Error('Reasoning effort requires an explicit Codex model');
            args.push('--strict-config', '-c', `model_reasoning_effort=\"${build.reasoningEffort}\"`);
        }
        args.push('-C', resolvedCwd);
        // Grant directory access for all attached media & workspace directories
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        // Attach image file paths directly via Codex's native `-i` flag
        for (const media of turn.mediaFiles) {
            if (media.kind === 'image') {
                args.push('-i', media.absolutePath);
            }
        }
        args.push(...(0, isolation_js_1.isolationArgs)('codex', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // Pass `-` so Codex reads the full composed prompt from stdin without shell escaping issues
        args.push('-');
        return {
            executable: binaryPath,
            args,
            stdinText: turn.fullPromptEnvelope,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('codex', build),
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const policy = codexSandboxAndApprovalArgs(build);
        if (turn.turnNumber === 1) {
            // Turn 1: Start a persistent Codex session (non-ephemeral) with System Instruction + Operation + Turn 1 Input
            const args = [...policy.topLevel, 'exec', '--json', '--skip-git-repo-check', ...policy.execLevel];
            if (build.model) {
                args.push('-m', build.model);
            }
            if (build.reasoningEffort) {
                if (!build.model)
                    throw new Error('Reasoning effort requires an explicit Codex model');
                args.push('--strict-config', '-c', `model_reasoning_effort=\"${build.reasoningEffort}\"`);
            }
            args.push('-C', resolvedCwd);
            for (const dir of turn.allowedDirs) {
                args.push('--add-dir', dir);
            }
            for (const media of turn.mediaFiles) {
                if (media.kind === 'image') {
                    args.push('-i', media.absolutePath);
                }
            }
            args.push(...(0, isolation_js_1.isolationArgs)('codex', build));
            if (build.extraArgs?.length) {
                args.push(...build.extraArgs);
            }
            args.push('-');
            return {
                executable: binaryPath,
                args,
                stdinText: turn.fullPromptEnvelope,
                cwd: resolvedCwd,
                env: (0, isolation_js_1.isolationEnv)('codex', build),
            };
        }
        // Turn 2+: Resume the existing Codex thread and send ONLY the new User Input + Media Paths
        const args = [...policy.topLevel, 'exec', 'resume'];
        if (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId))
            throw Object.assign(new Error('Codex resume requires an exact provider session ID'), { code: 'exact_session_unavailable' });
        args.push(providerSessionId);
        args.push('--json', '--skip-git-repo-check', ...policy.execLevel);
        if (build.model) {
            args.push('-m', build.model);
        }
        if (build.reasoningEffort) {
            if (!build.model)
                throw new Error('Reasoning effort requires an explicit Codex model');
            args.push('--strict-config', '-c', `model_reasoning_effort=\"${build.reasoningEffort}\"`);
        }
        for (const media of turn.mediaFiles) {
            if (media.kind === 'image') {
                args.push('-i', media.absolutePath);
            }
        }
        args.push(...(0, isolation_js_1.isolationArgs)('codex', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        args.push('-');
        return {
            executable: binaryPath,
            args,
            stdinText: turn.userPromptWithMedia,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('codex', build),
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'codex';
        if (build.reasoningEffort) {
            if (!build.model)
                throw new Error('Reasoning effort requires an explicit Codex model');
            await verifyCodexCapability(binaryPath, build.model, build.reasoningEffort);
        }
        const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
        const events = [];
        let threadId;
        const procResult = await runSupervisedSingleProcess({
            executable: cmd.executable,
            args: cmd.args,
            cwd: cmd.cwd,
            env: cmd.env,
            stdinText: cmd.stdinText,
            timeoutMs: build.timeoutMs,
            signal: input.signal,
            onSpawn: input.onProcessStart,
            onInputSubmitted: input.onInputSubmitted,
            onStdout: input.onStdoutChunk,
            onStderr: input.onStderrChunk,
            onLine: (line) => {
                const parsed = parseCodexStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        threadId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'codex',
            buildId: build.id,
            model: build.model,
            reasoningEffort: build.reasoningEffort,
            mode: 'single-call',
            turnNumber: 1,
            text: extractCodexResponseText(events, procResult.stdout),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: threadId,
            processId: procResult.pid,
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
        return new CodexSessionDriver(this, build);
    }
}
exports.CodexProviderDriver = CodexProviderDriver;
class CodexSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `codex exec` / `codex exec resume` process that reads the whole prompt from stdin up to end-of-input (the `-` argument), so stdin is closed before the turn starts working and nothing more can be written to it.';
    sessionId;
    provider = 'codex';
    providerThreadId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `codex-session-${crypto.randomUUID()}`;
        this.providerThreadId = `pending-${crypto.randomUUID()}`;
    }
    getProviderSessionId() {
        return this.providerThreadId;
    }
    getTurnCount() {
        return this.turnCount;
    }
    hydrateState(providerSessionId, turnCount) {
        this.providerThreadId = providerSessionId;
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
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'codex';
        if (this.build.reasoningEffort) {
            if (!this.build.model)
                throw new Error('Reasoning effort requires an explicit Codex model');
            await verifyCodexCapability(binaryPath, this.build.model, this.build.reasoningEffort);
        }
        const cmd = this.driver.buildConversationalTurnCommand(binaryPath, this.build, turn, this.providerThreadId);
        const events = [];
        const procResult = await runSupervisedSingleProcess({
            executable: cmd.executable,
            args: cmd.args,
            cwd: cmd.cwd,
            env: cmd.env,
            stdinText: cmd.stdinText,
            timeoutMs: this.build.timeoutMs,
            signal: input.signal,
            onSpawn: input.onProcessStart,
            onStdout: input.onStdoutChunk,
            onStderr: input.onStderrChunk,
            onLine: (line) => {
                const parsed = parseCodexStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId) {
                        this.providerThreadId = ev.sessionId;
                    }
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        this.turnCount++;
        return {
            provider: 'codex',
            buildId: this.build.id,
            model: this.build.model,
            reasoningEffort: this.build.reasoningEffort,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractCodexResponseText(events, procResult.stdout),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: this.providerThreadId,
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