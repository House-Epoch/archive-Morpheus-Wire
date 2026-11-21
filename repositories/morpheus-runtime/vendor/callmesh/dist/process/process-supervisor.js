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
var __exportStar = (this && this.__exportStar) || function(m, exports) {
    for (var p in m) if (p !== "default" && !Object.prototype.hasOwnProperty.call(exports, p)) __createBinding(exports, m, p);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.PersistentStdioProcess = void 0;
exports.resolveSpawnInvocation = resolveSpawnInvocation;
exports.killProcessTree = killProcessTree;
exports.providerProcessRunner = providerProcessRunner;
exports.runSupervisedSingleProcess = runSupervisedSingleProcess;
const child_process_1 = require("child_process");
const path = __importStar(require("path"));
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const binary_locator_1 = require("../maintenance/binary-locator");
const child_env_1 = require("./child-env");
const contained_context_1 = require("./contained-context");
const windows_job_1 = require("./windows-job");
const stop_contract_1 = require("./stop-contract");
__exportStar(require("./child-env"), exports);
__exportStar(require("./stop-contract"), exports);
/**
 * Inspects a Windows .cmd or .ps1 wrapper script to see if it directly wraps:
 * 1) A Node.js script in `node_modules/.../*.js` (e.g. npm global shims like `codex.ps1` / `codex.cmd`)
 * 2) A native `.exe` binary (e.g. `agy.cmd` wrapping `"%LOCALAPPDATA%\agy\bin\agy.exe" %*`)
 *
 * Unwrapping these allows spawning `node.exe` or the target `.exe` directly with `windowsHide: true`
 * and `shell: false`, guaranteeing 100% headless execution with zero popup console windows and
 * zero PowerShell/cmd.exe argument mangling.
 */
function unwrapWindowsShim(shimPath) {
    try {
        if (!fs.existsSync(shimPath))
            return undefined;
        const content = fs.readFileSync(shimPath, 'utf8');
        const shimDir = path.dirname(shimPath);
        // Case 1: npm .ps1 or .cmd shim referencing node_modules/.../*.js
        const nodeModulesMatch = content.match(/(?:\$basedir|\$dp0|%dp0%|%~dp0)[\\/](node_modules[\\/][^\s"']+\.c?m?js)/i);
        if (nodeModulesMatch) {
            const relScript = nodeModulesMatch[1].replace(/[\\/]/g, path.sep);
            const absScript = path.join(shimDir, relScript);
            if (fs.existsSync(absScript)) {
                return {
                    executable: process.execPath, // Current headless node.exe
                    prefixArgs: [absScript],
                };
            }
        }
        // Case 2: .cmd wrapper forwarding to an .exe path (e.g. "%LOCALAPPDATA%\agy\bin\agy.exe" %*)
        const exeForwardMatch = content.match(/"([^"]+\.exe)"\s+%\*/i);
        if (exeForwardMatch) {
            const candidateExe = (0, binary_locator_1.expandOsPath)(exeForwardMatch[1]);
            if (fs.existsSync(candidateExe)) {
                return {
                    executable: candidateExe,
                    prefixArgs: [],
                };
            }
        }
    }
    catch {
        // Ignore read errors and fall back to standard invocation
    }
    return undefined;
}
/**
 * Normalizes how an executable is invoked across Windows (.exe, .cmd, .ps1) and macOS/Linux.
 * Enforces strict headless execution (`useShell: false`, `windowsHide: true`, hidden window styles).
 */
/** Test processes may execute only temporary fixtures and explicitly trusted test runtimes. */
function assertTestExecutable(executable) {
    if (process.env.CALLMESH_FORBID_DEFAULT_STATE !== '1')
        return;
    const normalize = (p) => process.platform === 'win32' ? p.toLowerCase() : p;
    const resolved = path.resolve(executable);
    let real = resolved;
    try {
        real = fs.realpathSync.native(resolved);
    }
    catch { /* preserve ordinary missing-fixture behavior */ }
    let temp = path.resolve(os.tmpdir());
    try {
        temp = fs.realpathSync.native(temp);
    }
    catch { /* compare resolved temporary root */ }
    const candidate = normalize(real), tempRoot = normalize(temp), node = normalize(fs.realpathSync.native(process.execPath));
    const snapshotRoot = normalize(fs.realpathSync.native(path.resolve(__dirname, '..', '..')));
    if (candidate === node || candidate.startsWith(tempRoot + path.sep) || candidate.startsWith(snapshotRoot + path.sep))
        return;
    if (process.platform === 'win32') {
        const windows = process.env.SystemRoot || process.env.WINDIR;
        if (windows && [path.resolve(windows, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), path.resolve(windows, 'System32', 'cmd.exe')].some(p => candidate === normalize(p)))
            return;
    }
    throw Object.assign(new Error('Test process refused executable outside its fixture directory'), { code: 'test_executable_forbidden' });
}
function assertTestResolved(requested, command, args) {
    if (process.env.CALLMESH_FORBID_DEFAULT_STATE !== '1')
        return;
    if (path.isAbsolute(command))
        assertTestExecutable(command);
    if (path.resolve(command).toLowerCase() === path.resolve(process.execPath).toLowerCase()) {
        for (let i = 0; i < args.length; i++) {
            const arg = args[i];
            if (arg === '-e' || arg === '--eval' || arg === '-p' || arg === '--print')
                break; // explicit fixture code, not an entry file
            if (arg === '-r' || arg === '--require' || arg === '--import') {
                if (args[++i])
                    assertTestExecutable(args[i]);
                continue;
            }
            if (!arg.startsWith('-')) {
                assertTestExecutable(arg);
                break;
            }
        }
    }
}
function resolveSpawnInvocation(executable, args, platform = process.platform) {
    if (platform !== 'win32') {
        return { command: executable, finalArgs: args, useShell: false };
    }
    const ext = path.extname(executable).toLowerCase();
    // Direct .exe binary on Windows: spawn directly with useShell=false
    if (ext === '.exe') {
        return { command: executable, finalArgs: args, useShell: false };
    }
    //Direct .js/.mjs/.cjs script: spawn via node.exe directly
    if (ext === '.js' || ext === '.mjs' || ext === '.cjs') {
        return {
            command: process.execPath,
            finalArgs: [executable, ...args],
            useShell: false,
        };
    }
    // Try unwrapping .ps1 or .cmd shims to their underlying .exe or node_modules .js script!
    if (ext === '.ps1' || ext === '.cmd' || ext === '.bat') {
        const unwrapped = unwrapWindowsShim(executable);
        if (unwrapped) {
            return {
                command: unwrapped.executable,
                finalArgs: [...unwrapped.prefixArgs, ...args],
                useShell: false,
            };
        }
        const baseWithoutExt = executable.slice(0, -ext.length);
        const siblingExe = `${baseWithoutExt}.exe`;
        if (fs.existsSync(siblingExe)) {
            return { command: siblingExe, finalArgs: args, useShell: false };
        }
    }
    // PowerShell script (.ps1): run headless with -WindowStyle Hidden
    if (ext === '.ps1') {
        return {
            command: 'powershell.exe',
            finalArgs: [
                '-WindowStyle',
                'Hidden',
                '-NoProfile',
                '-NonInteractive',
                '-ExecutionPolicy',
                'Bypass',
                '-File',
                executable,
                ...args,
            ],
            useShell: false,
        };
    }
    // .cmd or .bat shim on Windows: run headless via cmd.exe /d /s /c with useShell=false
    if (ext === '.cmd' || ext === '.bat') {
        return {
            command: process.env.ComSpec || 'cmd.exe',
            finalArgs: ['/d', '/s', '/c', executable, ...args],
            useShell: false,
        };
    }
    // No extension on Windows: check if .exe, .cmd, or .ps1 exists at that path
    if (!ext && path.isAbsolute(executable)) {
        if (fs.existsSync(`${executable}.exe`)) {
            return { command: `${executable}.exe`, finalArgs: args, useShell: false };
        }
        if (fs.existsSync(`${executable}.cmd`)) {
            const unwrapped = unwrapWindowsShim(`${executable}.cmd`);
            if (unwrapped) {
                return {
                    command: unwrapped.executable,
                    finalArgs: [...unwrapped.prefixArgs, ...args],
                    useShell: false,
                };
            }
            return {
                command: process.env.ComSpec || 'cmd.exe',
                finalArgs: ['/d', '/s', '/c', `${executable}.cmd`, ...args],
                useShell: false,
            };
        }
        if (fs.existsSync(`${executable}.ps1`)) {
            const unwrapped = unwrapWindowsShim(`${executable}.ps1`);
            if (unwrapped) {
                return {
                    command: unwrapped.executable,
                    finalArgs: [...unwrapped.prefixArgs, ...args],
                    useShell: false,
                };
            }
        }
    }
    return { command: executable, finalArgs: args, useShell: false };
}
/**
 * Kills a process and all of its descendant subprocesses at once (step (c) of the stop contract, no grace period).
 * To stop a running provider process, use the stop contract instead (`ChildStopper`, `PersistentStdioProcess.stop`).
 */
async function killProcessTree(pid) {
    await (0, stop_contract_1.hardKillTree)(pid, { wait: true });
    return true;
}
/**
 * A `runSupervisedSingleProcess` for one provider: every process it starts inherits that provider's declared
 * sign-in/config variables (`CHILD_ENV_ALLOWLIST.providers[provider]`) and no other provider's.
 */
function providerProcessRunner(provider) {
    const inheritEnv = (0, child_env_1.providerEnvNames)(provider);
    return (spec) => runSupervisedSingleProcess({ ...spec, inheritEnv: [...inheritEnv, ...(spec.inheritEnv ?? [])] });
}
/**
 * Runs a command to completion, streaming stdout/stderr lines, and guarantees
 * 100% headless execution (`windowsHide: true`, no console window popups) and
 * deterministic process tree termination in all exit/timeout/abort paths.
 */
async function runSupervisedSingleProcess(spec) {
    try {
        return await superviseProcess(spec);
    }
    finally {
        // e.g. a temp file holding a long prompt: gone once the process has ended, however it ended
        spec.cleanup?.();
    }
}
async function superviseProcess(spec) {
    const maxOutput = spec.maxOutputBytes ?? 4 * 1024 * 1024;
    const maxLine = spec.maxLineBytes ?? 1024 * 1024;
    if (![maxOutput, maxLine].every(v => Number.isSafeInteger(v) && v > 0))
        throw new Error('Invalid output limit');
    const startTime = Date.now();
    assertTestExecutable(spec.executable);
    const { command, finalArgs, useShell } = resolveSpawnInvocation(spec.executable, spec.args);
    assertTestResolved(spec.executable, command, finalArgs);
    // Never the engine's own environment: OS basics, the provider's declared variables, and the keys given explicitly
    const mergedEnv = (0, child_env_1.buildChildEnv)(spec.env, spec.inheritEnv);
    const contained = (0, contained_context_1.currentContainedExecution)();
    if (contained) {
        if (useShell)
            throw new Error('Contained execution requires a direct executable');
        const launched = await (0, windows_job_1.launchWindowsJob)(command, finalArgs, { cwd: spec.cwd || process.cwd(), env: mergedEnv });
        if (launched.status !== 'started') {
            contained.observations.push({ status: 'unknown', executionId: launched.executionId, coverage: 'windows-job' });
            throw new Error('Contained process launch outcome is unknown');
        }
        contained.launched++;
        spec.onSpawn?.(launched.pid);
        let stdout = '', stderr = '', lineBuffer = '';
        let outputError;
        const failOutput = (error) => { if (!outputError) {
            outputError = error instanceof Error ? error : new Error(String(error));
            void launched.cancel();
        } };
        launched.guardian.stdout.setEncoding('utf8');
        launched.guardian.stdout.on('data', (chunk) => { if (outputError)
            return; try {
            if (Buffer.byteLength(stdout) + Buffer.byteLength(chunk) > maxOutput)
                throw new Error('CLI output limit exceeded');
            stdout += chunk;
            spec.onStdout?.(chunk);
            if (spec.onLine) {
                lineBuffer += chunk;
                const lines = lineBuffer.split(/\r?\n/);
                lineBuffer = lines.pop() ?? '';
                if (Buffer.byteLength(lineBuffer) > maxLine || lines.some(line => Buffer.byteLength(line) > maxLine))
                    throw new Error('CLI output limit exceeded');
                for (const line of lines)
                    if (line.trim())
                        spec.onLine(line);
            }
        }
        catch (error) {
            failOutput(error);
        } });
        launched.guardian.stderr.setEncoding('utf8');
        launched.guardian.stderr.on('data', (chunk) => { if (outputError)
            return; try {
            if (Buffer.byteLength(stderr) + Buffer.byteLength(chunk) > maxOutput)
                throw new Error('CLI output limit exceeded');
            stderr += chunk;
            spec.onStderr?.(chunk);
        }
        catch (error) {
            failOutput(error);
        } });
        let stopped = false;
        const onAbort = () => { stopped = true; void launched.cancel(); };
        if (spec.signal?.aborted)
            onAbort();
        else
            spec.signal?.addEventListener('abort', onAbort, { once: true });
        const timer = spec.timeoutMs && spec.timeoutMs > 0 ? setTimeout(onAbort, spec.timeoutMs) : undefined;
        if (spec.stdinText !== undefined) {
            launched.guardian.stdin.end(spec.stdinText, 'utf8', () => spec.onInputSubmitted?.());
        }
        else
            launched.guardian.stdin.end();
        const observation = await launched.completion;
        contained.observations.push(observation);
        if (timer)
            clearTimeout(timer);
        spec.signal?.removeEventListener('abort', onAbort);
        if (lineBuffer.trim())
            spec.onLine?.(lineBuffer);
        if (observation.status !== 'empty')
            throw new Error('Contained process exit is unconfirmed');
        if (outputError)
            throw outputError;
        if (stopped)
            throw new Error('Contained process stopped');
        return { stdout, stderr, exitCode: observation.exitCode, durationMs: Date.now() - startTime, killedCleanly: true, pid: launched.pid };
    }
    const hasStdinPayload = spec.stdinText !== undefined;
    return new Promise((resolve, reject) => {
        let child;
        try {
            child = (0, child_process_1.spawn)(command, finalArgs, {
                cwd: spec.cwd || process.cwd(),
                env: mergedEnv,
                shell: useShell,
                windowsHide: true,
                detached: process.platform !== 'win32',
                // When no stdinText is provided, set stdin to 'ignore' (EOF) so CLIs never block waiting for interactive input
                stdio: [hasStdinPayload ? 'pipe' : 'ignore', 'pipe', 'pipe'],
            });
        }
        catch (err) {
            reject(err);
            return;
        }
        const pid = child.pid;
        if (pid)
            spec.onSpawn?.(pid, () => child.exitCode === null && child.signalCode === null);
        let stdout = '';
        let stderr = '';
        let lineBuffer = '';
        let settled = false;
        let stdinWriteError;
        let timeoutHandle;
        let streamsClosed = false;
        const stopper = new stop_contract_1.ChildStopper(child, { graceMs: spec.stopGraceMs });
        /** `stop` = the process is being stopped (abort, timeout): run the stop contract before settling. */
        const cleanupAndFinish = async (exitCode, err, stop) => {
            if (settled)
                return;
            settled = true;
            if (timeoutHandle)
                clearTimeout(timeoutHandle);
            if (!err && lineBuffer.trim() && spec.onLine) {
                try {
                    spec.onLine(lineBuffer);
                }
                catch (error) {
                    err = error instanceof Error ? error : new Error(String(error));
                }
                lineBuffer = '';
            }
            if (stop) {
                // The one stop contract: stop request, grace period, hard kill of the tree, one `stopped` event. It resolves
                // only after the process has exited, so a cancelled turn settles after its process is gone.
                const report = stop.onStopped;
                await stopper.stop({
                    ...stop,
                    onStopped: (event) => {
                        for (const listener of [spec.onStopped, report]) {
                            try {
                                listener?.(event);
                            }
                            catch {
                                // a listener's failure must not undo a finished stop
                            }
                        }
                    },
                });
                // give the output pipes a moment to drain (bounded)
                if (pid && !streamsClosed) {
                    await new Promise((done) => {
                        const giveUp = setTimeout(done, 2000);
                        child.once('close', () => {
                            clearTimeout(giveUp);
                            done();
                        });
                    });
                }
            }
            else {
                // The process ended by itself: remove anything it left running
                (0, stop_contract_1.sweepProcessGroup)(pid);
            }
            const killedCleanly = true;
            const durationMs = Date.now() - startTime;
            if (err) {
                reject(err);
            }
            else {
                resolve({
                    stdout,
                    stderr,
                    exitCode,
                    durationMs,
                    killedCleanly,
                    pid,
                });
            }
        };
        if (spec.timeoutMs && spec.timeoutMs > 0) {
            timeoutHandle = setTimeout(() => {
                void cleanupAndFinish(null, new Error(`CLI process timed out after ${spec.timeoutMs}ms: ${spec.executable}`), (0, stop_contract_1.stopCallFor)(spec.signal, 'timeout', spec.stopGraceMs));
            }, spec.timeoutMs);
        }
        if (spec.signal) {
            const onAbort = () => void cleanupAndFinish(null, new Error('CLI process aborted via AbortSignal'), (0, stop_contract_1.stopCallFor)(spec.signal, undefined, spec.stopGraceMs));
            if (spec.signal.aborted) {
                onAbort();
                return;
            }
            spec.signal.addEventListener('abort', onAbort, { once: true });
        }
        child.stdout?.setEncoding('utf8');
        child.stdout?.on('data', (chunk) => {
            if (settled)
                return;
            try {
                if (Buffer.byteLength(stdout) + Buffer.byteLength(chunk) > maxOutput)
                    throw new Error('CLI output limit exceeded');
                stdout += chunk;
                spec.onStdout?.(chunk);
                if (spec.onLine) {
                    lineBuffer += chunk;
                    const lines = lineBuffer.split(/\r?\n/);
                    lineBuffer = lines.pop() ?? '';
                    if (Buffer.byteLength(lineBuffer) > maxLine || lines.some(line => Buffer.byteLength(line) > maxLine))
                        throw new Error('CLI output limit exceeded');
                    for (const line of lines) {
                        if (line.trim().length > 0) {
                            spec.onLine(line);
                        }
                    }
                }
            }
            catch (error) {
                void cleanupAndFinish(null, error instanceof Error ? error : new Error(String(error)), { reason: 'stop', graceMs: spec.stopGraceMs });
            }
        });
        child.stderr?.setEncoding('utf8');
        child.stderr?.on('data', (chunk) => {
            if (settled)
                return;
            try {
                if (Buffer.byteLength(stderr) + Buffer.byteLength(chunk) > maxOutput)
                    throw new Error('CLI output limit exceeded');
                stderr += chunk;
                spec.onStderr?.(chunk);
            }
            catch (error) {
                void cleanupAndFinish(null, error instanceof Error ? error : new Error(String(error)), { reason: 'stop', graceMs: spec.stopGraceMs });
            }
        });
        child.on('error', (err) => {
            void cleanupAndFinish(null, err);
        });
        child.on('close', (code) => {
            streamsClosed = true;
            void cleanupAndFinish(code, stdinWriteError);
        });
        if (hasStdinPayload && child.stdin) {
            child.stdin.on('error', error => { stdinWriteError = error; });
            child.stdin.once('finish', () => { if (!stdinWriteError)
                spec.onInputSubmitted?.(); });
            child.stdin.end(spec.stdinText, 'utf8');
        }
    });
}
/**
 * Persistent Live Stdio Process Pipe for Conversational sessions that stay open
 * across turns (strictly headless with windowsHide: true).
 */
class PersistentStdioProcess {
    executable;
    args;
    cwd;
    env;
    options;
    child;
    lineListeners = new Set();
    stderrListeners = new Set();
    closed = false;
    lineBuffer = '';
    exited = false;
    exitWaiters = [];
    exitListeners = new Set();
    stopper;
    stopping;
    outputFailure;
    /**
     * @param env keys explicitly given to this session (the build's or member's `env`); they always reach the child
     * @param options.inheritEnv parent variables the driver declares this CLI needs (see `CHILD_ENV_ALLOWLIST`)
     * @param options.stopGraceMs grace period of the stop contract for this process (default 3000)
     */
    constructor(executable, args, cwd, env, options = {}) {
        this.executable = executable;
        this.args = args;
        this.cwd = cwd;
        this.env = env;
        this.options = options;
    }
    start() {
        if (this.child || this.closed)
            return;
        const maxLine = this.options.maxLineBytes ?? 1024 * 1024;
        const maxChunk = this.options.maxChunkBytes ?? 4 * 1024 * 1024;
        if (![maxLine, maxChunk].every(v => Number.isSafeInteger(v) && v > 0))
            throw new Error('Invalid output limit');
        assertTestExecutable(this.executable);
        const { command, finalArgs, useShell } = resolveSpawnInvocation(this.executable, this.args);
        assertTestResolved(this.executable, command, finalArgs);
        this.child = (0, child_process_1.spawn)(command, finalArgs, {
            cwd: this.cwd,
            // Never the engine's own environment: OS basics, the provider's declared variables, and the keys given explicitly
            env: (0, child_env_1.buildChildEnv)(this.env, this.options.inheritEnv),
            shell: useShell,
            windowsHide: true,
            detached: process.platform !== 'win32',
            stdio: ['pipe', 'pipe', 'pipe'],
        });
        this.stopper = new stop_contract_1.ChildStopper(this.child, { graceMs: this.options.stopGraceMs });
        const failOutput = (error) => {
            if (this.outputFailure)
                return;
            this.outputFailure = error instanceof Error ? error : new Error(String(error));
            void this.stop({ reason: 'stop', graceMs: this.options.stopGraceMs });
        };
        this.child.stdout?.setEncoding('utf8');
        this.child.stdout?.on('data', (chunk) => {
            if (this.outputFailure)
                return;
            try {
                if (Buffer.byteLength(chunk) > maxChunk)
                    throw new Error('CLI output limit exceeded');
                this.lineBuffer += chunk;
                const lines = this.lineBuffer.split(/\r?\n/);
                this.lineBuffer = lines.pop() ?? '';
                if (Buffer.byteLength(this.lineBuffer) > maxLine || lines.some(line => Buffer.byteLength(line) > maxLine))
                    throw new Error('CLI output limit exceeded');
                for (const line of lines) {
                    if (line.trim().length > 0) {
                        for (const listener of this.lineListeners) {
                            listener(line);
                        }
                    }
                }
            }
            catch (error) {
                failOutput(error);
            }
        });
        this.child.stderr?.setEncoding('utf8');
        this.child.stderr?.on('data', (chunk) => {
            if (this.outputFailure)
                return;
            try {
                if (Buffer.byteLength(chunk) > maxChunk)
                    throw new Error('CLI output limit exceeded');
                for (const listener of this.stderrListeners) {
                    listener(chunk);
                }
            }
            catch (error) {
                failOutput(error);
            }
        });
        const markExited = () => {
            this.closed = true;
            this.exited = true;
            for (const waiter of this.exitWaiters.splice(0))
                waiter();
            for (const listener of Array.from(this.exitListeners))
                listener();
            this.exitListeners.clear();
        };
        this.child.on('close', markExited);
        // A binary that cannot be started emits 'error' and never 'close'
        this.child.on('error', markExited);
        // Writing to a process that has just died must not crash the host; the turn fails through its own path
        this.child.stdin?.on('error', () => undefined);
    }
    /** Resolves once the process has exited (at once when it never started or is already gone). Bounded by `maxWaitMs`. */
    waitForExit(maxWaitMs = 5000) {
        if (!this.child || this.exited)
            return Promise.resolve();
        return new Promise((resolve) => {
            const giveUp = setTimeout(resolve, maxWaitMs);
            this.exitWaiters.push(() => {
                clearTimeout(giveUp);
                resolve();
            });
        });
    }
    /** Calls `listener` once when the process is gone (at once when it already is). Returns a way to stop listening. */
    onExit(listener) {
        if (!this.child || this.exited) {
            listener();
            return () => undefined;
        }
        this.exitListeners.add(listener);
        return () => this.exitListeners.delete(listener);
    }
    isAlive() {
        return Boolean(this.child && !this.closed && this.child.exitCode === null);
    }
    getOutputFailure() { return this.outputFailure; }
    getPid() {
        return this.child?.pid;
    }
    writeLine(line) {
        if (!this.child?.stdin || this.closed) {
            throw new Error('Persistent CLI process is not open');
        }
        const single = line.replace(/\r?\n$/, '').replace(/\r?\n/g, ' ');
        this.child.stdin.write(`${single}\n`, 'utf8');
    }
    onLine(listener) {
        this.lineListeners.add(listener);
        return () => this.lineListeners.delete(listener);
    }
    onStderr(listener) {
        this.stderrListeners.add(listener);
        return () => this.stderrListeners.delete(listener);
    }
    /**
     * Stops the process by the stop contract: stdin is closed (the live pipe's polite stop; plus SIGTERM to the group
     * on macOS/Linux), it gets the grace period, then its whole tree is killed. Resolves after the process has exited
     * with the one `stopped` event; a second call returns the same promise and reports nothing more.
     */
    stop(call = {}) {
        this.closed = true;
        if (!this.stopping) {
            this.stopping = this.stopper
                ? this.stopper.stop({ reason: 'close', ...call })
                : Promise.resolve({
                    // never started: there is no process to stop
                    reason: call.reason || 'close',
                    outcome: 'graceful',
                    exited: true,
                    exitCode: null,
                    signal: null,
                    graceMs: 0,
                    durationMs: 0,
                });
        }
        return this.stopping;
    }
    /** Kills the process tree immediately (`graceMs: 0`) and resolves once it has exited. */
    async kill() {
        await this.stop({ reason: 'close', graceMs: 0 });
    }
}
exports.PersistentStdioProcess = PersistentStdioProcess;
//# sourceMappingURL=process-supervisor.js.map