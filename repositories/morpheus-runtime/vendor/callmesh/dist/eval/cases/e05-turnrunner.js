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
exports.e05 = void 0;
const stop_contract_1 = require("../../process/stop-contract");
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const router_1 = require("../../router");
const room_manager_1 = require("../../rooms/room-manager");
const surface_1 = require("../../surface");
const session_store_1 = require("../../operators/session-store");
const process_supervisor_1 = require("../../process/process-supervisor");
const member_liveness_1 = require("../../rooms/member-liveness");
/**
 * E5 (step 6, roxy:P3): one TurnRunner behind the SDK path (router.openSession + session.send) and the room path
 * (RoomManager -> createRoomAgentTurn -> router.openSession + session.send).
 *
 * Both paths are driven against the same fake provider (a live-stdin kind that takes a steer, a one-shot kind that
 * does not). Each runs the same four things; every comparison is between the two paths, so a divergence is named.
 *   (a) the runner seam: src/core/turn-runner.ts exports `TurnRunner` (a class; its run/execute method is counted) or
 *       `runTurn` (a function). Both paths must go through it: the count after the SDK turns and after the room turns
 *       is each >= the number of turns driven on that path
 *   (b) mid-turn steer: live driver -> 'injected', one-shot driver -> 'restarted', the same word on both paths.
 *       SDK path: router.steerSession(sessionId, text) answers { mode } with that word; room path: room.steer().outcome
 *   (c) noHooks: the build the driver's session was opened with has the same noHooks value on both paths
 *   (d) progress: a turn's progress events reach the caller on the SDK path too, in the room's ProgressEvent shape
 *       { seq, member, kind, text, at }. Seam: TurnInput.onProgress(event) on session.send({ userInput, onProgress })
 *   (e) cancel: cancelling a running turn (SDK: router.cancelSessionTurn; room: the post's AbortSignal) leaves no
 *       live process, and the turn ends as cancelled on both paths
 * Fake processes write their pid into the run's pid folder so the orphan sweep sees them.
 */
const LIVE_CHILD = `
const fs = require('fs'), path = require('path');
fs.mkdirSync(process.argv[1], { recursive: true });
fs.writeFileSync(path.join(process.argv[1], process.pid + '.json'), JSON.stringify({ pid: process.pid, startMs: Date.now(), role: 'e5-live' }));
const rl = require('readline').createInterface({ input: process.stdin });
let n = 0;
rl.on('line', (line) => { n++; console.log((n === 1 ? 'started:' : 'result:') + line); });
setInterval(() => {}, 1000);
`;
// hangs the first time it runs, answers at once the second time (a restart after a steer)
const SHOT_CHILD = `
const fs = require('fs'), path = require('path');
fs.mkdirSync(process.argv[1], { recursive: true });
fs.writeFileSync(path.join(process.argv[1], process.pid + '.json'), JSON.stringify({ pid: process.pid, startMs: Date.now(), role: 'e5-shot' }));
console.log('working');
const flag = path.join(process.argv[1], process.argv[2] + '.flag');
if (fs.existsSync(flag)) { console.log('again'); process.exit(0); }
fs.writeFileSync(flag, '1');
setInterval(() => {}, 1000);
`;
function result(build, turn, text) {
    return {
        provider: build.provider, buildId: build.id, mode: 'conversational', turnNumber: turn.turnNumber, text, rawStdout: text, rawStderr: '',
        events: [], exitCode: 0, durationMs: 1, processKilled: false, mediaFiles: turn.mediaFiles, grantedDirs: turn.allowedDirs,
        commandSpec: { executable: process.execPath, args: [], cwd: turn.cwd },
    };
}
function fakeDriver(id, kind, probe, pidDir, tag) {
    const command = (bin, _b, turn) => ({ executable: bin, args: [], cwd: turn.cwd });
    return {
        provider: id,
        displayName: `Fake ${id}`,
        supportsToolless: true,
        async discover() {
            return { provider: id, installed: true, binaryPath: process.execPath, Platform: process.platform, searchedPaths: [] };
        },
        async checkAuth() {
            return { authenticated: true, detail: 'fake' };
        },
        buildSingleCallCommand: command,
        buildConversationalTurnCommand: command,
        async executeSingleCall(b, t) {
            return result(b, t, 'one-off');
        },
        createSession(build) {
            probe.builds.push(build);
            let turns = 0;
            let closed = false;
            let proc;
            const base = {
                sessionId: `fake-${id}-${Math.random().toString(36).slice(2)}`,
                provider: id,
                build,
                getProviderSessionId: () => 'fake-provider-session',
                getTurnCount: () => turns,
                isClosed: () => closed,
            };
            const announce = (input) => input.onEvent?.({ provider: id, type: 'tool_use', text: 'reading the notes', raw: {} });
            if (kind === 'oneshot') {
                return {
                    ...base,
                    supportsMidRunInput: false,
                    midRunInputReason: 'fake one-shot process: stdin is not connected',
                    async sendTurn(turn, input) {
                        announce(input);
                        const res = await (0, process_supervisor_1.runSupervisedSingleProcess)({
                            executable: process.execPath,
                            args: ['-e', SHOT_CHILD, pidDir, tag],
                            signal: input.signal,
                            onSpawn: (pid) => {
                                probe.pids.push(pid);
                                probe.started++;
                            },
                        });
                        turns++;
                        return result(build, turn, res.stdout);
                    },
                    async close() {
                        closed = true;
                    },
                };
            }
            return {
                ...base,
                supportsMidRunInput: true,
                midRunInputReason: 'fake live process: stdin stays open',
                async sendTurn(turn, input) {
                    announce(input);
                    proc = new process_supervisor_1.PersistentStdioProcess(process.execPath, ['-e', LIVE_CHILD, pidDir], process.cwd());
                    proc.start();
                    const live = proc;
                    probe.pids.push(live.getPid());
                    const text = await new Promise((resolve, reject) => {
                        const off = live.onLine((line) => {
                            probe.heard.push(line);
                            if (line.startsWith('started:'))
                                probe.started++;
                            if (line.startsWith('result:')) {
                                off();
                                resolve(line.slice('result:'.length));
                            }
                        });
                        input.signal?.addEventListener('abort', () => {
                            off();
                            void live.kill().then(() => reject(new Error('CLI process aborted via AbortSignal')));
                        }, { once: true });
                        live.writeLine(turn.userPromptWithMedia);
                    });
                    await live.kill();
                    turns++;
                    return result(build, turn, text);
                },
                writeMidRunInput(text) {
                    if (!proc || !proc.isAlive())
                        throw new Error('no live process');
                    proc.writeLine(text);
                },
                async close() {
                    closed = true;
                    await proc?.kill();
                },
            };
        },
    };
}
const trace = (...a) => { if (process.env.CALLMESH_EVAL_DEBUG)
    console.error('E5', Date.now() % 100000, ...a); };
const alive = (probe) => probe.pids.filter((p) => (0, member_liveness_1.pidExists)(p));
/** Never wait on the engine without a bound: a missing cancel or steer must fail the case, not hang it. */
async function bounded(p, ms, what) {
    let t;
    try {
        return await Promise.race([p, new Promise((_, rej) => { t = setTimeout(() => rej(new Error(`${what}: no answer in ${ms} ms`)), ms); })]);
    }
    finally {
        if (t)
            clearTimeout(t);
    }
}
const keysOf = (e) => Object.keys(e).sort().join(',');
async function sdkRun(ctx, kind, label) {
    const probe = { pids: [], started: 0, builds: [], heard: [] };
    const obs = { progress: [], pidsAlive: [] };
    const driverKind = kind === 'live' ? 'live' : 'oneshot';
    const router = new router_1.CallmeshRouter({ extensions: false });
    router.registerProvider(fakeDriver(`fake${driverKind}`, driverKind, probe, ctx.pidDir, `sdk-${label}`));
    try {
        const session = await bounded(router.openSession({ id: `sdk-${label}`, provider: `fake${driverKind}`, mode: 'conversational', autoGrantPermissions: false }, { cd: ctx.mkdir(`sdk-${label}`) }), 2_000, 'SDK openSession');
        const turn = session.send({ userInput: 'work', onProgress: (e) => obs.progress.push(e) }).then((r) => ({ ok: true, r }), (e) => ({ ok: false, e }));
        await (0, harness_1.waitFor)(() => probe.started > 0, 2_000);
        trace('sdk started', label, probe.started);
        obs.noHooks = probe.builds[0]?.noHooks === true;
        if (kind === 'cancel') {
            const c = await bounded(Promise.resolve(router.cancelSessionTurn(session.sessionId)), 1_000, 'SDK cancel');
            const end = await bounded(turn, 1_000, 'SDK turn after cancel');
            obs.cancelledEnd = c.cancelled === true && !end.ok && /abort|cancel|stop/i.test(end.e.message);
        }
        else {
            const s = (await bounded(Promise.resolve(router.steerSession(session.sessionId, 'steer text')), 1_000, 'SDK steer'));
            obs.steer = String(s.outcome ?? s.mode);
            if (obs.steer === 'injected')
                await bounded(turn, 1_000, 'SDK turn after steer');
            else {
                await bounded(Promise.resolve(router.cancelSessionTurn(session.sessionId)), 1_000, 'SDK cancel'); // end it; the outcome is what is observed
                await bounded(turn, 1_000, 'SDK turn after cancel');
            }
        }
    }
    catch (err) {
        obs.error = err.message;
    }
    finally {
        await bounded(Promise.resolve(router.closeAllSessions()), 1_000, 'closeAllSessions').catch(() => undefined);
    }
    obs.pidsAlive = alive(probe);
    trace('done', label, obs.error ?? '');
    // reported above as (e); killed here so the run's own orphan sweep does not count them twice
    await Promise.all(obs.pidsAlive.map((pid) => (0, stop_contract_1.hardKillTree)(pid)));
    return obs;
}
async function roomRun(ctx, kind, label) {
    const probe = { pids: [], started: 0, builds: [], heard: [] };
    const obs = { progress: [], pidsAlive: [] };
    const driverKind = kind === 'live' ? 'live' : 'oneshot';
    const router = new router_1.CallmeshRouter({ extensions: false });
    router.registerProvider(fakeDriver(`fake${driverKind}`, driverKind, probe, ctx.pidDir, `room-${label}`));
    const dir = ctx.mkdir(`room-${label}`);
    const mgr = new room_manager_1.RoomManager({
        stateDir: path.join(dir, 'rooms'),
        agentTurn: (0, surface_1.createRoomAgentTurn)(router, new session_store_1.PersistentSessionStore(path.join(dir, 'sessions'))),
        onProgress: (_room, e) => void obs.progress.push(e),
    });
    try {
        const room = mgr.create({
            name: `e5-${label}`, principals: ['eve'], sharedCwd: true, cd: ctx.mkdir(`cd-${label}`), supervisor: { enabled: false },
            members: [{ name: 'ann', provider: `fake${driverKind}` }],
        });
        const abort = new AbortController();
        const post = mgr.post(room.id, { from: 'eve', text: '@ann work', signal: abort.signal }).then((r) => ({ ok: true, r }), (e) => ({ ok: false, e }));
        await (0, harness_1.waitFor)(() => probe.started > 0, 2_000);
        trace('room started', label, probe.started);
        obs.noHooks = probe.builds[0]?.noHooks === true;
        if (kind === 'cancel') {
            abort.abort();
            const end = await bounded(post, 1_000, 'room turn after cancel');
            obs.cancelledEnd = end.ok ? end.r.stoppedBy === 'cancelled' : /abort|cancel|stop/i.test(end.e.message);
        }
        else {
            const s = await mgr.steer(room.id, { from: 'eve', to: 'ann', text: 'steer text', waitMs: 1_000 });
            obs.steer = s.outcome;
            if (kind === 'oneshot')
                await (0, harness_1.waitFor)(() => probe.pids.length > 1, 1_000); // the restarted run
            const end = await Promise.race([post, new Promise((r) => setTimeout(() => r(null), 1_000))]);
            if (end === null)
                abort.abort();
            await bounded(post, 1_000, 'room turn after abort');
        }
    }
    catch (err) {
        obs.error = err.message;
    }
    finally {
        await bounded(Promise.resolve(router.closeAllSessions()), 1_000, 'closeAllSessions').catch(() => undefined);
    }
    obs.pidsAlive = alive(probe);
    trace('done', label, obs.error ?? '');
    // reported above as (e); killed here so the run's own orphan sweep does not count them twice
    await Promise.all(obs.pidsAlive.map((pid) => (0, stop_contract_1.hardKillTree)(pid)));
    return obs;
}
/** Counts every call into the runner's method or function; returns the counter and an undo. */
function countRunner(mod) {
    let n = 0;
    const undo = [];
    const proto = mod.TurnRunner?.prototype;
    if (proto) {
        for (const name of ['run', 'runTurn', 'execute', 'send', 'start']) {
            const orig = proto[name];
            if (typeof orig !== 'function')
                continue;
            proto[name] = function (...a) {
                n++;
                return orig.apply(this, a);
            };
            undo.push(() => (proto[name] = orig));
        }
    }
    if (typeof mod.runTurn === 'function') {
        const orig = mod.runTurn;
        try {
            mod.runTurn = (...a) => {
                n++;
                return orig(...a);
            };
            undo.push(() => (mod.runTurn = orig));
        }
        catch {
            /* a read-only export cannot be counted */
        }
    }
    if (!undo.length)
        return undefined;
    return { calls: () => n, undo: () => undo.forEach((u) => u()) };
}
exports.e05 = {
    id: 'E5',
    step: 6,
    title: 'one TurnRunner: SDK and room turns share cancel, noHooks, progress and steer outcomes',
    timeoutMs: 15_000,
    async run(ctx) {
        const problems = [];
        let counter;
        try {
            const mod = (0, seams_1.requireSeam)('core/turn-runner', 6);
            if (!mod.TurnRunner && typeof mod.runTurn !== 'function')
                problems.push("(a) src/core/turn-runner.ts exports neither TurnRunner nor runTurn");
            else {
                counter = countRunner(mod);
                if (!counter)
                    problems.push('(a) turn-runner exports no countable run/execute method or runTurn function');
            }
        }
        catch (err) {
            problems.push(err instanceof harness_1.SeamMissing ? `(a) ${err.message}` : `(a) turn-runner failed to load: ${err.message.slice(0, 80)}`);
        }
        const labels = ['live', 'oneshot', 'cancel'];
        let sdk;
        let room;
        let sdkCalls = 0;
        let roomCalls = 0;
        try {
            sdk = await Promise.all(labels.map((k) => sdkRun(ctx, k, k)));
            sdkCalls = counter?.calls() ?? 0;
            room = await Promise.all(labels.map((k) => roomRun(ctx, k, k)));
            roomCalls = (counter?.calls() ?? 0) - sdkCalls;
        }
        finally {
            counter?.undo();
        }
        if (counter) {
            if (sdkCalls < labels.length)
                problems.push(`(a) the SDK path went through the runner ${sdkCalls} time(s) for ${labels.length} turns`);
            if (roomCalls < labels.length)
                problems.push(`(a) the room path went through the runner ${roomCalls} time(s) for ${labels.length} turns`);
        }
        labels.forEach((k, i) => {
            const s = sdk[i];
            const r = room[i];
            if (s.error)
                problems.push(`SDK ${k} run threw: ${s.error.slice(0, 80)}`);
            if (r.error)
                problems.push(`room ${k} run threw: ${r.error.slice(0, 80)}`);
            if (s.pidsAlive.length || r.pidsAlive.length)
                problems.push(`(e) ${k}: ${s.pidsAlive.length + r.pidsAlive.length} process(es) still alive after the turn`);
            if (k !== 'cancel') {
                const want = k === 'live' ? 'injected' : 'restarted';
                if (s.steer !== want)
                    problems.push(`(b) SDK ${k} steer outcome '${s.steer}', expected '${want}'`);
                if (r.steer !== want)
                    problems.push(`(b) room ${k} steer outcome '${r.steer}', expected '${want}'`);
                if (s.steer !== r.steer)
                    problems.push(`(b) ${k} steer: SDK says '${s.steer}', room says '${r.steer}'`);
            }
            else {
                if (!s.cancelledEnd)
                    problems.push('(e) SDK cancel did not end the turn as cancelled');
                if (!r.cancelledEnd)
                    problems.push('(e) room cancel did not end the turn as cancelled');
            }
            if (s.noHooks !== r.noHooks)
                problems.push(`(c) ${k}: noHooks is ${s.noHooks} on the SDK path and ${r.noHooks} on the room path`);
        });
        // (d) progress: the SDK path emits too, in the room's shape
        const sdkProgress = sdk.flatMap((o) => o.progress);
        const roomProgress = room.flatMap((o) => o.progress);
        if (!roomProgress.length)
            problems.push('(d) the room path emitted no progress event');
        if (!sdkProgress.length)
            problems.push('(d) the SDK path emitted no progress event (seam: TurnInput.onProgress)');
        else if (roomProgress.length && keysOf(sdkProgress[0]) !== keysOf(roomProgress[0])) {
            problems.push(`(d) progress shape differs: SDK {${keysOf(sdkProgress[0])}} vs room {${keysOf(roomProgress[0])}}`);
        }
        const left = (0, harness_1.trackedPids)(ctx.pidDir).filter((p) => /^e5-/.test(p.role) && (0, member_liveness_1.pidExists)(p.pid));
        if (left.length)
            problems.push(`${left.length} fake process(es) left behind`);
        // reported above; killed here (with their trees) so the run's orphan sweep does not count them again
        await Promise.all((0, harness_1.trackedPids)(ctx.pidDir).filter((p) => (0, member_liveness_1.pidExists)(p.pid)).map((p) => (0, stop_contract_1.hardKillTree)(p.pid)));
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return 'both paths share the runner, steer words, noHooks, progress shape and cancel';
    },
};
//# sourceMappingURL=e05-turnrunner.js.map