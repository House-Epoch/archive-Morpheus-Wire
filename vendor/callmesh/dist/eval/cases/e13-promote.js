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
exports.e13 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const stop_contract_1 = require("../../process/stop-contract");
const member_liveness_1 = require("../../rooms/member-liveness");
/**
 * E13 (step 7, R3): promote holds a per-repository (gitCommonDir) lease, a dead member never waits behind it,
 * and a stale lease holder can never write after a takeover.
 *  (a) Room 1 promote on repo/pkg-a is paused; SIGKILL of an active member commits meta.memberDied to messages.jsonl
 *      in <= 250 ms while the promote is still paused
 *  (b) canonicalRepoKey is equal for repo/pkg-a, repo/pkg-b and a linked worktree of the repo, and differs for another
 *      repo; Room 2 promote (pkg-b) and Room 3 promote (linked worktree) wait behind Room 1's lease; a promote on a
 *      different repo proceeds immediately
 *  (c) stale holder: Holder 1 (a writer TREE: fake root + 2 children) pauses right after its pre-write fence check;
 *      its lease expires; Holder 2's takeover verifies Holder 1's {pid, startMs}, kills the whole tree, confirms every
 *      process of the tree is gone, and only then mints fence + 1; releasing Holder 1's checkpoint afterwards leaves
 *      ZERO stale bytes in the target file
 *
 * Engine seams (step 7):
 *   module src/rooms/repo-leases.ts exports
 *     canonicalRepoKey(cd: string): string        realpath of the gitCommonDir, lowercased on win32
 *     acquireRepoLease(key, holder: { pid, startMs }, ttlMs): Promise<{ fence: number; release(): void | Promise<void> }>
 *       waits while another holder's lease on the key is live; an EXPIRED lease is not taken over by acquire
 *     takeover(key, holder: { pid, startMs }): Promise<{ fence: number; release(): void | Promise<void> }>
 *       for an expired lease: verifies the old holder's identity ({pid,startMs} still matches a live process),
 *       kills its whole process tree, confirms the whole tree is gone, then mints previous fence + 1
 *   RoomManager.promote(roomId, opts): Promise<unknown>   takes the lease for canonicalRepoKey(room.cd), runs, releases
 *     env CALLMESH_EVAL_PAUSE_PROMOTE_MS is read synchronously when promote() is called (before its first await);
 *     the promote then sleeps that long while holding the lease
 *   a dead member turn commits { kind: 'system', meta: { memberDied: '<name>' } } and takes only turn.lock, never the repo lease
 */
const PAUSE_MS = 1_200;
const gitAsync = (cwd, ...args) => new Promise((resolve, reject) => (0, child_process_1.execFile)('git', args, { cwd, windowsHide: true }, (err) => (err ? reject(err) : resolve())));
/** A throwaway repo with one commit. Two of them are built concurrently: git spawns are slow on this box. */
async function gitRepo(ctx, name) {
    const dir = ctx.mkdir(name);
    for (const p of ['pkg-a', 'pkg-b']) {
        fs.mkdirSync(path.join(dir, p), { recursive: true });
        fs.writeFileSync(path.join(dir, p, 'f.txt'), 'x');
    }
    await gitAsync(dir, 'init', '-q');
    await gitAsync(dir, 'add', '.');
    await gitAsync(dir, '-c', 'user.email=eval@example.invalid', '-c', 'user.name=eval', '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'init');
    return dir;
}
function ledger(file) {
    try {
        return fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
    }
    catch {
        return [];
    }
}
function settledFlag(p) {
    const s = { done: false };
    p.then(() => ((s.done = true), (s.at = Date.now())), () => ((s.done = true), (s.at = Date.now())));
    return s;
}
async function partAB(ctx, problems) {
    const [repo, other] = await Promise.all([gitRepo(ctx, 'repo'), gitRepo(ctx, 'other')]);
    const wt = path.join(ctx.dir, 'linked-wt');
    await gitAsync(repo, 'worktree', 'add', '-q', wt, '-b', 'eval-linked');
    let canonicalRepoKey;
    try {
        canonicalRepoKey = (0, seams_1.seamExport)('rooms/repo-leases', 'canonicalRepoKey', 7);
    }
    catch (err) {
        problems.push(`(b) ${err.message}`);
        const naive = [path.join(repo, 'pkg-a'), path.join(repo, 'pkg-b'), wt].map((p) => fs.realpathSync(p));
        problems.push(`(b) today a room is keyed by its cd: ${new Set(naive).size} distinct keys for 3 folders of ONE repository, so nothing serializes them`);
    }
    if (canonicalRepoKey) {
        const keys = [path.join(repo, 'pkg-a'), path.join(repo, 'pkg-b'), wt].map((p) => canonicalRepoKey(p));
        if (new Set(keys).size !== 1)
            problems.push(`(b) canonicalRepoKey splits one repository into ${new Set(keys).size} keys (pkg-a, pkg-b, linked worktree)`);
        if (canonicalRepoKey(other) === keys[0])
            problems.push('(b) canonicalRepoKey equal for two different repositories');
        if (process.platform === 'win32' && keys[0] !== keys[0].toLowerCase())
            problems.push('(b) canonicalRepoKey not lowercased on win32');
    }
    const fake = ctx.fakeAgentTurn(() => ({ hang: true }));
    const stateDir = ctx.mkdir('state');
    const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn: fake, turnPollMs: 5 });
    if (typeof mgr.promote !== 'function') {
        problems.push('(a) seam missing (step 7): RoomManager.promote(roomId, opts)');
        return;
    }
    const mk = (name, cd, members) => mgr.create({ name, cd, members, principals: ['eve'], supervisor: { enabled: false } });
    const r1 = mk('r1', path.join(repo, 'pkg-a'), [{ name: 'ann', provider: 'claude' }, { name: 'ben', provider: 'claude' }]);
    const r2 = mk('r2', path.join(repo, 'pkg-b'), [{ name: 'cy', provider: 'claude' }]);
    const r3 = mk('r3', wt, [{ name: 'dee', provider: 'claude' }]);
    const r4 = mk('r4', other, [{ name: 'eli', provider: 'claude' }]);
    const posting = mgr.post(r1.id, { from: 'eve', text: '@ben work' }).catch(() => undefined);
    const spawned = await (0, harness_1.waitFor)(() => fake.spawned[0], 3_000);
    if (!spawned) {
        problems.push('(a) setup: the member turn never started a process');
        return;
    }
    const prev = process.env.CALLMESH_EVAL_PAUSE_PROMOTE_MS;
    process.env.CALLMESH_EVAL_PAUSE_PROMOTE_MS = String(PAUSE_MS);
    let p1;
    try {
        p1 = Promise.resolve(mgr.promote(r1.id, { member: 'ann' }));
    }
    finally {
        if (prev === undefined)
            delete process.env.CALLMESH_EVAL_PAUSE_PROMOTE_MS;
        else
            process.env.CALLMESH_EVAL_PAUSE_PROMOTE_MS = prev;
    }
    const f1 = settledFlag(p1);
    await (0, harness_1.sleep)(150);
    const f2 = settledFlag(Promise.resolve().then(() => mgr.promote(r2.id, { member: 'cy' })));
    const f3 = settledFlag(Promise.resolve().then(() => mgr.promote(r3.id, { member: 'dee' })));
    const t4 = Date.now();
    const f4 = settledFlag(Promise.resolve().then(() => mgr.promote(r4.id, { member: 'eli' })));
    // (a) kill the active member while Room 1 holds the lease
    const killedAt = Date.now();
    await (0, stop_contract_1.hardKillTree)(spawned.pid);
    const file = path.join(stateDir, r1.id, 'messages.jsonl');
    const died = await (0, harness_1.waitFor)(() => ledger(file).find((m) => m.meta?.memberDied === 'ben'), 1_000, 5);
    const ms = Date.now() - killedAt;
    if (!died)
        problems.push('(a) no memberDied record on the ledger within 1 s of the kill');
    else if (ms > 250)
        problems.push(`(a) memberDied took ${ms} ms to commit (limit 250) while promote was paused`);
    if (f1.done)
        problems.push('(a) setup: Room 1 promote finished before the check (not paused)');
    // (b) other rooms
    await (0, harness_1.sleep)(100);
    if (!f4.done)
        problems.push('(b) a promote on a DIFFERENT repository did not proceed immediately');
    else if (f4.at - t4 > 600)
        problems.push(`(b) a promote on a different repository took ${f4.at - t4} ms`);
    if (f2.done && !f1.done)
        problems.push('(b) Room 2 promote (repo/pkg-b) did not wait behind Room 1\'s repo lease');
    if (f3.done && !f1.done)
        problems.push('(b) Room 3 promote (linked worktree) did not wait behind Room 1\'s repo lease');
    await Promise.race([Promise.all([p1.catch(() => undefined), posting]), (0, harness_1.sleep)(PAUSE_MS + 1_500)]);
    await Promise.race([Promise.all([(0, harness_1.waitFor)(() => f2.done, 1_500), (0, harness_1.waitFor)(() => f3.done, 1_500)]), (0, harness_1.sleep)(1_600)]);
    mgr.close?.(r1.id);
}
async function partC(ctx, problems) {
    let acquireRepoLease;
    let takeover;
    try {
        acquireRepoLease = (0, seams_1.seamExport)('rooms/repo-leases', 'acquireRepoLease', 7);
        takeover = (0, seams_1.seamExport)('rooms/repo-leases', 'takeover', 7);
    }
    catch (err) {
        problems.push(`(c) ${err.message}`);
        return;
    }
    const controlDir = ctx.mkdir('control');
    const target = path.join(ctx.dir, 'target.txt');
    const key = 'e13-stale-key';
    const writer = ctx.spawnFake({ role: 'w1', children: 2, controlDir, pauseAt: 'before-write', writeFile: target, reply: 'STALE-BYTES' });
    const mine = () => (0, harness_1.trackedPids)(ctx.pidDir).filter((p) => p.role === 'w1' || p.role === 'w1-child');
    const ready = await (0, harness_1.waitFor)(() => fs.existsSync(path.join(controlDir, 'before-write.reached')) && mine().length >= 3, 4_000);
    if (!ready) {
        problems.push('(c) setup: the writer tree never reached its pre-write checkpoint');
        return;
    }
    const tree = mine();
    const holder1 = { pid: writer.pid, startMs: tree.find((p) => p.pid === writer.pid)?.startMs ?? Date.now() };
    const lease1 = await acquireRepoLease(key, holder1, 100);
    await (0, harness_1.sleep)(150); // the lease expires while Holder 1 is paused after its fence check
    const holder2 = { pid: process.pid, startMs: Date.now() };
    let lease2;
    try {
        lease2 = await takeover(key, holder2);
    }
    catch (err) {
        problems.push(`(c) takeover threw: ${err.message.slice(0, 80)}`);
    }
    const alive = tree.filter((p) => (0, member_liveness_1.pidExists)(p.pid));
    if (alive.length)
        problems.push(`(c) takeover returned while ${alive.length} of ${tree.length} writer-tree processes were still alive`);
    if (lease2 && lease1 && typeof lease1.fence === 'number' && lease2.fence !== lease1.fence + 1)
        problems.push(`(c) takeover fence ${lease2.fence}, expected ${lease1.fence + 1}`);
    // release Holder 1's checkpoint: anything it still writes is stale
    fs.writeFileSync(path.join(controlDir, 'before-write.release'), '1');
    await (0, harness_1.sleep)(250);
    const bytes = fs.existsSync(target) ? fs.statSync(target).size : 0;
    if (bytes > 0)
        problems.push(`(c) ${bytes} stale bytes from Holder 1 reached the target after the takeover`);
    try {
        await lease2?.release();
    }
    catch {
        /* best effort */
    }
}
exports.e13 = {
    id: 'E13',
    step: 7,
    title: 'promote: repo lease, a dead member never waits behind it, a stale holder is fenced',
    timeoutMs: 10_000,
    async run(ctx) {
        const problems = [];
        for (const [name, part] of [['A/B', () => partAB(ctx, problems)], ['C', () => partC(ctx, problems)]]) {
            try {
                await part();
            }
            catch (err) {
                problems.push(`(${name}) threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}`);
        return 'memberDied fast, same-repo promotes serialize, stale holder fenced';
    },
};
//# sourceMappingURL=e13-promote.js.map