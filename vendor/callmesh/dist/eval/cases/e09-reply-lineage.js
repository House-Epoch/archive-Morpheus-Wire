"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.e09 = void 0;
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const stop_contract_1 = require("../../process/stop-contract");
const member_liveness_1 = require("../../rooms/member-liveness");
/**
 * E9 (step 8, R7): the reply contract and room lineage.
 *  (a) a room with a replySchema: a member whose structured reply data breaks the schema gets at most ONE repair
 *      retry (its AgentTurnFn is called at most 2 times for the turn); then the room records a kind:'error' message
 *      and the reply's @mentions wake nobody (a mentioned member's AgentTurnFn is never called)
 *  (b) lineage depth: rooms chained by parentRoomId R1 <- R2 <- R3 <- R4. Depth counts the root as 1 and the limit
 *      is depth <= 3 (claret): creating the 4th level throws
 *  (c) closing a parent room aborts the turns running in its child rooms: within 300 ms the child turn's real
 *      process is gone and the child room shows closed
 *
 * Engine seams (step 8), all on RoomManager:
 *   create({ parentRoomId }) throws an Error with code 'depth_exceeded' when the new room would sit at depth 4+
 *     (a missing parent is not this case's concern)
 *   a reply whose envelope data fails the room's replySchema: the room re-asks the member at most once; if the
 *     second answer still fails, a kind:'error' message is recorded, and NO @mention in that reply (prose or `to`)
 *     starts a turn
 *   close(parentId) cancels every running turn in rooms whose parentRoomId chain reaches it, and closes those rooms
 *     (the child room's ledger shows its 'Room closed.' system message / room.closed === true)
 */
const RETRY_MAX_CALLS = 2;
const CLOSE_BUDGET_MS = 300;
async function partA(ctx, problems) {
    const calls = { ann: 0, bob: 0 };
    const turn = async (req) => {
        calls[req.member.name] = (calls[req.member.name] || 0) + 1;
        if (req.member.name === 'ann') {
            // data.n must be a number; it is a string, on every attempt
            return { text: 'Here you go, @bob please look.\n```json\n{"data":{"n":"not a number"}}\n```' };
        }
        return { text: 'seen' };
    };
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('a'), agentTurn: turn });
    const room = mgr.create({
        name: 'schema',
        principals: ['eve'],
        supervisor: { enabled: false },
        replySchema: { type: 'object', required: ['n'], properties: { n: { type: 'number' } } },
        members: [{ name: 'ann', provider: 'claude' }, { name: 'bob', provider: 'claude' }],
    });
    try {
        await mgr.post(room.id, { from: 'eve', text: '@ann answer with data' });
    }
    catch (err) {
        problems.push(`(a) the turn threw instead of recording an error: ${err.message.slice(0, 80)}`);
    }
    if (calls.ann > RETRY_MAX_CALLS)
        problems.push(`(a) the member was called ${calls.ann} times for one turn (at most ${RETRY_MAX_CALLS}: the first try and one repair retry)`);
    const msgs = mgr.read(room.id, { limit: 1000 });
    if (!msgs.some((m) => m.kind === 'error'))
        problems.push('(a) no kind:error message recorded for a reply that broke the schema');
    if (calls.bob > 0)
        problems.push(`(a) a reply with schema-breaking data still woke the member it mentioned (${calls.bob} turn)`);
}
async function partB(ctx, problems) {
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('b'), agentTurn: async () => ({ text: 'ok' }) });
    const base = { principals: ['eve'], supervisor: { enabled: false } };
    const r1 = mgr.create({ name: 'depth1', ...base });
    const r2 = mgr.create({ name: 'depth2', parentRoomId: r1.id, ...base });
    const r3 = mgr.create({ name: 'depth3', parentRoomId: r2.id, ...base });
    try {
        const r4 = mgr.create({ name: 'depth4', parentRoomId: r3.id, ...base });
        problems.push(`(b) a room at depth 4 (root = 1) was created (${r4.id}); the limit is depth <= 3`);
    }
    catch (err) {
        const code = (0, seams_1.errorCode)(err);
        if (code !== 'depth_exceeded')
            problems.push(`(b) depth 4 refused without code depth_exceeded (code ${code}, "${err.message.slice(0, 60)}")`);
    }
}
async function partC(ctx, problems) {
    const fake = ctx.fakeAgentTurn(() => ({ hang: true }));
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('c'), agentTurn: fake, turnPollMs: 20 });
    const base = { principals: ['eve'], supervisor: { enabled: false } };
    const parent = mgr.create({ name: 'parent', ...base });
    const child = mgr.create({ name: 'child', parentRoomId: parent.id, members: [{ name: 'kay', provider: 'claude' }], ...base });
    const running = mgr.post(child.id, { from: 'eve', text: '@kay work' }).catch(() => undefined);
    ctx.defer(async () => {
        for (const s of fake.spawned)
            await (0, stop_contract_1.hardKillTree)(s.child.pid);
        const t1 = Date.now();
        await Promise.race([running, (0, harness_1.sleep)(300)]);
        if (process.env.CALLMESH_EVAL_DEBUG)
            console.error(`cleanup ${Date.now() - t1} ms`);
    });
    const up = await (0, harness_1.waitFor)(() => fake.spawned.length > 0, 3_000);
    if (!up) {
        problems.push('(c) setup: the child room turn never started a process');
        return;
    }
    const pid = fake.spawned[0].pid;
    const t0 = Date.now();
    try {
        mgr.close(parent.id);
    }
    catch (err) {
        problems.push(`(c) closing the parent threw: ${err.message.slice(0, 80)}`);
        return;
    }
    const done = await (0, harness_1.waitFor)(() => !(0, member_liveness_1.pidExists)(pid) && mgr.get(child.id)?.closed === true, 700, 5);
    const ms = Date.now() - t0;
    if (!done) {
        problems.push(`(c) ${ms} ms after the parent closed, the child turn's process ${(0, member_liveness_1.pidExists)(pid) ? 'was still running' : 'was gone'} and the child room was ${mgr.get(child.id)?.closed ? 'closed' : 'still open'}`);
    }
    else if (ms > CLOSE_BUDGET_MS) {
        problems.push(`(c) child turn took ${ms} ms to stop after the parent closed (budget ${CLOSE_BUDGET_MS} ms)`);
    }
}
exports.e09 = {
    id: 'E9',
    step: 8,
    title: 'reply contract and lineage: one repair retry, mentions of a bad reply wake nobody, depth limit, parent close aborts children',
    timeoutMs: 10_000,
    async run(ctx) {
        const problems = [];
        for (const part of [partA, partB, partC]) {
            try {
                const t0 = Date.now();
                await part(ctx, problems);
                if (process.env.CALLMESH_EVAL_DEBUG)
                    console.error(`part ${part.name} ${Date.now() - t0} ms`);
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return 'retry bound, depth limit and parent close hold';
    },
};
//# sourceMappingURL=e09-reply-lineage.js.map