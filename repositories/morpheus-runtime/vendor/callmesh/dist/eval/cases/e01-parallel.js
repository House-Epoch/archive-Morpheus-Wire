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
exports.e01 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const harness_1 = require("../harness");
const room_manager_1 = require("../../rooms/room-manager");
/**
 * E1 (step 3, R6): parallel members really run in parallel, and holding the room lock stays short.
 *  (a) 5 agent members, one @all post, each turn a real fake process with delayMs 200: the round completes in
 *      < 600 ms wall, at most (and at least) 5 fake processes run at once, verify().ok, 5 chained replies
 *  (b) adding members into a room whose cd is a git repo holds the room ledger lock <= 50 ms per hold
 *  (c) src/tests/rooms-parallel.test.ts no longer asserts strict arrival order from sleep deltas
 *
 * Engine seams (step 3):
 *   new RoomManager({ ..., onLockHold: (roomId: string, ms: number, label: string) => void })
 *     called for every hold of the room ledger lock (the 'turn' scope lock), ms = how long it was held
 */
const MEMBERS = ['ann', 'ben', 'cy', 'dee', 'eli'];
async function partA(ctx, problems) {
    const fake = ctx.fakeAgentTurn((member) => ({ delayMs: 200, reply: `from ${member}` }));
    let running = 0;
    let maxRunning = 0;
    const counted = async (req) => {
        running++;
        maxRunning = Math.max(maxRunning, running);
        try {
            return await fake(req);
        }
        finally {
            running--;
        }
    };
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('par'), agentTurn: counted, turnPollMs: 5 });
    const room = mgr.create({
        name: 'par',
        principals: ['eve'],
        supervisor: { enabled: false },
        members: MEMBERS.map((name) => ({ name, provider: 'claude' })),
    });
    const t0 = Date.now();
    const res = await mgr.post(room.id, { from: 'eve', text: '@all go' });
    const wall = Date.now() - t0;
    if (wall >= 600)
        problems.push(`(a) the 5-member round took ${wall} ms (limit 600)`);
    if (maxRunning !== 5)
        problems.push(`(a) at most ${maxRunning} fake processes ran at once, expected 5`);
    if (res.replies.length !== 5)
        problems.push(`(a) ${res.replies.length} replies, expected 5`);
    const msgs = mgr.read(room.id, { limit: 100 });
    for (let i = 1; i < msgs.length; i++) {
        if (msgs[i].prevHash !== msgs[i - 1].hash) {
            problems.push(`(a) #${msgs[i].seq} is not chained to #${msgs[i - 1].seq}`);
            break;
        }
    }
    if (!mgr.verify(room.id).ok)
        problems.push('(a) verify() is not ok after the round');
}
function gitRepo(dir) {
    // two git calls, not six: on this box each git start costs ~100 ms
    const cfg = ['-c', 'user.email=eval@example.invalid', '-c', 'user.name=eval', '-c', 'commit.gpgsign=false'];
    (0, child_process_1.execFileSync)('git', ['init', '-q'], { cwd: dir, stdio: 'pipe', windowsHide: true });
    (0, child_process_1.execFileSync)('git', [...cfg, 'commit', '-q', '--allow-empty', '-m', 'init'], { cwd: dir, stdio: 'pipe', windowsHide: true });
}
async function partB(ctx, problems) {
    const repo = ctx.mkdir('repo');
    gitRepo(repo);
    const holds = [];
    const stateDir = ctx.mkdir('add');
    const mgr = new room_manager_1.RoomManager({
        stateDir,
        agentTurn: async () => ({ text: 'ok' }),
        turnPollMs: 5,
        // seam (step 3): every hold of the room ledger lock is reported
        onLockHold: (_roomId, ms, label) => holds.push({ ms, label }),
    });
    const room = mgr.create({ name: 'git', cd: repo, principals: ['eve'], supervisor: { enabled: false } });
    const durations = [];
    // two managers add into the same room at once: each add makes a worktree
    const other = new room_manager_1.RoomManager({
        stateDir,
        agentTurn: async () => ({ text: 'ok' }),
        turnPollMs: 5,
        onLockHold: (_roomId, ms, label) => holds.push({ ms, label }),
    });
    await Promise.all([
        [mgr, 'ann'],
        [other, 'ben'],
    ].map(async ([m, name]) => {
        const t = Date.now();
        try {
            await m.addMember(room.id, { name: name, provider: 'claude' });
        }
        catch (err) {
            problems.push(`(b) addMember ${name} threw: ${err.message.slice(0, 60)}`);
        }
        durations.push(Date.now() - t);
    }));
    const measured = `addMember took ${durations.join(' and ')} ms`;
    if (!holds.length)
        problems.push(`(b) no lock-hold reports (seam onLockHold); ${measured}`);
    else {
        const worst = holds.reduce((a, b) => (b.ms > a.ms ? b : a));
        if (worst.ms > 50)
            problems.push(`(b) the room lock was held ${worst.ms} ms (${worst.label}), limit 50; ${measured}`);
    }
}
function partC(ctx, problems) {
    const rel = path.join('src', 'tests', 'rooms-parallel.test.ts');
    let file = path.join(ctx.root, rel);
    if (!fs.existsSync(file) && fs.existsSync(path.join(process.cwd(), rel)))
        file = path.join(process.cwd(), rel); // a custom build folder
    let text = '';
    try {
        text = fs.readFileSync(file, 'utf8');
    }
    catch (err) {
        problems.push(`(c) cannot read rooms-parallel.test.ts: ${err.message.slice(0, 60)}`);
        return;
    }
    if (/arrival order, not mention order/.test(text) || /sleep\(\s*delays\[/.test(text)) {
        problems.push('(c) rooms-parallel.test.ts still asserts strict arrival order from sleep(delays[...]) deltas');
    }
}
exports.e01 = {
    id: 'E1',
    step: 3,
    title: 'parallel members: 5 real processes at once, short room-lock holds, no sleep-race test',
    timeoutMs: 10_000,
    async run(ctx) {
        const problems = [];
        for (const part of [() => partA(ctx, problems), () => partB(ctx, problems), async () => partC(ctx, problems)]) {
            try {
                await part();
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}`);
        return '5 processes ran at once in under 600 ms; room-lock holds stay under 50 ms';
    },
};
//# sourceMappingURL=e01-parallel.js.map