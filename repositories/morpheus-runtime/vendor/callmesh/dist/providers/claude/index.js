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
exports.ClaudeProviderDriver = void 0;
exports.parseClaudeStreamLine = parseClaudeStreamLine;
exports.isBareClosingText = isBareClosingText;
exports.extractClaudeResponseText = extractClaudeResponseText;
exports.parseClaudeModelAliases = parseClaudeModelAliases;
exports.claudeUserMessageLine = claudeUserMessageLine;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const access_1 = require("../../process/access");
const crypto = __importStar(require("crypto"));
const long_prompt_1 = require("../../process/long-prompt");
const binary_locator_1 = require("../../maintenance/binary-locator");
const browser_launcher_1 = require("../../maintenance/browser-launcher");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
const stop_contract_1 = require("../../process/stop-contract");
/** Every process this driver starts inherits the OS basics and claude's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('claude');
const CLAUDE_PATHS_SPEC = {
    provider: 'claude',
    binaryNames: {
        win32: ['claude.exe', 'claude.cmd', 'claude'],
        posix: ['claude'],
    },
    knownPaths: {
        win32: [
            '%USERPROFILE%\\.local\\bin\\claude.exe',
            '%USERPROFILE%\\.claude\\local\\claude.exe',
            '%APPDATA%\\npm\\claude.cmd',
            '%LOCALAPPDATA%\\Programs\\claude\\claude.exe',
        ],
        darwin: [
            '~/.local/bin/claude',
            '/opt/homebrew/bin/claude',
            '/usr/local/bin/claude',
            '~/.claude/local/claude',
        ],
        linux: [
            '~/.local/bin/claude',
            '/usr/local/bin/claude',
            '/usr/bin/claude',
            '~/.claude/local/claude',
        ],
    },
    versionArgs: ['--version'],
};
function parseClaudeStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        if (obj.type === 'system') {
            if (obj.session_id && typeof obj.session_id === 'string' && obj.subtype === 'init') {
                events.push({
                    provider: 'claude',
                    type: 'session_init',
                    sessionId: obj.session_id,
                    raw: { type: 'system', subtype: 'init', session_id: obj.session_id },
                });
            }
            return events;
        }
        if (obj.session_id && typeof obj.session_id === 'string') {
            events.push({
                provider: 'claude',
                type: 'session_init',
                sessionId: obj.session_id,
                raw: { session_id: obj.session_id },
            });
        }
        if (obj.type === 'assistant' && obj.message?.content && Array.isArray(obj.message.content)) {
            for (const block of obj.message.content) {
                if (block.type === 'text' && typeof block.text === 'string') {
                    events.push({
                        provider: 'claude',
                        type: 'message',
                        text: block.text,
                        sessionId: obj.session_id,
                        raw: obj,
                    });
                }
                else if (block.type === 'tool_use') {
                    events.push({
                        provider: 'claude',
                        type: 'tool_use',
                        text: block.name,
                        sessionId: obj.session_id,
                        raw: block,
                    });
                }
            }
            return events;
        }
        if (obj.type === 'result' && typeof obj.result === 'string') {
            events.push({
                provider: 'claude',
                type: 'result',
                text: obj.result,
                sessionId: obj.session_id,
                raw: obj,
            });
            return events;
        }
        if (events.length === 0) {
            events.push({
                provider: 'claude',
                type: 'raw',
                raw: obj,
            });
        }
        return events;
    }
    catch {
        return [
            {
                provider: 'claude',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
/**
 * A text block that says nothing by itself: a bare pass, or a one-word closing line such as the acknowledgement a
 * model writes after a hook round ("Done.", "Acknowledged."). On its own it is the turn's answer; after real text it
 * is only the sign-off.
 */
function isBareClosingText(text) {
    return /^(pass|done|ok|okay|acknowledged|noted|understood)[.!]?$/i.test(text.trim());
}
/**
 * The text of one Claude turn.
 *
 * The stream's `result` event carries only the turn's LAST assistant message. A turn can hold several (text, a tool
 * call, more text; or the answer, then a hook round that ends in a bare "PASS"), so the last one alone can lose the
 * answer. The turn's text is therefore every text block the assistant wrote in the turn, in order; closing blocks
 * that say nothing (see isBareClosingText) are dropped when real text came before them. A turn whose only text is a
 * bare "PASS" still reads "PASS".
 *
 * The `result` event is used as it is when the turn failed (`is_error`), when a JSON schema shaped the answer
 * (`structured`: the caller parses the final message), and when the stream holds no assistant text at all.
 */
function extractClaudeResponseText(events, rawStdout, opts = {}) {
    const resultEvent = [...events].reverse().find((e) => e.type === 'result' && e.text);
    const resultText = resultEvent?.text?.trim() || '';
    const resultFailed = resultEvent?.raw?.is_error === true;
    if (resultText && (opts.structured || resultFailed))
        return resultText;
    // the assistant's own text blocks; a subagent's messages (parent_tool_use_id set) are not the turn's answer
    const parts = events
        .filter((e) => e.type === 'message' && e.text && !e.raw?.parent_tool_use_id)
        .map((e) => e.text.trim())
        .filter(Boolean);
    if (parts.length > 0) {
        let end = parts.length;
        while (end > 1 && isBareClosingText(parts[end - 1]))
            end--;
        // every block is a bare closing line: the last one is the answer (a turn that only says PASS is a pass)
        if (isBareClosingText(parts[end - 1]))
            return parts[parts.length - 1];
        return parts.slice(0, end).join('\n\n');
    }
    if (resultText)
        return resultText;
    return rawStdout.trim();
}
/**
 * Reads the quoted aliases (for example 'fable', 'opus', 'sonnet') out of the `--model <model>` entry of `claude --help`.
 * The entry may wrap over several lines; it ends at the next option line.
 */
function parseClaudeModelAliases(helpText) {
    const lines = String(helpText || '').split(/\r?\n/);
    const start = lines.findIndex((l) => /^\s*(?:-\w,\s*)?--model(?:[\s=<]|$)/.test(l));
    if (start < 0)
        return [];
    const entry = [lines[start]];
    for (let i = start + 1; i < lines.length; i++) {
        const t = lines[i].trim();
        if (!t || t.startsWith('-'))
            break;
        entry.push(lines[i]);
    }
    const text = entry.join(' ').replace(/\s+/g, ' ');
    const seen = new Set();
    const models = [];
    for (const m of text.matchAll(/'([A-Za-z0-9][A-Za-z0-9._-]*)'/g)) {
        if (seen.has(m[1]))
            continue;
        seen.add(m[1]);
        models.push({ id: m[1] });
    }
    return models;
}
class ClaudeProviderDriver {
    provider = 'claude';
    displayName = 'Claude Code CLI';
    confinement = 'folder-only';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('claude');
    supportsEffort = true;
    async listModels(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'claude';
        const res = await runSupervisedSingleProcess({ executable: bin, args: ['--help'], timeoutMs: 20_000 });
        if (res.exitCode !== 0) {
            throw new Error(`claude --help failed (exit ${res.exitCode}): ${`${res.stdout}\n${res.stderr}`.trim().slice(0, 200)}`);
        }
        const models = parseClaudeModelAliases(res.stdout);
        if (models.length === 0)
            throw new Error('claude --help names no model aliases');
        return {
            provider: 'claude',
            models,
            complete: false,
            source: 'claude --help',
            fetchedAt: new Date().toISOString(),
            note: "Claude Code has no list command; these are the aliases its help names, and it also accepts a model's full name.",
        };
    }
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(CLAUDE_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(CLAUDE_PATHS_SPEC, customBinaryPath);
    }
    async install(onProgress) {
        onProgress?.('[claude] Installing Claude Code CLI...');
        if (process.platform === 'win32') {
            const res = await runSupervisedSingleProcess({
                executable: 'powershell.exe',
                args: ['-NoProfile', '-Command', 'irm https://claude.ai/install.ps1 | iex'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
        else {
            const res = await runSupervisedSingleProcess({
                executable: 'sh',
                args: ['-c', 'curl -fsSL https://claude.ai/install.sh | bash'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'claude';
        onProgress?.('[claude] Running `claude update`...');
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
            lower.includes('latest version');
        return {
            success: res.exitCode === 0 || alreadyUpToDate,
            alreadyUpToDate,
            output,
        };
    }
    async checkAuth(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'claude';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['auth', 'status'],
            timeoutMs: 30_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        let authenticated = false;
        try {
            const parsed = JSON.parse(res.stdout.trim());
            authenticated = parsed.loggedIn === true;
        }
        catch {
            const lower = output.toLowerCase();
            authenticated = res.exitCode === 0 && /logged in/.test(lower) && !/not logged in|unauthenticated/.test(lower);
        }
        return { authenticated, detail: output, authenticationState: authenticated ? 'authenticated' : /not logged in|unauthenticated/i.test(output) ? 'unauthenticated' : 'unknown' };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'claude';
        return (0, browser_launcher_1.runScriptedBrowserLogin)({
            provider: 'claude',
            executable: bin,
            args: ['auth', 'login'],
            openBrowser: options?.openBrowser,
            onAuthPrompt: options?.onAuthPrompt,
            onProgress: options?.onProgress,
        });
    }
    /** How a prompt reaches this CLI: the prompt goes over stdin; the system prompt is a --system-prompt argument. */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'stdin', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: true, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const args = [
            '-p',
            '--no-session-persistence',
            '--output-format',
            'stream-json',
            '--verbose',
        ];
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--dangerously-skip-permissions', '--permission-mode', 'bypassPermissions');
        }
        if (build.model) {
            args.push('--model', build.model);
        }
        if (build.reasoningEffort) {
            args.push('--effort', build.reasoningEffort);
        }
        if (turn.combinedSystemBlock) {
            args.push('--system-prompt', turn.combinedSystemBlock);
        }
        if (turn.operation?.jsonSchema) {
            args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('claude', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        return {
            executable: binaryPath,
            args,
            stdinText: turn.userPromptWithMedia,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('claude', build),
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        const args = ['-p', '--output-format', 'stream-json', '--verbose'];
        if (turn.turnNumber > 1 && (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId)))
            throw Object.assign(new Error('Exact continuation requires a provider session ID'), { code: 'exact_session_unavailable' });
        if (turn.turnNumber === 1) {
            // Turn 1: Initialize the session UUID and snapshot the system prompt once!
            args.push('--session-id', providerSessionId);
            args.push('--system-prompt-snapshot', 'on');
            if (turn.combinedSystemBlock) {
                args.push('--system-prompt', turn.combinedSystemBlock);
            }
            if (turn.operation?.jsonSchema) {
                args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
            }
        }
        else {
            // Turn 2+: Resume the open session by ID; system prompt is already snapshotted!
            args.push('--resume', providerSessionId);
        }
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--dangerously-skip-permissions', '--permission-mode', 'bypassPermissions');
        }
        if (build.model) {
            args.push('--model', build.model);
        }
        // sent on every turn, resumed ones included: `claude -p --resume <id> --effort <level>` is accepted
        if (build.reasoningEffort) {
            args.push('--effort', build.reasoningEffort);
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('claude', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        const resolvedCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        return {
            executable: binaryPath,
            args,
            stdinText: turn.userPromptWithMedia,
            cwd: resolvedCwd,
            env: (0, isolation_js_1.isolationEnv)('claude', build),
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'claude';
        const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
        const events = [];
        let detectedSessionId;
        const procResult = await runSupervisedSingleProcess({
            executable: cmd.executable,
            args: cmd.args,
            cwd: cmd.cwd,
            env: cmd.env,
            stdinText: cmd.stdinText,
            timeoutMs: build.timeoutMs,
            signal: input.signal,
            onSpawn: input.onProcessStart,
            onStdout: input.onStdoutChunk,
            onStderr: input.onStderrChunk,
            onLine: (line) => {
                const parsed = parseClaudeStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        detectedSessionId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'claude',
            buildId: build.id,
            mode: 'single-call',
            turnNumber: 1,
            text: extractClaudeResponseText(events, procResult.stdout, { structured: Boolean(turn.operation?.jsonSchema) }),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: detectedSessionId,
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
        if (build.providerOptions?.persistentStdio === true) {
            return new ClaudePersistentStdioSessionDriver(this, build);
        }
        return new ClaudeSessionDriver(this, build);
    }
}
exports.ClaudeProviderDriver = ClaudeProviderDriver;
class ClaudeSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `claude -p --output-format stream-json` process that gets the prompt as plain text on stdin, and stdin is closed straight after, so nothing more can be written to it. Open the session with providerOptions.persistentStdio = true to get the live `--input-format stream-json` pipe, which does take a steer.';
    sessionId;
    provider = 'claude';
    providerSessionId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `claude-session-${crypto.randomUUID()}`;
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
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'claude';
        const cmd = this.driver.buildConversationalTurnCommand(binaryPath, this.build, turn, this.providerSessionId);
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
                const parsed = parseClaudeStreamLine(line);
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
            provider: 'claude',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractClaudeResponseText(events, procResult.stdout, { structured: Boolean(turn.operation?.jsonSchema) }),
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
/** One stream-json input line carrying a user message, as `claude --input-format stream-json` reads it from stdin. */
function claudeUserMessageLine(text) {
    return JSON.stringify({
        type: 'user',
        message: { role: 'user', content: [{ type: 'text', text }] },
    });
}
/**
 * Persistent Open Terminal Pipe driver using Claude's `--input-format stream-json --output-format stream-json`.
 * Spawns the terminal once on Turn 1 (with `--system-prompt` set once) and streams subsequent user turns over stdin.
 */
class ClaudePersistentStdioSessionDriver {
    driver;
    build;
    supportsMidRunInput = true;
    midRunInputReason = 'The session is one live `claude -p --input-format stream-json --output-format stream-json` process whose stdin stays open; Claude Code reads a further user message line from it while a turn runs.';
    /** True from the moment a turn starts until it settles */
    turnInFlight = false;
    /** True once the running turn's own prompt has been written, so a steer can never overtake it */
    turnPromptWritten = false;
    pendingSteers = [];
    sessionId;
    provider = 'claude';
    providerSessionId;
    turnCount = 0;
    closed = false;
    persistentProc;
    startupArgs = [];
    binaryPath = 'claude';
    /**
     * True once Claude holds this conversation under `providerSessionId` (a turn has run, or the session was restored
     * from disk with turns behind it). A new live process then resumes it instead of creating it again.
     */
    conversationStarted = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `claude-live-${crypto.randomUUID()}`;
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
        // a restored session with turns behind it lives on in a new live process: it is resumed, not created again
        if (turnCount > 0)
            this.conversationStarted = true;
    }
    isClosed() {
        return this.closed;
    }
    async sendTurn(turn, input) {
        if (this.closed) {
            throw new Error(`Conversational session ${this.sessionId} is closed.`);
        }
        this.turnInFlight = true;
        this.turnPromptWritten = false;
        this.pendingSteers = [];
        try {
            return await this.runTurn(turn, input);
        }
        finally {
            this.turnInFlight = false;
            this.turnPromptWritten = false;
            this.pendingSteers = [];
        }
    }
    /**
     * Writes a follow-up user message into the running turn's live process (one stream-json line on stdin).
     * A steer that arrives before the turn's own prompt is written is held and written right after it.
     */
    writeMidRunInput(text) {
        if (this.closed || !this.turnInFlight) {
            throw new Error(`Conversational session ${this.sessionId} has no running turn to write to.`);
        }
        if (!this.turnPromptWritten) {
            this.pendingSteers.push(text);
            return;
        }
        if (!this.persistentProc || !this.persistentProc.isAlive()) {
            throw new Error(`The live Claude process of session ${this.sessionId} is not running.`);
        }
        this.persistentProc.writeLine(claudeUserMessageLine(text));
    }
    async runTurn(turn, input) {
        const startTime = Date.now();
        const cwd = this.build.cwd || process.cwd();
        if (!this.persistentProc || !this.persistentProc.isAlive()) {
            const discovery = await (0, marker_1.discoverForExecution)(this.driver, this.build);
            this.binaryPath = discovery.binaryPath || this.build.binaryPath || 'claude';
            const args = [
                '-p',
                '--input-format',
                'stream-json',
                '--output-format',
                'stream-json',
                '--verbose',
            ];
            if (this.conversationStarted) {
                // The conversation already exists (restored from disk, or its earlier live process was stopped): resume it.
                // Creating it again under the same id is refused by Claude.
                args.push('--resume', this.providerSessionId);
            }
            else {
                args.push('--session-id', this.providerSessionId, '--system-prompt-snapshot', 'on');
            }
            if ((0, access_1.bypassAllowed)(this.build)) {
                args.push('--dangerously-skip-permissions');
            }
            if (this.build.model) {
                args.push('--model', this.build.model);
            }
            if (this.build.reasoningEffort) {
                args.push('--effort', this.build.reasoningEffort);
            }
            if (turn.combinedSystemBlock) {
                args.push('--system-prompt', turn.combinedSystemBlock);
            }
            for (const dir of turn.allowedDirs) {
                args.push('--add-dir', dir);
            }
            args.push(...(0, isolation_js_1.isolationArgs)('claude', this.build));
            if (this.build.extraArgs?.length) {
                args.push(...this.build.extraArgs);
            }
            this.startupArgs = args;
            this.persistentProc = new process_supervisor_1.PersistentStdioProcess(this.binaryPath, args, cwd, (0, isolation_js_1.isolationEnv)('claude', this.build), {
                inheritEnv: this.driver.inheritEnv,
                stopGraceMs: this.build.stopGraceMs,
            });
            this.persistentProc.start();
        }
        const events = [];
        let rawStdout = '';
        let rawStderr = '';
        const proc = this.persistentProc;
        // One report per turn: the pid of the live process, new or reused from an earlier turn
        const livePid = proc.getPid();
        if (livePid)
            input.onProcessStart?.(livePid);
        await new Promise((resolve, reject) => {
            let timeout;
            let offLine = () => undefined;
            let offErr = () => undefined;
            let offExit = () => undefined;
            const detach = () => {
                if (timeout)
                    clearTimeout(timeout);
                input.signal?.removeEventListener('abort', onAbort);
                offLine();
                offErr();
                offExit();
            };
            const forget = () => {
                if (this.persistentProc === proc)
                    this.persistentProc = undefined;
            };
            // Stopping a turn on the live pipe means ending the process, by the one stop contract (stdin closed, grace
            // period, tree kill, one `stopped` event). The turn fails only after the process has exited; the next turn
            // starts a fresh process that picks the conversation up again.
            const stopAndFail = (call, error) => {
                detach();
                forget();
                void proc.stop(call).then(() => reject(error));
            };
            const onAbort = () => stopAndFail((0, stop_contract_1.stopCallFor)(input.signal, undefined, this.build.stopGraceMs), new Error('CLI process aborted via AbortSignal'));
            // Same rule as a one-shot turn: a time limit applies only when the build sets one
            if (this.build.timeoutMs && this.build.timeoutMs > 0) {
                timeout = setTimeout(() => stopAndFail((0, stop_contract_1.stopCallFor)(input.signal, 'timeout', this.build.stopGraceMs), new Error(`Claude persistent turn timed out`)), this.build.timeoutMs);
            }
            offLine = proc.onLine((line) => {
                rawStdout += `${line}\n`;
                input.onStdoutChunk?.(`${line}\n`);
                const parsed = parseClaudeStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId) {
                        this.providerSessionId = ev.sessionId;
                        this.conversationStarted = true;
                    }
                    events.push(ev);
                    input.onEvent?.(ev);
                    if (ev.type === 'result') {
                        detach();
                        resolve();
                    }
                }
            });
            offErr = proc.onStderr((chunk) => {
                rawStderr += chunk;
                input.onStderrChunk?.(chunk);
            });
            // A process that ends without answering (crash, sign-in failure, session closed mid-turn) fails the turn now
            offExit = proc.onExit(() => {
                detach();
                forget();
                const outputFailure = proc.getOutputFailure();
                if (outputFailure) {
                    reject(outputFailure);
                    return;
                }
                const detail = rawStderr.trim().slice(-500);
                reject(new Error(`Claude live process ended before the turn finished${detail ? `: ${detail}` : ''}`));
            });
            if (input.signal?.aborted) {
                onAbort();
                return;
            }
            input.signal?.addEventListener('abort', onAbort, { once: true });
            const payload = JSON.stringify({
                type: 'user',
                message: {
                    role: 'user',
                    content: turn.userPromptWithMedia,
                },
            });
            proc.writeLine(payload);
            this.turnPromptWritten = true;
            for (const steer of this.pendingSteers.splice(0)) {
                proc.writeLine(claudeUserMessageLine(steer));
            }
        });
        this.turnCount++;
        this.conversationStarted = true;
        return {
            provider: 'claude',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractClaudeResponseText(events, rawStdout),
            rawStdout,
            rawStderr,
            events,
            providerSessionId: this.providerSessionId,
            exitCode: 0,
            durationMs: Date.now() - startTime,
            processKilled: false,
            mediaFiles: turn.mediaFiles,
            grantedDirs: turn.allowedDirs,
            commandSpec: {
                executable: this.binaryPath,
                args: this.startupArgs,
                cwd,
            },
        };
    }
    async close() {
        this.closed = true;
        if (this.persistentProc) {
            await this.persistentProc.stop({ reason: 'close', graceMs: this.build.stopGraceMs });
        }
    }
}
//# sourceMappingURL=index.js.map