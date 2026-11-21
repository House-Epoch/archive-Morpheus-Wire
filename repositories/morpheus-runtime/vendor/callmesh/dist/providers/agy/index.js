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
exports.AgyProviderDriver = void 0;
exports.agyPromptRoute = agyPromptRoute;
exports.parseAgyStreamLine = parseAgyStreamLine;
exports.extractAgyResponseText = extractAgyResponseText;
exports.parseAgyModels = parseAgyModels;
const marker_1 = require("../../connectors/runtime/marker");
const isolation_js_1 = require("../../process/isolation.js");
const access_1 = require("../../process/access");
const crypto = __importStar(require("crypto"));
const profiles_1 = require("../../selection/profiles");
const binary_locator_1 = require("../../maintenance/binary-locator");
const process_supervisor_1 = require("../../process/process-supervisor");
const child_env_1 = require("../../process/child-env");
const stop_contract_1 = require("../../process/stop-contract");
/** Every process this driver starts inherits the OS basics and agy's own declared variables, nothing else. */
const runSupervisedSingleProcess = (0, process_supervisor_1.providerProcessRunner)('agy');
const long_prompt_1 = require("../../process/long-prompt");
/**
 * How the prompt reaches agy. A short prompt is the -p argument. A long one goes over standard input as one
 * stream-json user message (`--input-format stream-json`; agy runs that turn and exits when input ends).
 */
function agyPromptRoute(prompt) {
    if (!(0, long_prompt_1.isLongPrompt)(prompt))
        return { args: ['-p', prompt] };
    return {
        args: ['--input-format', 'stream-json'],
        stdinText: JSON.stringify({ event: 'user', message: { role: 'user', content: prompt } }) + '\n',
    };
}
const AGY_PATHS_SPEC = {
    provider: 'agy',
    binaryNames: {
        win32: ['agy.exe', 'agy.cmd', 'agy'],
        posix: ['agy'],
    },
    knownPaths: {
        win32: [
            '%LOCALAPPDATA%\\agy\\bin\\agy.exe',
            '%USERPROFILE%\\.gemini\\antigravity\\bin\\agy.cmd',
            '%USERPROFILE%\\.gemini\\antigravity\\bin\\agy.exe',
            '%LOCALAPPDATA%\\Programs\\Antigravity\\bin\\agy.exe',
        ],
        darwin: [
            '~/.gemini/antigravity/bin/agy',
            '/Applications/Antigravity.app/Contents/Resources/app/bin/agy',
            '/usr/local/bin/agy',
            '/opt/homebrew/bin/agy',
        ],
        linux: [
            '~/.gemini/antigravity/bin/agy',
            '/usr/local/bin/agy',
            '/usr/bin/agy',
            '~/.local/bin/agy',
        ],
    },
    versionArgs: ['changelog'],
};
function parseAgyStreamLine(line) {
    const trimmed = line.trim();
    if (!trimmed)
        return [];
    try {
        const obj = JSON.parse(trimmed);
        const events = [];
        const convId = obj.conversation_id ||
            obj.session_id ||
            obj.conversationId ||
            obj.step_update?.conversation_id ||
            obj.result?.conversation_id;
        if (obj.event === 'init' && convId) {
            events.push({
                provider: 'agy',
                type: 'session_init',
                sessionId: convId,
                raw: { event: 'init', conversation_id: convId },
            });
            return events;
        }
        if (obj.event === 'step_update' && obj.step_update) {
            const delta = obj.step_update.text_delta;
            if (typeof delta === 'string' && delta.length > 0) {
                events.push({
                    provider: 'agy',
                    type: 'text_delta',
                    text: delta,
                    sessionId: convId,
                    raw: obj.step_update,
                });
            }
            return events;
        }
        if (obj.event === 'result' && obj.result) {
            const responseText = typeof obj.result.response === 'string'
                ? obj.result.response
                : typeof obj.result === 'string'
                    ? obj.result
                    : undefined;
            if (responseText !== undefined) {
                events.push({
                    provider: 'agy',
                    type: 'result',
                    text: responseText,
                    sessionId: convId,
                    raw: obj.result,
                });
                return events;
            }
        }
        if (obj.type === 'result' && typeof obj.result === 'string') {
            events.push({
                provider: 'agy',
                type: 'result',
                text: obj.result,
                sessionId: convId,
                raw: obj,
            });
            return events;
        }
        if (typeof obj.text === 'string' || typeof obj.content === 'string') {
            events.push({
                provider: 'agy',
                type: 'message',
                text: (obj.text || obj.content),
                sessionId: convId,
                raw: obj,
            });
            return events;
        }
        return events;
    }
    catch {
        return [
            {
                provider: 'agy',
                type: 'text_delta',
                text: line,
                raw: line,
            },
        ];
    }
}
function extractAgyResponseText(events, rawStdout) {
    const resultEvent = [...events].reverse().find((e) => e.type === 'result' && e.text);
    if (resultEvent?.text)
        return resultEvent.text.trim();
    const messages = events.filter((e) => e.type === 'message' && e.text).map((e) => e.text);
    if (messages.length > 0)
        return messages.join('\n').trim();
    const deltas = events
        .filter((e) => e.type === 'text_delta' && e.text)
        .map((e) => e.text);
    if (deltas.length > 0)
        return deltas.join('').trim();
    return rawStdout.trim();
}
/** Reads the output of `agy models`: one `id<TAB>Display Name` line per model; anything else (progress text) is ignored. */
function parseAgyModels(text) {
    const models = [];
    for (const rawLine of String(text || '').split(/\r?\n/)) {
        if (!rawLine.includes('\t'))
            continue;
        const [idPart, ...rest] = rawLine.split('\t');
        const id = idPart.trim();
        if (!id || /\s/.test(id))
            continue;
        const name = rest.join('\t').trim();
        models.push(name ? { id, name } : { id });
    }
    return models;
}
class AgyProviderDriver {
    provider = 'agy';
    displayName = 'Antigravity CLI (agy)';
    confinement = 'folder-only';
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    inheritEnv = (0, child_env_1.providerEnvNames)('agy');
    supportsEffort = true;
    async listModels(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'agy';
        const res = await runSupervisedSingleProcess({ executable: bin, args: ['models'], timeoutMs: 20_000 });
        if (res.exitCode !== 0) {
            throw new Error(`agy models failed (exit ${res.exitCode}): ${`${res.stdout}\n${res.stderr}`.trim().slice(0, 200)}`);
        }
        const reported = parseAgyModels(res.stdout);
        if (reported.length === 0)
            throw new Error('agy models printed no models');
        // The engine offers Gemini 4 only (src/selection/profiles.ts). Every other model the program reports (Gemini 3.8 Flash,
        // the Orchestrators, Claude, GPT-OSS) is left out of this connector's catalog. A logical model carries its levels; the
        // level is part of the model id the program is given.
        const profile = profiles_1.PROFILES.agy;
        const models = (profile.offered ?? []).map((id) => ({ id, efforts: [...(profile.levels.byModel?.[id] ?? [])] }));
        const seen = reported.filter((m) => models.some((o) => m.id === o.id || (o.efforts ?? []).some((l) => m.id === (0, profiles_1.variantId)(o.id, l)))).map((m) => m.id);
        return {
            provider: 'agy',
            models,
            complete: true,
            source: 'agy models, restricted to the Gemini 4 models this connector offers',
            fetchedAt: new Date().toISOString(),
            note: seen.length ? `the program reported: ${seen.join(', ')}` : 'the program did not report any of these model ids by name',
        };
    }
    async discoverReadOnly(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinaryReadOnly)(AGY_PATHS_SPEC, customBinaryPath);
    }
    async discover(customBinaryPath) {
        return (0, binary_locator_1.locateProviderBinary)(AGY_PATHS_SPEC, customBinaryPath);
    }
    async install(onProgress) {
        onProgress?.('[agy] Running `agy install` to configure environment and shell settings...');
        const discovery = await this.discover();
        const bin = discovery.binaryPath || 'agy';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['install'],
            timeoutMs: 60_000,
        });
        return { success: res.exitCode === 0, output: `${res.stdout}\n${res.stderr}`.trim() };
    }
    async update(binaryPath, onProgress) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'agy';
        onProgress?.('[agy] Running `agy update`...');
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
            lower.includes('latest') ||
            res.exitCode === 0;
        return {
            success: res.exitCode === 0 || alreadyUpToDate,
            alreadyUpToDate,
            output,
        };
    }
    async checkAuth(binaryPath) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'agy';
        const res = await runSupervisedSingleProcess({
            executable: bin,
            args: ['models'],
            timeoutMs: 15_000,
        });
        const output = `${res.stdout}\n${res.stderr}`.trim();
        return {
            authenticated: false,
            authenticationState: /not logged in|unauthenticated/i.test(output) ? 'unauthenticated' : 'unknown',
            detail: output,
        };
    }
    async loginWithBrowser(binaryPath, options) {
        const bin = binaryPath || (await this.discover()).binaryPath || 'agy';
        options?.onProgress?.('[agy] Verifying Antigravity CLI session...');
        const check = await this.checkAuth(bin);
        return {
            success: check.authenticated,
            output: check.detail,
        };
    }
    /** How a prompt reaches this CLI: a short prompt is the -p argument; a long one switches to stdin (stream-json). */
    deliveryLimit(launcherPath) {
        return { promptRoute: 'stdin', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: false, launcherPath };
    }
    buildSingleCallCommand(binaryPath, build, turn) {
        const args = ['--output-format', 'stream-json'];
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--dangerously-skip-permissions');
        }
        if (build.model) {
            args.push('--model', build.model);
        }
        if (build.reasoningEffort) {
            args.push('--effort', build.reasoningEffort);
        }
        if (turn.operation?.jsonSchema) {
            args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('agy', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // In agy, -p takes the prompt value directly, so it must come after options
        const route = agyPromptRoute(turn.fullPromptEnvelope);
        args.push(...route.args);
        return {
            executable: binaryPath,
            args,
            stdinText: route.stdinText,
            cwd: turn.cwd || build.cd || build.cwd || process.cwd(),
            env: (0, isolation_js_1.isolationEnv)('agy', build),
        };
    }
    buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
        const args = ['--output-format', 'stream-json'];
        if (turn.turnNumber > 1) {
            if (!providerSessionId || !providerSessionId.trim() || providerSessionId.trim() !== providerSessionId || /^(pending-|continue-)/i.test(providerSessionId))
                throw Object.assign(new Error('AGY resume requires an exact provider session ID'), { code: 'exact_session_unavailable' });
            args.push('--conversation', providerSessionId);
        }
        if ((0, access_1.bypassAllowed)(build)) {
            args.push('--dangerously-skip-permissions');
        }
        if (build.model) {
            args.push('--model', build.model);
        }
        // sent on every turn, resumed ones included (checked live: `agy --conversation <id> --effort <level>` is accepted)
        if (build.reasoningEffort) {
            args.push('--effort', build.reasoningEffort);
        }
        if (turn.turnNumber === 1 && turn.operation?.jsonSchema) {
            args.push('--json-schema', JSON.stringify(turn.operation.jsonSchema));
        }
        for (const dir of turn.allowedDirs) {
            args.push('--add-dir', dir);
        }
        args.push(...(0, isolation_js_1.isolationArgs)('agy', build));
        if (build.extraArgs?.length) {
            args.push(...build.extraArgs);
        }
        // Turn 1 sends fullPromptEnvelope (System + Operation + UserInput + Media);
        // Turn 2+ sends ONLY userPromptWithMedia!
        const promptForTurn = turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia;
        const route = agyPromptRoute(promptForTurn);
        args.push(...route.args);
        return {
            executable: binaryPath,
            args,
            stdinText: route.stdinText,
            cwd: turn.cwd || build.cd || build.cwd || process.cwd(),
            env: (0, isolation_js_1.isolationEnv)('agy', build),
        };
    }
    async executeSingleCall(build, turn, input) {
        const discovery = await (0, marker_1.discoverForExecution)(this, build);
        const binaryPath = discovery.binaryPath || build.binaryPath || 'agy';
        const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
        const events = [];
        let convId;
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
                const parsed = parseAgyStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        convId = ev.sessionId;
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        return {
            provider: 'agy',
            buildId: build.id,
            mode: 'single-call',
            turnNumber: 1,
            text: extractAgyResponseText(events, procResult.stdout),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: convId,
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
            return new AgyPersistentStdioSessionDriver(this, build);
        }
        return new AgySessionDriver(this, build);
    }
}
exports.AgyProviderDriver = AgyProviderDriver;
class AgySessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'Each turn is a separate `agy -p <prompt>` process with the prompt as an argument and stdin not connected, so there is no pipe to write a follow-up message to.';
    sessionId;
    provider = 'agy';
    providerConversationId;
    turnCount = 0;
    closed = false;
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `agy-session-${crypto.randomUUID()}`;
        this.providerConversationId = `continue-${crypto.randomUUID()}`;
    }
    getProviderSessionId() {
        return this.providerConversationId;
    }
    getTurnCount() {
        return this.turnCount;
    }
    hydrateState(providerSessionId, turnCount) {
        this.providerConversationId = providerSessionId;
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
        const binaryPath = discovery.binaryPath || this.build.binaryPath || 'agy';
        const cmd = this.driver.buildConversationalTurnCommand(binaryPath, this.build, turn, this.providerConversationId);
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
                const parsed = parseAgyStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId) {
                        this.providerConversationId = ev.sessionId;
                    }
                    events.push(ev);
                    input.onEvent?.(ev);
                }
            },
        });
        this.turnCount++;
        return {
            provider: 'agy',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractAgyResponseText(events, procResult.stdout),
            rawStdout: procResult.stdout,
            rawStderr: procResult.stderr,
            events,
            providerSessionId: this.providerConversationId,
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
class AgyPersistentStdioSessionDriver {
    driver;
    build;
    supportsMidRunInput = false;
    midRunInputReason = 'The live `agy --input-format stream-json` pipe keeps stdin open, but agy documents it as "reads one NDJSON message per line from stdin and runs a turn for each": a line written while a turn runs becomes a separate later turn, it does not reach the running one.';
    sessionId;
    provider = 'agy';
    providerConversationId;
    turnCount = 0;
    closed = false;
    persistentProc;
    startupArgs = [];
    binaryPath = 'agy';
    constructor(driver, build) {
        this.driver = driver;
        this.build = build;
        this.sessionId = `agy-live-${crypto.randomUUID()}`;
    }
    getProviderSessionId() {
        return this.providerConversationId;
    }
    getTurnCount() {
        return this.turnCount;
    }
    hydrateState(providerSessionId, turnCount) {
        this.providerConversationId = providerSessionId;
        this.turnCount = turnCount;
    }
    isClosed() {
        return this.closed;
    }
    async sendTurn(turn, input) {
        if (this.closed) {
            throw new Error(`Conversational session ${this.sessionId} is closed.`);
        }
        const startTime = Date.now();
        const cwd = this.build.cwd || process.cwd();
        if (!this.persistentProc || !this.persistentProc.isAlive()) {
            const discovery = await (0, marker_1.discoverForExecution)(this.driver, this.build);
            this.binaryPath = discovery.binaryPath || this.build.binaryPath || 'agy';
            const args = [
                '--input-format',
                'stream-json',
                '--output-format',
                'stream-json',
            ];
            if ((0, access_1.bypassAllowed)(this.build)) {
                args.push('--dangerously-skip-permissions');
            }
            if (this.build.model) {
                args.push('--model', this.build.model);
            }
            if (this.build.reasoningEffort) {
                args.push('--effort', this.build.reasoningEffort);
            }
            for (const dir of turn.allowedDirs) {
                args.push('--add-dir', dir);
            }
            args.push(...(0, isolation_js_1.isolationArgs)('agy', this.build));
            if (this.build.extraArgs?.length) {
                args.push(...this.build.extraArgs);
            }
            this.startupArgs = args;
            this.persistentProc = new process_supervisor_1.PersistentStdioProcess(this.binaryPath, args, cwd, (0, isolation_js_1.isolationEnv)('agy', this.build), {
                inheritEnv: this.driver.inheritEnv,
                stopGraceMs: this.build.stopGraceMs,
            });
            this.persistentProc.start();
        }
        const events = [];
        let rawStdout = '';
        let rawStderr = '';
        const contentText = turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia;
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
                timeout = setTimeout(() => stopAndFail((0, stop_contract_1.stopCallFor)(input.signal, 'timeout', this.build.stopGraceMs), new Error(`Agy persistent turn timed out`)), this.build.timeoutMs);
            }
            offLine = proc.onLine((line) => {
                rawStdout += `${line}\n`;
                input.onStdoutChunk?.(`${line}\n`);
                const parsed = parseAgyStreamLine(line);
                for (const ev of parsed) {
                    if (ev.sessionId)
                        this.providerConversationId = ev.sessionId;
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
                reject(new Error(`Agy live process ended before the turn finished${detail ? `: ${detail}` : ''}`));
            });
            if (input.signal?.aborted) {
                onAbort();
                return;
            }
            input.signal?.addEventListener('abort', onAbort, { once: true });
            proc.writeLine(JSON.stringify({
                type: 'user',
                content: contentText,
            }));
        });
        this.turnCount++;
        return {
            provider: 'agy',
            buildId: this.build.id,
            mode: 'conversational',
            turnNumber: turn.turnNumber,
            text: extractAgyResponseText(events, rawStdout),
            rawStdout,
            rawStderr,
            events,
            providerSessionId: this.providerConversationId,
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