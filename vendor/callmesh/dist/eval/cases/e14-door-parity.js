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
exports.e14 = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const room_surface_1 = require("../../rooms/room-surface");
const reply_schema_1 = require("../../rooms/reply-schema");
const index_1 = require("../../cli/index");
const R = 'e14';
/** Ops every door must carry from step 1 (promote joins at step 7). Applied in this order to identical worlds. */
const FIXTURES = [
    {
        op: 'room.create',
        cli: ['room', 'create', '--name', 'e14b', '--topic', 't', '--max-hops', '3', '--principal', 'eve', '--member', 'cy=codex'],
        http: { method: 'POST', path: '/rooms', body: { name: 'e14b', topic: 't', maxHops: 3, principals: ['eve'], members: [{ name: 'cy', provider: 'codex' }] } },
        mcp: { tool: 'callmesh_room_create', args: { name: 'e14b', topic: 't', maxHops: 3, principals: ['eve'], members: [{ name: 'cy', provider: 'codex' }] } },
    },
    {
        op: 'room.add',
        cli: ['room', 'add', '--room', R, '--name', 'dan', '--provider', 'claude', '--designation', 'reviewer'],
        http: { method: 'POST', path: `/rooms/${R}/members`, body: { name: 'dan', provider: 'claude', designation: 'reviewer' } },
        mcp: { tool: 'callmesh_room_add_member', args: { room: R, name: 'dan', provider: 'claude', designation: 'reviewer' } },
    },
    {
        op: 'room.post',
        cli: ['room', 'post', '--room', R, '--from', 'eve', '--text', 'hello all', '--no-deliver'],
        http: { method: 'POST', path: `/rooms/${R}/messages`, body: { from: 'eve', text: 'hello all', deliver: false } },
        mcp: { tool: 'callmesh_room_post', args: { room: R, from: 'eve', text: 'hello all', deliver: false } },
    },
    {
        op: 'room.send',
        cli: ['room', 'send', '--room', R, '--to', 'ann', '--text', 'a note', '--from', 'eve'],
        http: { method: 'POST', path: `/rooms/${R}/inbox`, body: { to: 'ann', text: 'a note', from: 'eve' } },
        mcp: { tool: 'callmesh_room_send', args: { room: R, to: 'ann', text: 'a note', from: 'eve' } },
    },
    {
        op: 'room.inbox',
        cli: ['room', 'inbox', '--room', R, '--member', 'ann'],
        http: { method: 'GET', path: `/rooms/${R}/inbox?member=ann` },
        mcp: { tool: 'callmesh_room_inbox', args: { room: R, member: 'ann' } },
    },
    {
        op: 'room.steer',
        cli: ['room', 'steer', '--room', R, '--to', 'ann', '--text', 'turn left', '--from', 'eve', '--wait-ms', '0'],
        http: { method: 'POST', path: `/rooms/${R}/steer`, body: { to: 'ann', text: 'turn left', from: 'eve', waitMs: 0 } },
        mcp: { tool: 'callmesh_room_steer', args: { room: R, to: 'ann', text: 'turn left', from: 'eve', waitMs: 0 } },
    },
    {
        op: 'room.read',
        cli: ['room', 'read', '--room', R, '--since', '0', '--limit', '5'],
        http: { method: 'GET', path: `/rooms/${R}/messages?sinceSeq=0&limit=5` },
        mcp: { tool: 'callmesh_room_read', args: { room: R, sinceSeq: 0, limit: 5 } },
    },
    {
        op: 'room.progress',
        cli: ['room', 'progress', '--room', R],
        http: { method: 'GET', path: `/rooms/${R}/progress` },
        mcp: { tool: 'callmesh_room_progress', args: { room: R } },
    },
    {
        op: 'room.verify',
        cli: ['room', 'verify', '--room', R],
        http: { method: 'GET', path: `/rooms/${R}/verify` },
        mcp: { tool: 'callmesh_room_verify', args: { room: R } },
    },
    {
        op: 'room.remove',
        cli: ['room', 'remove', '--room', R, '--name', 'dan'],
        http: { method: 'DELETE', path: `/rooms/${R}/members/dan` },
        mcp: { tool: 'callmesh_room_remove_member', args: { room: R, name: 'dan' } },
    },
    {
        op: 'room.close',
        cli: ['room', 'close', '--room', R],
        http: { method: 'POST', path: `/rooms/${R}/close` },
        mcp: { tool: 'callmesh_room_close', args: { room: R } },
    },
];
/** Wrong-typed create inputs. The CLI form of each is the nearest argv spelling of the same mistake. */
const BAD_CREATES = [
    { label: "sharedCwd:'true'", json: { name: 'bad1', sharedCwd: 'true' }, cli: ['--name', 'bad1', '--shared-cwd', 'yes'] },
    { label: "maxHops:'10'", json: { name: 'bad2', maxHops: '10' }, cli: ['--name', 'bad2', '--max-hops', 'ten'] },
    { label: 'bogusKey:1', json: { name: 'bad3', bogusKey: 1 }, cli: ['--name', 'bad3', '--bogus-key', '1'] },
    { label: 'name:12345', json: { name: 12345 }, cli: ['--name'] },
];
function makeWorld(ctx, label) {
    const stateDir = ctx.mkdir(label);
    const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn: async () => ({ text: 'ok' }) });
    mgr.create({ name: R, principals: ['eve'], members: [{ name: 'ann', provider: 'claude' }] });
    const surface = (0, room_surface_1.createRoomSurface)({}, { rooms: mgr });
    return { stateDir, mgr, surface };
}
/** Every file under the state folder with its size: a write anywhere changes it. */
function snapshot(dir) {
    const out = [];
    const walk = (d) => {
        for (const e of fs.readdirSync(d, { withFileTypes: true })) {
            const p = path.join(d, e.name);
            if (e.isDirectory())
                walk(p);
            else
                out.push(`${path.relative(dir, p)}:${fs.statSync(p).size}`);
        }
    };
    walk(dir);
    return out.sort().join('\n');
}
async function callDoor(w, door, f) {
    try {
        if (door === 'cli') {
            const { command, flags, positionals } = (0, index_1.parseArgs)(f.cli);
            const printed = [];
            await w.surface.handleCli({ command, positionals, flags, json: true, print: (v) => printed.push(v) });
            return { ok: true, value: printed[0] };
        }
        if (door === 'http') {
            const url = new URL(f.http.path, 'http://eval.invalid');
            const res = await w.surface.handleHttp({
                method: f.http.method,
                pathname: url.pathname,
                query: url.searchParams,
                readJson: async () => f.http.body ?? {},
            });
            if (!res)
                return { ok: false, error: 'route not handled' };
            if (res.status >= 400)
                return { ok: false, code: (0, seams_1.errorCode)(res.body), error: `HTTP ${res.status}: ${JSON.stringify(res.body).slice(0, 160)}` };
            return { ok: true, value: res.body };
        }
        const value = await w.surface.callMcpTool(f.mcp.tool, f.mcp.args);
        return { ok: true, value };
    }
    catch (err) {
        return { ok: false, code: (0, seams_1.errorCode)(err), error: err instanceof Error ? err.message : String(err) };
    }
}
exports.e14 = {
    id: 'E14',
    step: 1,
    title: 'one operation contract at CLI, HTTP and MCP: same digest, strict input, declared output',
    async run(ctx) {
        const problems = [];
        const doors = ['cli', 'http', 'mcp'];
        // (b) strict input: needs no seam, so it reports even on an engine without the registry
        for (const door of doors) {
            const w = makeWorld(ctx, `bad-${door}`);
            for (const bad of BAD_CREATES) {
                const before = snapshot(w.stateDir);
                const r = await callDoor(w, door, {
                    cli: ['room', 'create', ...bad.cli],
                    http: { method: 'POST', path: '/rooms', body: bad.json },
                    mcp: { tool: 'callmesh_room_create', args: bad.json },
                });
                const writes = snapshot(w.stateDir) !== before;
                if (r.ok)
                    problems.push(`${door} accepted ${bad.label}${writes ? ' and wrote to the ledger' : ''}`);
                else if (r.code !== 'invalid_input')
                    problems.push(`${door} refused ${bad.label} without code invalid_input (${r.error?.slice(0, 80)})`);
                else if (writes)
                    problems.push(`${door} refused ${bad.label} but wrote to the state folder`);
            }
        }
        // (a) + (c) need the registry
        let ops;
        try {
            ops = (0, seams_1.registryOperations)();
        }
        catch (err) {
            problems.push(err.message);
        }
        if (ops) {
            const byName = new Map(ops.map((o) => [o.name, o]));
            for (const f of FIXTURES)
                if (!byName.has(f.op))
                    problems.push(`op ${f.op} is not declared in the registry`);
            for (const o of ops) {
                if (o.mutates && o.writes === undefined)
                    problems.push(`op ${o.name} mutates but declares no writes`);
                if (o.output === undefined)
                    problems.push(`op ${o.name} declares no output`);
            }
            const seen = { cli: [], http: [], mcp: [] };
            let current = 'cli';
            let stop;
            try {
                stop = (0, seams_1.observeAdmissions)((e) => seen[current].push(e));
            }
            catch (err) {
                problems.push(err.message);
            }
            if (stop) {
                try {
                    const digests = new Map();
                    for (const door of doors) {
                        current = door;
                        const w = makeWorld(ctx, `parity-${door}`);
                        for (const f of FIXTURES) {
                            const mark = seen[door].length;
                            const r = await callDoor(w, door, f);
                            if (!r.ok) {
                                problems.push(`${door} ${f.op} failed: ${r.error?.slice(0, 100)}`);
                                continue;
                            }
                            const admitted = seen[door].slice(mark).filter((e) => e.op === f.op);
                            if (admitted.length !== 1) {
                                problems.push(`${door} ${f.op}: ${admitted.length} admissions observed, expected 1`);
                                continue;
                            }
                            if (admitted[0].door !== door)
                                problems.push(`${door} ${f.op}: admission says door '${admitted[0].door}'`);
                            (digests.get(f.op) ?? digests.set(f.op, {}).get(f.op))[door] = admitted[0].digest;
                            const spec = byName.get(f.op);
                            const bad = spec?.output !== undefined ? (0, reply_schema_1.validateAgainst)(r.value, spec.output, `${f.op}.output`) : undefined;
                            if (bad)
                                problems.push(`${door} ${f.op} return breaks op.output: ${bad}`);
                        }
                    }
                    for (const [op, d] of digests) {
                        const vals = doors.map((x) => d[x]);
                        if (vals.some((v) => !v) || new Set(vals).size !== 1) {
                            problems.push(`${op} digests differ: ${doors.map((x) => `${x}=${(d[x] ?? 'none').slice(0, 10)}`).join(' ')}`);
                        }
                    }
                }
                finally {
                    stop();
                }
            }
            // (c) a broken return is caught at the door
            const w = makeWorld(ctx, 'output');
            w.mgr.verify = () => ({ ok: 'yes' });
            const r = await callDoor(w, 'mcp', { cli: [], http: { method: 'GET', path: '/' }, mcp: { tool: 'callmesh_room_verify', args: { room: R } } });
            if (r.ok)
                problems.push('a verify return breaking op.output was passed through (expected output_contract_violation)');
            else if (r.code !== 'output_contract_violation')
                problems.push(`a broken verify return failed without code output_contract_violation (${r.error?.slice(0, 80)})`);
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 8).join('; ')}${problems.length > 8 ? '; ...' : ''}`);
        return `${FIXTURES.length} ops x 3 doors, ${BAD_CREATES.length} bad inputs x 3 doors`;
    },
};
//# sourceMappingURL=e14-door-parity.js.map