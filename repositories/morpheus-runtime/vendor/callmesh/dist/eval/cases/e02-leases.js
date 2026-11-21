"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.e02 = void 0;
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
async function hold(table, globs, who, ms) {
    const lease = await table.acquire(globs, who);
    const s = Date.now();
    await (0, harness_1.sleep)(ms);
    const e = Date.now();
    await lease.release();
    return { s, e };
}
const overlap = (a, b) => Math.max(0, Math.min(a.e, b.e) - Math.max(a.s, b.s));
function within(p, ms, what) {
    return Promise.race([p, (0, harness_1.sleep)(ms).then(() => Promise.reject(new Error(`${what} did not finish in ${ms} ms`)))]);
}
exports.e02 = {
    id: 'E2',
    step: 7,
    title: 'shared-space path leases: overlapping globs serialize, disjoint run parallel, posts never block',
    timeoutMs: 8_000,
    async run(ctx) {
        const problems = [];
        let Table;
        try {
            Table = (0, seams_1.seamExport)('rooms/path-leases', 'PathLeaseTable', 7);
        }
        catch (err) {
            problems.push(`(a) ${err.message}`);
        }
        if (Table) {
            try {
                const t1 = new Table();
                const [a, b] = await within(Promise.all([hold(t1, ['src/**'], 'ann', 150), hold(t1, ['src/a/*.ts'], 'ben', 150)]), 2_000, 'overlapping acquirers');
                const ov = overlap(a, b);
                if (ov > 0)
                    problems.push(`(a) overlapping globs src/** and src/a/*.ts overlapped ${ov} ms`);
                const t2 = new Table();
                const [c, d] = await within(Promise.all([hold(t2, ['pkg-a/**'], 'ann', 150), hold(t2, ['pkg-b/**'], 'ben', 150)]), 2_000, 'disjoint acquirers');
                const ov2 = overlap(c, d);
                if (ov2 < 100)
                    problems.push(`(b) disjoint globs overlapped only ${ov2} ms of 150 (they were serialized)`);
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        // reads and posts never block, even while a write lease is held
        try {
            const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('state'), agentTurn: async () => ({ text: 'ok' }) });
            const room = mgr.create({ name: 'shared', cd: ctx.mkdir('shared'), sharedCwd: true, principals: ['eve'], supervisor: { enabled: false } });
            const lease = Table ? await new Table().acquire(['src/**'], 'ann') : undefined;
            const t0 = Date.now();
            await mgr.post(room.id, { from: 'eve', text: 'post during a held lease', deliver: false });
            mgr.read(room.id, { limit: 10 });
            const ms = Date.now() - t0;
            if (ms > 120)
                problems.push(`(c) a post and a read took ${ms} ms while a write lease was held`);
            await lease?.release();
        }
        catch (err) {
            problems.push(`(c) threw: ${err.message.slice(0, 100)}`);
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.join('; ')}`);
        return 'overlap 0 ms serialized, disjoint parallel, posts free';
    },
};
//# sourceMappingURL=e02-leases.js.map