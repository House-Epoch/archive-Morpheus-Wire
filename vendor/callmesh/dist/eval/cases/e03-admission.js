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
exports.e03 = void 0;
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const room_surface_1 = require("../../rooms/room-surface");
const job_surface_1 = require("../../jobs/job-surface");
const job_manager_1 = require("../../jobs/job-manager");
const router_1 = require("../../router");
const mcp_server_1 = require("../../operators/mcp-server");
const session_store_1 = require("../../operators/session-store");
const index_1 = require("../../cli/index");
const canon = (v) => {
    const walk = (x) => {
        if (Array.isArray(x))
            return x.map(walk);
        if (x && typeof x === 'object') {
            const o = {};
            for (const k of Object.keys(x).sort())
                if (k !== 'deduplicated')
                    o[k] = walk(x[k]);
            return o;
        }
        return x;
    };
    return JSON.stringify(walk(v));
};
const dedupFlag = (v) => !!v && typeof v === 'object' && v.deduplicated === true;
const short = (s, n = 70) => (s ?? '').replace(/\s+/g, ' ').slice(0, n);
async function callDoor(fx, door, spec, key, requestId) {
    const t0 = Date.now();
    try {
        return await callDoorNow(fx, door, spec, key, requestId);
    }
    finally {
        if (process.env.CALLMESH_EVAL_DEBUG)
            console.error(`  ${fx.op} ${door} ${Date.now() - t0} ms`);
    }
}
async function callDoorNow(fx, door, spec, key, requestId) {
    try {
        if (door === 'mcp') {
            return { ok: true, value: await fx.surface.callMcpTool(spec.mcp.tool, { ...spec.mcp.args, operationKey: key }) };
        }
        if (door === 'cli') {
            const { command, flags, positionals } = (0, index_1.parseArgs)([...spec.cli, '--operation-id', key]);
            const printed = [];
            await fx.surface.handleCli({ command, positionals, flags, json: true, print: (v) => printed.push(v) });
            return { ok: true, value: printed[0] };
        }
        const url = new URL(spec.http.path, 'http://eval.invalid');
        const withBody = spec.http.body !== undefined;
        const res = await fx.surface.handleHttp({
            method: spec.http.method,
            pathname: url.pathname,
            query: url.searchParams,
            headers: { 'idempotency-key': key, 'x-request-id': requestId },
            readJson: async () => (withBody ? { ...spec.http.body, operationKey: key } : {}),
        });
        if (!res)
            return { ok: false, error: 'route not handled' };
        if (res.status >= 400)
            return { ok: false, status: res.status, code: (0, seams_1.errorCode)(res.body), error: `HTTP ${res.status} ${JSON.stringify(res.body).slice(0, 100)}` };
        return { ok: true, status: res.status, value: res.body };
    }
    catch (err) {
        return { ok: false, code: (0, seams_1.errorCode)(err), error: err instanceof Error ? err.message : String(err) };
    }
}
function roomFixtures(ctx, state) {
    const agentTurn = async () => {
        state.turns++;
        return { text: 'ok' };
    };
    const mgr = new room_manager_1.RoomManager({ stateDir: ctx.mkdir('rooms'), agentTurn });
    const cd = ctx.mkdir('cd');
    const mk = (name, withAnn) => mgr.create({
        name,
        principals: ['eve'],
        sharedCwd: true,
        cd,
        supervisor: { enabled: false },
        members: withAnn ? [{ name: 'ann', provider: 'claude' }] : [{ name: 'host', kind: 'external' }],
    });
    const surface = (0, room_surface_1.createRoomSurface)({}, { rooms: mgr });
    const ledger = (room) => mgr.read(mgr.get(room).id, { limit: 1000 });
    const ids = ['a', 'b', 'c'];
    const idOf = (id) => (id === 'mut' ? 'a' : id);
    const changed = (id) => id === 'mut';
    // rooms the fixtures act on
    for (const n of ['post', 'send', 'steer'])
        mk(`e3-${n}`, true);
    for (const i of ids) {
        mk(`e3-close-${i}`, false);
        mk(`e3-remove-${i}`, false);
        mgr.addMember(mgr.get(`e3-remove-${i}`).id, { name: `eli-${i}`, kind: 'external' });
    }
    mk('e3-add', false);
    const fx = [];
    fx.push({
        op: 'room.create',
        doors: ['mcp', 'cli', 'http'],
        surface,
        crash: true,
        build: (id) => {
            const name = `e3-new-${idOf(id)}`;
            const topic = changed(id) ? 'changed topic' : 'topic';
            return {
                cli: ['room', 'create', '--name', name, '--topic', topic, '--principal', 'eve'],
                http: { method: 'POST', path: '/rooms', body: { name, topic, principals: ['eve'] } },
                mcp: { tool: 'callmesh_room_create', args: { name, topic, principals: ['eve'] } },
            };
        },
        count: (id) => mgr.list(true).filter((r) => r.name === `e3-new-${id}`).length,
    });
    fx.push({
        op: 'room.add',
        doors: ['mcp', 'cli', 'http'],
        surface,
        build: (id) => {
            const name = `dan-${idOf(id)}`;
            const designation = changed(id) ? 'reviewer' : 'scribe';
            return {
                cli: ['room', 'add', '--room', 'e3-add', '--name', name, '--external', '--designation', designation],
                http: { method: 'POST', path: '/rooms/e3-add/members', body: { name, external: true, designation } },
                mcp: { tool: 'callmesh_room_add_member', args: { room: 'e3-add', name, external: true, designation } },
            };
        },
        count: (id) => (mgr.get('e3-add').members.filter((m) => m.name === `dan-${id}`).length),
    });
    fx.push({
        op: 'room.remove',
        doors: ['mcp', 'cli', 'http'],
        surface,
        build: (id) => {
            // 'mut' names the other member in the same room: same key, changed input
            const target = changed(id) ? 'b' : id;
            const room = `e3-remove-${changed(id) ? 'a' : id}`;
            const name = `eli-${target}`;
            return {
                cli: ['room', 'remove', '--room', room, '--name', name],
                http: { method: 'DELETE', path: `/rooms/${room}/members/${name}` },
                mcp: { tool: 'callmesh_room_remove_member', args: { room, name } },
            };
        },
        count: (id) => (mgr.get(`e3-remove-${id}`).members.some((m) => m.name === `eli-${id}`) ? 0 : 1),
    });
    fx.push({
        op: 'room.post',
        doors: ['mcp', 'cli', 'http'],
        surface,
        build: (id) => {
            const text = `@ann post-${idOf(id)}${changed(id) ? ' changed' : ''}`;
            return {
                cli: ['room', 'post', '--room', 'e3-post', '--from', 'eve', '--text', text],
                http: { method: 'POST', path: '/rooms/e3-post/messages', body: { from: 'eve', text } },
                mcp: { tool: 'callmesh_room_post', args: { room: 'e3-post', from: 'eve', text } },
            };
        },
        count: (id) => ledger('e3-post').filter((m) => m.kind === 'post' && m.text === `@ann post-${id}`).length,
        extra: () => (state.turns === 1 ? [] : [`room.post: ${state.turns} agent turns ran for one keyed post sent three times, expected 1`]),
    });
    fx.push({
        op: 'room.send',
        doors: ['mcp', 'cli', 'http'],
        surface,
        crash: true,
        build: (id) => {
            const text = `send-${idOf(id)}${changed(id) ? ' changed' : ''}`;
            return {
                cli: ['room', 'send', '--room', 'e3-send', '--to', 'ann', '--from', 'eve', '--text', text],
                http: { method: 'POST', path: '/rooms/e3-send/inbox', body: { to: 'ann', from: 'eve', text } },
                mcp: { tool: 'callmesh_room_send', args: { room: 'e3-send', to: 'ann', from: 'eve', text } },
            };
        },
        count: (id) => ledger('e3-send').filter((m) => m.kind === 'inbox' && m.text === `send-${id}`).length,
    });
    fx.push({
        op: 'room.steer',
        doors: ['mcp', 'cli', 'http'],
        surface,
        build: (id) => {
            const text = `steer-${idOf(id)}${changed(id) ? ' changed' : ''}`;
            return {
                cli: ['room', 'steer', '--room', 'e3-steer', '--to', 'ann', '--from', 'eve', '--text', text, '--wait-ms', '0'],
                http: { method: 'POST', path: '/rooms/e3-steer/steer', body: { to: 'ann', from: 'eve', text, waitMs: 0 } },
                mcp: { tool: 'callmesh_room_steer', args: { room: 'e3-steer', to: 'ann', from: 'eve', text, waitMs: 0 } },
            };
        },
        count: (id) => ledger('e3-steer').filter((m) => m.kind === 'steer' && m.text === `steer-${id}`).length,
    });
    fx.push({
        op: 'room.close',
        doors: ['mcp', 'cli', 'http'],
        surface,
        build: (id) => {
            const room = `e3-close-${changed(id) ? 'b' : id}`;
            return {
                cli: ['room', 'close', '--room', room],
                http: { method: 'POST', path: `/rooms/${room}/close` },
                mcp: { tool: 'callmesh_room_close', args: { room } },
            };
        },
        count: (id) => (mgr.get(`e3-close-${id}`).closed ? 1 : 0),
    });
    return fx;
}
function jobFixture(ctx) {
    const router = new router_1.CallmeshRouter({ extensions: false });
    const jobs = new job_manager_1.JobManager({ stateDir: ctx.mkdir('jobs'), spawnWorker: () => undefined });
    const surface = (0, job_surface_1.createJobSurface)(router, jobs);
    const idOf = (id) => (id === 'mut' ? 'a' : id);
    return {
        op: 'job.start',
        doors: ['mcp', 'cli', 'http'],
        surface: surface,
        build: (id) => {
            const userInput = `job-${idOf(id)}${id === 'mut' ? ' changed' : ''}`;
            return {
                cli: ['job', 'start', '--provider', 'claude', '--prompt', userInput],
                http: { method: 'POST', path: '/jobs', body: { provider: 'claude', userInput } },
                mcp: { tool: 'callmesh_job_start', args: { provider: 'claude', userInput } },
            };
        },
        count: (id) => jobs.list({ limit: 1000 }).filter((j) => JSON.stringify(j).includes(`job-${id}"`)).length,
    };
}
function callFixture(ctx) {
    const stateDir = ctx.mkdir('call-state');
    const router = new router_1.CallmeshRouter({ extensions: false });
    const runs = [];
    const driver = router.getProvider('claude');
    driver.executeSingleCall = async (build, turn) => {
        runs.push(String(turn.userPromptWithMedia ?? ''));
        return {
            provider: build.provider, buildId: build.id, mode: 'single-call', turnNumber: 1, text: `ran ${runs.length}`, rawStdout: '', rawStderr: '',
            events: [], exitCode: 0, durationMs: 1, processKilled: true, mediaFiles: [], grantedDirs: [], commandSpec: { executable: 'x', args: [], cwd: stateDir },
        };
    };
    const before = process.env.CALLMESH_STATE_DIR;
    process.env.CALLMESH_STATE_DIR = stateDir; // the call receipts live under it
    let mcp;
    try {
        mcp = new mcp_server_1.CallmeshMcpServer(router, new session_store_1.PersistentSessionStore(path.join(stateDir, 'sessions')), []);
    }
    finally {
        if (before === undefined)
            delete process.env.CALLMESH_STATE_DIR;
        else
            process.env.CALLMESH_STATE_DIR = before;
    }
    const idOf = (id) => (id === 'mut' ? 'a' : id);
    return {
        op: 'call',
        doors: ['mcp'],
        surface: { callMcpTool: (n, a) => mcp.executeToolCall(n, a) },
        build: (id) => {
            const userInput = `call-${idOf(id)}${id === 'mut' ? ' changed' : ''}`;
            return { cli: [], http: { method: 'POST', path: '/' }, mcp: { tool: 'callmesh_single_call', args: { provider: 'claude', userInput } } };
        },
        count: (id) => runs.filter((r) => r.includes(`call-${id}`)).length,
    };
}
async function exercise(fx, problems) {
    const P = (m) => problems.push(`${fx.op}: ${m}`);
    const key = `k-${fx.op}-1`;
    const spec = (id) => fx.build(id);
    // (1) first call through MCP, its answer is "lost"; retry through the other doors with other transport ids
    const first = await callDoor(fx, 'mcp', spec('a'), key, 'req-1');
    if (!first.ok) {
        P(`first call failed: ${short(first.error)}`);
        return;
    }
    let n = 0;
    for (const door of fx.doors.slice(1)) {
        n++;
        const again = await callDoor(fx, door, spec('a'), key, `req-retry-${n}`);
        if (!again.ok)
            P(`retry through ${door} failed: ${short(again.error)}`);
        else {
            if (!dedupFlag(again.value))
                P(`retry through ${door} did not say deduplicated: true`);
            if (canon(again.value) !== canon(first.value))
                P(`retry through ${door} did not return the original receipt`);
        }
    }
    if (fx.doors.length === 1) {
        const again = await callDoor(fx, 'mcp', spec('a'), key, 'req-retry-1');
        if (!again.ok)
            P(`retry failed: ${short(again.error)}`);
        else {
            if (!dedupFlag(again.value))
                P('retry did not say deduplicated: true');
            if (canon(again.value) !== canon(first.value))
                P('retry did not return the original receipt');
        }
    }
    const effects = fx.count('a');
    if (effects !== 1)
        P(`${effects} effects after ${fx.doors.length + (fx.doors.length === 1 ? 1 : 0)} sends of one key, expected 1`);
    for (const e of fx.extra?.() ?? [])
        problems.push(e);
    // (2) same key, changed input
    const conflict = await callDoor(fx, 'mcp', spec('mut'), key, 'req-3');
    if (conflict.ok)
        P('the same key with changed input was accepted (expected idempotency_conflict)');
    else if (conflict.code !== 'idempotency_conflict')
        P(`changed input refused without code idempotency_conflict (${short(conflict.error, 50)})`);
    if (fx.doors.includes('http')) {
        const c2 = await callDoor(fx, 'http', spec('mut'), key, 'req-4');
        if (c2.ok)
            P('HTTP accepted the same key with changed input');
        else if (c2.status !== 409 || c2.code !== 'idempotency_conflict')
            P(`HTTP answered ${c2.status} code ${c2.code} for changed input, expected 409 idempotency_conflict`);
    }
    // (3) a reused transport id with a NEW key and different target runs cleanly
    const fresh = await callDoor(fx, fx.doors.includes('http') ? 'http' : 'mcp', spec('b'), `k-${fx.op}-2`, 'req-1');
    if (!fresh.ok)
        P(`a new key on a reused transport id failed: ${short(fresh.error)}`);
    else {
        if (dedupFlag(fresh.value))
            P('a new key on a reused transport id was answered as a duplicate');
        if (fx.count('b') !== 1)
            P(`a new key on a reused transport id produced ${fx.count('b')} effects, expected 1`);
    }
}
async function crashPart(fx, problems) {
    const P = (m) => problems.push(`${fx.op} crash: ${m}`);
    const key = `k-${fx.op}-crash`;
    const prev = process.env.CALLMESH_EVAL_CRASH_AFTER_EFFECT;
    process.env.CALLMESH_EVAL_CRASH_AFTER_EFFECT = fx.op;
    let first;
    try {
        first = await callDoor(fx, 'mcp', fx.build('c'), key, 'req-c1');
    }
    finally {
        if (prev === undefined)
            delete process.env.CALLMESH_EVAL_CRASH_AFTER_EFFECT;
        else
            process.env.CALLMESH_EVAL_CRASH_AFTER_EFFECT = prev;
    }
    if (first.ok)
        P('CALLMESH_EVAL_CRASH_AFTER_EFFECT was not honoured: the call returned a receipt');
    const afterFirst = fx.count('c');
    if (afterFirst !== 1)
        P(`the effect count after the crashed call is ${afterFirst}, expected 1 (the crash is after the effect)`);
    for (const door of fx.doors.slice(0, 2).reverse()) {
        const retry = await callDoor(fx, door, fx.build('c'), key, 'req-c2');
        if (retry.ok || retry.code !== 'outcome_unknown')
            P(`the retry through ${door} did not answer outcome_unknown (${retry.ok ? 'it returned a receipt' : short(retry.error, 60)})`);
    }
    const after = fx.count('c');
    if (after !== afterFirst)
        P(`${after - afterFirst} automatic re-run(s) after the crash`);
}
exports.e03 = {
    id: 'E3',
    step: 5,
    title: 'durable admission: one effect per (principal, op, operationKey) across doors, conflicts, outcome_unknown',
    timeoutMs: 15_000,
    async run(ctx) {
        const problems = [];
        const state = { turns: 0 };
        const fixtures = [];
        for (const make of [() => roomFixtures(ctx, state), () => [jobFixture(ctx)], () => [callFixture(ctx)]]) {
            try {
                fixtures.push(...make());
            }
            catch (err) {
                problems.push(`setup threw: ${short(err.message, 100)}`);
            }
        }
        for (const fx of fixtures) {
            try {
                const t0 = Date.now();
                await exercise(fx, problems);
                if (fx.crash)
                    await crashPart(fx, problems);
                if (process.env.CALLMESH_EVAL_DEBUG)
                    console.error(`E3 ${fx.op} ${Date.now() - t0} ms`);
            }
            catch (err) {
                problems.push(`${fx.op}: threw ${short(err.message, 90)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return `${fixtures.length} mutators x doors, conflict, new key, crash`;
    },
};
//# sourceMappingURL=e03-admission.js.map