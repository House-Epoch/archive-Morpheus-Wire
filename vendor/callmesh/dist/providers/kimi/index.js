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
exports.KimiProviderDriver = void 0;
exports.parseKimiStreamLine = parseKimiStreamLine;
exports.extractKimiResponseText = extractKimiResponseText;
exports.parseKimiModels = parseKimiModels;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const binary_locator_1 = require("../../maintenance/binary-locator");
const browser_launcher_1 = require("../../maintenance/browser-launcher");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
/** Every process this driver starts inherits the OS basics and kimi's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('kimi');
const long_prompt_1 = require("../../process/long-prompt");
const KIMI_PATHS_SPEC = {
    provider: 'kimi',
    binaryNames: {
        win32: ['kimi.exe', 'kimi.cmd', 'kimi'],
        posix: ['kimi'],
    },
    knownPaths: {
        win32: [
            '%USERPROFILE%\\.kimi-code\\bin\\kimi.exe',
            '%USERPROFILE%\\.kimi\\bin\\kimi.exe',
            '%USERPROFILE%\\.local\\bin\\kimi.exe',
            '%APPDATA%\\npm\\kimi.cmd',
        ],
        darwin: [
            '~/.kimi-code/bin/kimi',
            '~/.kimi/bin/kimi',
            '~/.local/bin/kimi',
            '/opt/homebrew/bin/kimi',
            '/usr/local/bin/kimi',
        ],
        linux: [
            '~/.kimi-code/bin/kimi',
            '~/.kimi/bin/kimi',
            '~/.local/bin/kimi',
            '/usr/local/bin/kimi',
            '/usr/bin/kimi',
        ],
    },
    versionArgs: ['--version'],
};
function parseKimiStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        const sessionId = obj.session_id || obj.sessionId;
        if (sessionId && typeof sessionId === 'string') {
            events.push({
                provider: 'kimi',
                type: 'session_init',
                sessionId,
                raw: obj,
            });
        }
        // Bookkeeping lines ({"role":"meta",...}: version, resume hint) carry the session id but are never answer text
        if (obj.role === 'meta') {
            if (events.length === 0)
                events.push({ provider: 'kimi', type: 'raw', raw: obj });
            return events;
        }
        // A tool's output (a file the agent read, a command result) is never the agent's own words
        if (obj.role === 'tool' || obj.role === 'function' || obj.type === 'tool_result') {
            events.push({ provider: 'kimi', type: 'raw', raw: obj });
            return events;
        }
        // An assistant line that calls tools: any text on it is narration before the call, not the final answer
        if (obj.role === 'assistant' && Array.isArray(obj.tool_calls) && obj.tool_calls.length > 0) {
            events.push({ provider: 'kimi', type: 'tool_use', sessionId, raw: obj });
            return events;
        }
        // Assistant content may be a list of parts: keep only the text parts
        if (obj.role === 'assistant' && Array.isArray(obj.content)) {
            for (const part of obj.content) {
                if (part && part.type === 'text' && typeof part.text === 'string') {
                    events.push({ provider: 'kimi', type: 'message', text: part.text, sessionId, raw: obj });
                }
            }
            if (events.length === 0)
                events.push({ provider: 'kimi', type: 'raw', raw: obj });
            return events;
        }
        if (typeof obj.result === 'string') {
            events.push({
                provider: 'kimi',
                type: 'result',
                text: obj.result,
                sessionId,
                raw: obj,
            });
            return events;
        }
        if (typeof obj.text === 'string' || typeof obj.content === 'string') {
            events.push({
                provider: 'kimi',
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
                        provider: 'kimi',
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
            provider: 'kimi',
            type: 'raw',
            raw: obj,
        });
        return events;
    }
    catch {
        return [
            {
                provider: 'kimi',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
function extractKimiResponseText(events, rawStdout, rawStderr = '') {
    const resultEvent = [...events].reverse().find((e) => e.type === 'result' && e.text);
    if (resultEvent?.text)
        return resultEvent.text.trim();
    // Only the assistant's text after its last tool call counts; a tool's output is never the reply
    let segments = [];
    let sawToolTurn = false;
    for (const e of events) {
        const raw = e.raw;
        if (e.type === 'tool_use' || (e.type === 'raw' && (raw?.role === 'tool' || raw?.role === 'function' || raw?.type === 'tool_result'))) {
            sawToolTurn = true;
            segments = [];
        }
        else if (e.type === 'message' && e.text) {
            segments.push(e.text);
        }
    }
    if (segments.length > 0)
        return segments.join('\n').trim();
    // The agent used tools and said nothing after them: empty (a pass), never the tool output
    if (sawToolTurn)
        return '';
    if (rawStderr.trim()) {
        return `[Kimi Error] ${rawStderr.trim()}`;
    }
    return rawStdout.trim();
}
/** Reads the tool's own config.toml: every `[models."<id>"]` table is a model; top-level `default_model = "<id>"` marks the default. */
function parseKimiModels(tomlText) {
    const models = [];
    let defaultId;
    let section = 'top';
    let current;
    for (const rawLine of String(tomlText || '').split(/\r?\n/)) {
        const line = rawLine.trim();
        if (!line || line.startsWith('#'))
            continue;
        const header = line.match(/^\[\s*models\s*\.\s*(?:"([^"]+)"|'([^']+)'|([A-Za-z0-9_-]+))\s*\]/);
        if (header) {
            current = { id: header[1] ?? header[2] ?? header[3] };
            models.push(current);
            section = 'model';
            continue;
        }
        if (line.startsWith('[')) {
            section = 'other';
            current = undefined;
            continue;
        }
        if (section === 'top') {
            const dm = line.match(/^default_model\s*=\s*(?:"([^"]*)"|'([^']*)')/);
            if (dm)
                defaultId = dm[1] ?? dm[2];
        }
        else if (section === 'model' && current) {
            const nm = line.match(/^display_name\s*=\s*(?:"([^"]*)"|'([^']*)')/);
            const value = nm ? (nm[1] ?? nm[2]) : '';
            if (value)
                current.name = value;
        }
    }
    const seen = new Set();
    const unique = models.filter((m) => (seen.has(m.id) ? false : (seen.add(m.id), true)));
    if (defaultId) {
        for (const model of unique)
            if (model.id === defaultId)
                model.isDefault = true;
    }
    return unique;
}
class KimiProviderDriver {
    provider = 'kimi';
    displayName = 'Kimi Code CLI';
    confinement = 'folder-only';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('kimi');
    // kimi has no reasoning effort option
    supportsEffort = false;
    async listModels(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'kimi';
        const res = await runSupervisedSingleProcess({ executable: bin, args: ['doctor'], timeoutMs: 20_000 });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const cfgMatch = output.match(/config\.toml\s+([^\r\n]+)/i);
        if (!cfgMatch?.[1])
            throw new Error('kimi doctor did not report where its config.toml is');
        const cfgPath = cfgMatch[1].trim();
        let cfgText;
        try {
            cfgText = fs.readFileSync(cfgPath, 'utf8');
        }
        catch (err) {
            throw new Error(`could not read kimi config.toml at ${cfgPath}: ${err instanceof Error ? err.message : String(err)}`);
        }
        const models = parseKimiModels(cfgText);
        if (models.length === 0)
            throw new Error(`kimi config.toml at ${cfgPath} lists no models`);
        return { provider: 'kimi', models, complete: true, source: 'kimi config.toml', fetchedAt: new Date().toISOString() };
    }
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(KIMI_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(KIMI_PATHS_SPEC, customBinaryPath);
    }
    async install(onProgress) {
        onProgress?.('[kimi] Installing Kimi Code CLI...');
        if (process.platform === 'win32') {
            const res = await runSupervisedSingleProcess({
                executable: 'powershell.exe',
                args: ['-NoProfile', '-Command', 'irm https://kimi.com/code/install.ps1 | iex'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
        else {
            const res = await runSupervisedSingleProcess({
                executable: 'sh',
                args: ['-c', 'curl -fsSL https://kimi.com/code/install.sh | bash'],
                timeoutMs: 180_000,
            });
            return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
        }
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'kimi';
        onProgress?.('[kimi] Running `kimi upgrade -y`...');
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['upgrade', '-y'],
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
        const bin = binaryPath || (await this.discover()).binaryPath || 'kimi';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['doctor'],
            timeoutMs: 15_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        const lower = output.toLowerCase();
        let hasEmptyModel = false;
        let hasMissingCred = true;
        const cfgMatch = output.match(/config\.toml\s+([^\r\n]+)/i);
        if (cfgMatch?.[1]) {
            try {
                const cfgPath = cfgMatch[1].trim();
                const cfgText = fs.readFileSync(cfgPath, 'utf8');
                if (/default_model\s*=\s*""/.test(cfgText)) {
                    hasEmptyModel = true;
                }
                const credPath = path.join(path.dirname(cfgPath), 'credentials', 'kimi-code.json');
                if (!fs.existsSync(credPath)) {
                    hasMissingCred = true;
                }
                else {
                    const credObj = JSON.parse(fs.readFileSync(credPath, 'utf8'));
                    hasMissingCred = !(credObj?.access_token || credObj?.api_key);
                }
            }
            catch {
                hasMissingCred = true; // unreadable or malformed credentials cannot establish authentication
            }
        }
        const authenticated = res.exitCode === 0 &&
            !hasEmptyModel &&
            !hasMissingCred &&
            !lower.includes('not logged in') &&
            !lower.includes('unauthenticated');
        const extraReason = hasEmptyModel
            ? '\n[kimi] default_model is empty (needs login)'
            : hasMissingCred
                ? '\n[kimi] credentials/kimi-code.json has no access_token configured (needs login)'
                : '';
        return {
            authenticated,
            detail: `${output}${extraReason}`,
        };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'kimi';
        return (0, browser_launcher_1.runScriptedBrowserLogin)({
            provider: 'kimi',
            executable: bin,
            args: ['login'],
            openBrowser: options?.openBrowser,
            onAuthPrompt: options?.onAuthPrompt,
            onProgress: options?.onProgress,
        });
    }
    /** How a prompt reaches this CLI: the prompt is the -p argument only (no file or stdin option); a long or cmd-cut one becomes a pointer to a file. */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'argv', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: false, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const args = ['--output-format', 'stream-json'];
        if (build.model) {
            args.push('-m', build.model);
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('kimi', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // kimi takes the prompt only as the -p argument (no file or standard input route in its help). A prompt over the
        // command-line limit goes into a file in the agent's folder and the argument points at it; a tools-off agent
        // cannot read a file, so for it the prompt is refused here, before anything is spawned.
        const callCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        const callPrompt = (0, long_prompt_1.argumentOrPointer)('kimi', turn.fullPromptEnvelope, { cwd: callCwd, canReadFiles: !build.toolless, launcherPath: binaryPath });
        // Note: kimi -p (--prompt) already runs non-interactively and cannot be combined with --auto
        args.push('-p', callPrompt);
        return {
            executable: binaryPath,
            args,
            cwd: callCwd,
            env: (0, isolation_js_1.isolationEnv)('kimi', build),
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        // Turn 1 lets Kimi create the session (it rejects an id it did not issue); later turns resume the id Kimi reported.
        if (turn.turnNumber > 1 && (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId)))
            throw Object.assign(new Error('Exact continuation requires a provider session ID'), { code: 'exact_session_unavailable' });
        const args = turn.turnNumber > 1 && providerSessionId
            ? ['-S', providerSessionId, '--output-format', 'stream-json']
            : ['--output-format', 'stream-json'];
        if (build.model) {
            args.push('-m', build.model);
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('kimi', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // Turn 1 includes System Instruction + Operation Framing + Turn 1 User Input + Media Paths;
        // Turn 2+ sends ONLY the new User Input + Media Paths into session `providerSessionId`!
        const promptForTurn = turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia;
        // no file or stdin route: a too-long prompt goes into a file the agent reads, or is refused for a tools-off agent
        const turnCwd = turn.cwd || build.cd || build.cwd || process.cwd();
        args.push('-p', (0, long_prompt_1.argumentOrPointer)('kimi', promptForTurn, { cwd: turnCwd, canReadFiles: !build.toolless, launcherPath: binaryPath }));
        return {
            executable: binaryPath,
            args,
            cwd: turnCwd,
            env: (0, isolation_js_1.isolationEnv)('kimi', build),
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'kimi';
        const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
        const events = [];
        let sessionId;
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
                const parsed = parseKimiStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        sessionId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'kimi',
            buildId: build.id,
            mode: 'single-call',
            turnNumber: 1,
            text: extractKimiResponseText(events, procResult.stdout, procResult.stderr),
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
        return new KimiSessionDriver(this, build);
    }
}
exports.KimiProviderDriver = KimiProviderDriver;
class KimiSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `kimi -p <prompt>` process with the prompt as an argument and stdin not connected, so there is no pipe to write a follow-up message to.';
    sessionId;
    provider = 'kimi';
    providerSessionId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `kimi-session-${crypto.randomUUID()}`;
        this.providerSessionId = ''; // issued by Kimi on Turn 1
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
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'kimi';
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
                const parsed = parseKimiStreamLine(line);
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
            provider: 'kimi',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractKimiResponseText(events, procResult.stdout, procResult.stderr),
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