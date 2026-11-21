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
exports.sleep = exports.SeamMissing = exports.EvalFailure = exports.FAKE_CLI_PATH = void 0;
exports.check = check;
exports.tmpDir = tmpDir;
exports.rmrf = rmrf;
exports.waitFor = waitFor;
exports.trackedPids = trackedPids;
exports.orphans = orphans;
exports.createContext = createContext;
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const fake_cli_1 = require("./fake-cli");
const stop_contract_1 = require("../process/stop-contract");
const member_liveness_1 = require("../rooms/member-liveness");
/** The compiled fake binary next to this file. */
exports.FAKE_CLI_PATH = path.join(__dirname, 'fake-cli.js');
/** A case failure with the reason the run prints. */
class EvalFailure extends Error {
    constructor(message) {
        super(message);
        this.name = 'EvalFailure';
    }
}
exports.EvalFailure = EvalFailure;
function check(cond, reason) {
    if (!cond)
        throw new EvalFailure(reason);
}
/** An engine seam a case needs that the engine does not have yet: the case fails naming it. */
class SeamMissing extends EvalFailure {
    constructor(seam, step) {
        super(`seam missing (step ${step}): ${seam}`);
        this.name = 'SeamMissing';
    }
}
exports.SeamMissing = SeamMissing;
function tmpDir(prefix) {
    return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}
function rmrf(dir) {
    try {
        fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 50 });
    }
    catch {
        /* best effort */
    }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
exports.sleep = sleep;
/** Waits until fn() is truthy or timeoutMs passes; returns the last value. */
async function waitFor(fn, timeoutMs, everyMs = 5) {
    const deadline = Date.now() + timeoutMs;
    for (;;) {
        const v = fn();
        if (v || Date.now() >= deadline)
            return v;
        await (0, exports.sleep)(everyMs);
    }
}
/** Pids written by fake processes under pidDir. */
function trackedPids(pidDir) {
    if (!fs.existsSync(pidDir))
        return [];
    const out = [];
    for (const f of fs.readdirSync(pidDir)) {
        if (!f.endsWith('.json'))
            continue;
        try {
            out.push(JSON.parse(fs.readFileSync(path.join(pidDir, f), 'utf8')));
        }
        catch {
            /* a file being written */
        }
    }
    return out;
}
/** Live fake processes left under pidDir. */
function orphans(pidDir) {
    return trackedPids(pidDir).map((p) => p.pid).filter((pid) => (0, member_liveness_1.pidExists)(pid));
}
function createContext(root, runPidDir, caseId) {
    const dir = tmpDir(`callmesh-eval-${caseId.toLowerCase()}-`);
    const started = Date.now();
    const deferred = [];
    const children = [];
    const spawnFake = (controls, opts = {}) => {
        const child = (0, child_process_1.spawn)(process.execPath, [exports.FAKE_CLI_PATH, ...(0, fake_cli_1.fakeCliArgs)({ pidDir: runPidDir, ...controls })], {
            cwd: opts.cwd ?? dir,
            env: opts.env ?? process.env,
            stdio: ['pipe', 'pipe', 'pipe'],
            windowsHide: true,
        });
        children.push(child);
        child.stdin.on('error', () => { });
        child.stdin.end(opts.stdin ?? '');
        return child;
    };
    const fakeAgentTurn = (controlsFor) => {
        const spawned = [];
        const fn = (async (req) => {
            const controls = controlsFor ? controlsFor(req.member.name, req.prompt) : {};
            const startMs = Date.now();
            const child = spawnFake({ role: req.member.name, ...controls }, { stdin: req.prompt, cwd: req.member.cwd || dir });
            spawned.push({ member: req.member.name, pid: child.pid, startMs, child });
            // seam (step 3, R6): the engine learns the child's identity at spawn. Passed when the engine offers it.
            const onSpawn = req.onSpawn;
            if (typeof onSpawn === 'function')
                onSpawn({ pid: child.pid, startMs });
            let out = '';
            let err = '';
            child.stdout.on('data', (d) => {
                const s = d.toString('utf8');
                out += s;
                req.onOutput?.(s);
            });
            child.stderr.on('data', (d) => (err += d.toString('utf8')));
            const onAbort = () => void (0, stop_contract_1.hardKillTree)(child.pid);
            req.signal?.addEventListener('abort', onAbort, { once: true });
            const code = await new Promise((resolve) => child.once('exit', (c) => resolve(c)));
            req.signal?.removeEventListener('abort', onAbort);
            if (code === 0)
                return { text: out.trim(), status: 'ok' };
            return { text: out.trim(), status: 'error', error: `fake-cli exited ${code}: ${err.trim()}` };
        });
        fn.spawned = spawned;
        return fn;
    };
    return {
        root,
        dir,
        pidDir: runPidDir,
        mkdir(name) {
            const d = path.join(dir, name);
            fs.mkdirSync(d, { recursive: true });
            return d;
        },
        spawnFake,
        fakeAgentTurn,
        defer(fn) {
            deferred.push(fn);
        },
        elapsed: () => Date.now() - started,
        async cleanup() {
            for (const fn of deferred.reverse()) {
                try {
                    await fn();
                }
                catch {
                    /* a clean-up step must not hide the result */
                }
            }
            await Promise.all(children.filter((c) => c.exitCode === null && c.signalCode === null).map((c) => (0, stop_contract_1.hardKillTree)(c.pid, { wait: true })));
            rmrf(dir);
        },
    };
}
//# sourceMappingURL=harness.js.map