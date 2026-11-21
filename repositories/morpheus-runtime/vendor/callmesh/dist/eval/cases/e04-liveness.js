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
exports.e04 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const room_manager_1 = require("../../rooms/room-manager");
const stop_contract_1 = require("../../process/stop-contract");
function readLedger(file) {
    try {
        return fs
            .readFileSync(file, 'utf8')
            .split('\n')
            .filter(Boolean)
            .map((l) => JSON.parse(l));
    }
    catch {
        return [];
    }
}
function newManager(ctx, label, agentTurn, extra = {}) {
    const stateDir = ctx.mkdir(label);
    const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn, turnPollMs: 5, ...extra });
    return { mgr, stateDir };
}
async function partA(ctx, problems) {
    const fake = ctx.fakeAgentTurn(() => ({ hang: true }));
    const { mgr, stateDir } = newManager(ctx, 'die', fake);
    const room = mgr.create({ name: 'die', principals: ['eve'], supervisor: { enabled: false } });
    mgr.addMember(room.id, { name: 'ann', provider: 'claude' });
    const file = path.join(stateDir, room.id, 'messages.jsonl');
    let settled = false;
    let postError = '';
    const posting = mgr
        .post(room.id, { from: 'eve', text: '@ann work' })
        .catch((err) => {
        postError = err.message.slice(0, 60);
    })
        .then(() => {
        settled = true;
    });
    const seen = await (0, harness_1.waitFor)(() => fake.spawned[0], 3_000);
    if (!seen) {
        problems.push('(a) setup: the member turn never started a process');
        await mgr.close?.(room.id);
        await Promise.race([posting, (0, harness_1.sleep)(500)]);
        return;
    }
    await (0, harness_1.sleep)(30); // the engine has been told about the child by now
    const killedAt = Date.now();
    try {
        process.kill(seen.pid);
    }
    catch (err) {
        problems.push(`(a) setup: kill failed: ${err.message.slice(0, 60)}`);
    }
    const died = await (0, harness_1.waitFor)(() => readLedger(file).find((m) => m.kind === 'system' && m.meta?.memberDied === 'ann'), 250, 2);
    const diedMs = Date.now() - killedAt;
    if (!died)
        problems.push('(a) no memberDied within 250 ms of the kill (nobody watches the member process; seam: req.onSpawn)');
    else {
        const ledger = readLedger(file);
        const i = ledger.findIndex((m) => m.seq === died.seq);
        if (i > 0 && ledger[i].prevHash !== ledger[i - 1].hash)
            problems.push('(a) the memberDied message is not chained to its predecessor');
        if (diedMs > 250)
            problems.push(`(a) memberDied took ${diedMs} ms`);
    }
    const done = await (0, harness_1.waitFor)(() => settled, 1_000, 5);
    if (!done) {
        problems.push('(a) the waiting post() did not settle within 1 s of the kill');
        await (0, stop_contract_1.hardKillTree)(seen.pid);
        try {
            mgr.close(room.id);
        }
        catch {
            /* closing is only to release the waiter */
        }
        await Promise.race([posting, (0, harness_1.sleep)(1_000)]);
    }
    else if (postError && !died) {
        problems.push(`(a) post() settled with an error: ${postError}`);
    }
    try {
        if (!mgr.verify(room.id).ok)
            problems.push('(a) verify() is not ok after the member died');
    }
    catch (err) {
        problems.push(`(a) verify() threw: ${err.message.slice(0, 60)}`);
    }
}
/** Counts every process the engine starts through child_process while fn runs; returns the powershell ones. */
async function countPowershell(fn) {
    const cp = require('child_process');
    const names = ['spawn', 'spawnSync', 'execFile', 'execFileSync', 'exec', 'execSync', 'fork'];
    const originals = {};
    let powershell = 0;
    let all = 0;
    for (const n of names) {
        const orig = cp[n];
        if (typeof orig !== 'function')
            continue;
        originals[n] = orig;
        cp[n] = function (...args) {
            all++;
            const text = [args[0], ...(Array.isArray(args[1]) ? args[1] : [])].map(String).join(' ').toLowerCase();
            if (/powershell|pwsh/.test(text))
                powershell++;
            return orig.apply(this, args);
        };
    }
    try {
        const value = await fn();
        return { value, powershell, all };
    }
    finally {
        for (const n of Object.keys(originals))
            cp[n] = originals[n];
    }
}
async function partB(ctx, problems) {
    const startedAt = {};
    const turn = async (req) => {
        startedAt[req.member.name] = Date.now();
        return { text: `ok ${req.member.name}` };
    };
    const { mgr, stateDir } = newManager(ctx, 'reuse', turn, { turnWaitMs: 300 });
    const room = mgr.create({ name: 'reuse', principals: ['eve'], supervisor: { enabled: false } });
    mgr.addMember(room.id, { name: 'bob', provider: 'claude' });
    mgr.addMember(room.id, { name: 'ann', provider: 'claude' });
    // control: no lock file
    const c0 = Date.now();
    await mgr.post(room.id, { from: 'eve', text: '@bob go' });
    const control = (startedAt.bob ?? Date.now()) - c0;
    // planted: a live pid (this process) that is not the member's process
    const lockDir = path.join(stateDir, room.id, 'members');
    fs.mkdirSync(lockDir, { recursive: true });
    const lock = path.join(lockDir, 'ann.lock');
    fs.writeFileSync(lock, JSON.stringify({ pid: process.pid, startMs: 1, leaseUntilMs: Date.now() - 60_000, fence: 1 }));
    const p0 = Date.now();
    let postError = '';
    const run = await countPowershell(async () => {
        try {
            await mgr.post(room.id, { from: 'eve', text: '@ann go' });
        }
        catch (err) {
            postError = err.message.slice(0, 60);
        }
    });
    const planted = startedAt.ann === undefined ? undefined : startedAt.ann - p0;
    if (planted === undefined) {
        problems.push(`(b) the turn never started with a planted reused-pid ticket (the lock waits on a live pid)${postError ? `: ${postError}` : ''}`);
    }
    else if (planted - control > 20) {
        problems.push(`(b) turn started ${planted} ms after the post, control ${control} ms (over by ${planted - control} ms, limit 20)`);
    }
    if (run.powershell > 0)
        problems.push(`(b) ${run.powershell} powershell.exe process(es) spawned while reclaiming the ticket`);
    try {
        fs.unlinkSync(lock);
    }
    catch {
        /* reclaimed */
    }
}
exports.e04 = {
    id: 'E4',
    step: 3,
    title: 'liveness: the engine notices a dead member itself; a reused pid never blocks a turn',
    timeoutMs: 10_000,
    async run(ctx) {
        const problems = [];
        for (const part of [() => partA(ctx, problems), () => partB(ctx, problems)]) {
            try {
                await part();
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}`);
        return 'a killed member is recorded within 250 ms; a reused pid is reclaimed with no helper process';
    },
};
//# sourceMappingURL=e04-liveness.js.map