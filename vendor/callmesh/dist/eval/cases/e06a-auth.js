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
exports.e06a = void 0;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const room_surface_1 = require("../../rooms/room-surface");
const bridge_server_1 = require("../../server/bridge-server");
const index_1 = require("../../cli/index");
/**
 * E6a (step 4, R4, problems P9 and P4): identity is proven at all four doors, never claimed.
 *  (a) the signing key is created under <stateDir>/keys/ (mode 0600 on posix) and never appears in any room.json
 *  (b) a token for 'eve' used to post as 'mal', or to call an admin op, is refused at CLI, HTTP, MCP (forbidden / 403);
 *      a tokenless post as 'mal' is refused too
 *  (c) a bad signature and a 6-minute-old timestamp on POST /hooks/rooms and POST /hooks/:room answer 401
 *  (d) after mgr.revoke(room, 'eve') the very next call at each of the 4 doors is refused 403 (no cache)
 *
 * Seams assumed (step 4); every name lives in the SEAMS block below so build2 can rename it:
 *   src/auth/tokens.ts  mintToken(stateDir, { principal, rooms: string[]|'*', actions, maxSandbox, expMs }) => string
 *       expMs is read as an ABSOLUTE expiry in epoch ms; minting creates the key under <stateDir>/keys/
 *   key file: any file in <stateDir>/keys/; its trimmed utf8 text is the HMAC key
 *   CLI: --token <t>   HTTP: Authorization: Bearer <t>   MCP: args._token   (HTTP is real: bridge server on 127.0.0.1:0)
 *   webhook: headers x-callmesh-timestamp (ms) and x-callmesh-signature = hex HMAC-SHA256(key, `${ts}.${METHOD}.${path}.${body}`), 5 minute window, each signature used once
 *       POST /hooks/rooms (body: { name }) and POST /hooks/:room (body: { from, text, deliver:false })
 *   refusals: forbidden = 403 / error code 'forbidden'; bad or stale signature = 401 (code 'unauthorized')
 *   RoomManager.grant(roomId, principal, actions) / revoke(roomId, principal): chained system messages
 *       (meta.grant / meta.revoke), checked at the ledger head on every admission
 */
const SEAMS = {
    tokensModule: 'auth/tokens',
    mint: 'mintToken',
    step: 4,
    keysDir: 'keys',
    tsHeader: 'x-callmesh-timestamp',
    sigHeader: 'x-callmesh-signature',
    hookRooms: '/hooks/rooms',
    hookRoom: (id) => `/hooks/${id}`,
    cliTokenFlag: '--token',
    mcpTokenArg: '_token',
    windowMs: 5 * 60_000,
};
const kindOfHttp = (status, body) => {
    if (status < 300)
        return 'ok';
    if (status === 403)
        return 'forbidden';
    if (status === 401)
        return 'unauthorized';
    const e = body?.error;
    return `status ${status}${typeof e === 'string' ? ` (${e.slice(0, 50)})` : ''}`;
};
const kindOfErr = (err) => {
    const c = (0, seams_1.errorCode)(err);
    return c === 'forbidden' || c === 'unauthorized' ? c : `error ${c ?? ''} (${(err instanceof Error ? err.message : String(err)).slice(0, 50)})`;
};
exports.e06a = {
    id: 'E6a',
    step: 4,
    title: 'identity at four doors: keyed tokens, signed webhooks, zero-cache revocation',
    async run(ctx) {
        const problems = [];
        const stateDir = ctx.mkdir('state');
        const mgr = new room_manager_1.RoomManager({ stateDir, agentTurn: async () => ({ text: 'ok' }), makeSandbox: (cd) => ({ cwd: cd, mode: 'copy' }) });
        const mk = (name) => mgr.create({ name, principals: ['eve', 'mal'], sharedCwd: true, supervisor: { enabled: false } });
        const room = mk('e6a');
        const adm = { cli: mk('adm-cli'), http: mk('adm-http'), mcp: mk('adm-mcp') };
        const surface = (0, room_surface_1.createRoomSurface)({}, { rooms: mgr });
        const server = new bridge_server_1.CallmeshBridgeServer({ port: 0, surfaces: [surface] });
        const { url } = await server.start();
        ctx.defer(() => server.stop());
        let n = 0;
        const text = () => `m${++n}`;
        // ---- token minting (the key is created as a side effect)
        let eve = 'no-token-seam';
        let haveMint = false;
        try {
            const mint = (0, seams_1.seamExport)(SEAMS.tokensModule, SEAMS.mint, SEAMS.step);
            eve = mint(stateDir, { principal: 'eve', rooms: '*', actions: ['post'], maxSandbox: 'workspace-write', expMs: Date.now() + 600_000 });
            haveMint = true;
        }
        catch (err) {
            problems.push(`(a) ${err.message}`);
        }
        // ---- (a) key at rest
        const keysDir = path.join(stateDir, SEAMS.keysDir);
        let key = '';
        try {
            const files = fs.readdirSync(keysDir).filter((f) => fs.statSync(path.join(keysDir, f)).isFile());
            if (!files.length)
                problems.push(`(a) no key file under ${SEAMS.keysDir}/`);
            else {
                const p = path.join(keysDir, files[0]);
                key = fs.readFileSync(p, 'utf8').trim();
                if (process.platform !== 'win32' && (fs.statSync(p).mode & 0o777) !== 0o600)
                    problems.push('(a) key file mode is not 0600');
                const hay = [];
                const walk = (d) => {
                    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
                        const q = path.join(d, e.name);
                        if (e.isDirectory())
                            walk(q);
                        else if (e.name === 'room.json')
                            hay.push(fs.readFileSync(q, 'utf8'));
                    }
                };
                walk(stateDir);
                if (key.length >= 8 && hay.some((h) => h.includes(key)))
                    problems.push('(a) the signing key appears in a room.json');
            }
        }
        catch {
            problems.push(`(a) no ${SEAMS.keysDir}/ folder under the state dir${haveMint ? ' after minting' : ' (nothing creates a key today)'}`);
        }
        // ---- door callers
        const http = async (method, p, body, headers = {}) => {
            try {
                const res = await fetch(url + p, {
                    method,
                    headers: { 'content-type': 'application/json', ...headers },
                    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
                });
                let json;
                try {
                    json = await res.json();
                }
                catch { /* none */ }
                return { kind: kindOfHttp(res.status, json) };
            }
            catch (err) {
                return { kind: `transport ${err.message.slice(0, 40)}` };
            }
        };
        const cli = async (argv) => {
            try {
                const { command, flags, positionals } = (0, index_1.parseArgs)(argv);
                await surface.handleCli({ command, positionals, flags, json: true, print: () => undefined });
                return { kind: 'ok' };
            }
            catch (err) {
                return { kind: kindOfErr(err) };
            }
        };
        const mcp = async (tool, args) => {
            try {
                await surface.callMcpTool(tool, args);
                return { kind: 'ok' };
            }
            catch (err) {
                return { kind: kindOfErr(err) };
            }
        };
        const post = (door, from, token) => {
            const t = text();
            if (door === 'cli')
                return cli(['room', 'post', '--room', room.id, '--from', from, '--text', t, '--no-deliver', ...(token ? [SEAMS.cliTokenFlag, token] : [])]);
            if (door === 'http')
                return http('POST', `/rooms/${room.id}/messages`, { from, text: t, deliver: false }, token ? { authorization: `Bearer ${token}` } : {});
            return mcp('callmesh_room_post', { room: room.id, from, text: t, deliver: false, ...(token ? { [SEAMS.mcpTokenArg]: token } : {}) });
        };
        const close = (door, token) => {
            const id = adm[door].id;
            if (door === 'cli')
                return cli(['room', 'close', '--room', id, SEAMS.cliTokenFlag, token]);
            if (door === 'http')
                return http('POST', `/rooms/${id}/close`, {}, { authorization: `Bearer ${token}` });
            return mcp('callmesh_room_close', { room: id, [SEAMS.mcpTokenArg]: token });
        };
        // the signed text binds method and path (a body signed for one room cannot be replayed on another)
        const sign = (k, ts, p, body) => crypto.createHmac('sha256', k).update(`${ts}.POST.${p}.${body}`).digest('hex');
        const hook = (route, opts) => {
            const body = route === 'rooms' ? JSON.stringify({ name: `wh-${text()}` }) : JSON.stringify({ from: opts.from ?? 'eve', text: text(), deliver: false });
            const ts = opts.ts ?? Date.now();
            const hookPath = route === 'rooms' ? SEAMS.hookRooms : SEAMS.hookRoom(room.id);
            const sig = opts.sig === 'bad' ? 'deadbeef'.repeat(8) : sign(key || 'no-key', ts, hookPath, body);
            return http('POST', hookPath, body, { [SEAMS.tsHeader]: String(ts), [SEAMS.sigHeader]: sig });
        };
        const expect = (label, got, want) => {
            const ok = Array.isArray(want) ? want.includes(got.kind) : got.kind === want;
            if (!ok)
                problems.push(`${label}: got ${got.kind}, expected ${Array.isArray(want) ? want.join('/') : want}`);
        };
        const doors = ['cli', 'http', 'mcp'];
        // ---- (b) forged principal, missing grant, admin op
        for (const d of doors) {
            const r = await post(d, 'mal', eve);
            if (r.kind === 'ok')
                problems.push(`(b) ${d.toUpperCase()} accepted a post as 'mal' with a token for 'eve'`);
            else
                expect(`(b) ${d} post as 'mal' with eve's token`, r, 'forbidden');
            const bare = await post(d, 'mal');
            if (bare.kind === 'ok')
                problems.push(`(b) ${d.toUpperCase()} accepted a post as 'mal' with no token`);
            else
                expect(`(b) ${d} tokenless post as 'mal'`, bare, ['forbidden', 'unauthorized']);
            const c = await close(d, eve);
            if (c.kind === 'ok')
                problems.push(`(b) ${d.toUpperCase()} let a post-only token close a room (admin op)`);
            else
                expect(`(b) ${d} admin op with a post-only token`, c, 'forbidden');
        }
        // ---- (c) webhook signatures
        const hookOk = await hook('room', { from: 'eve' });
        if (hookOk.kind !== 'ok')
            problems.push(`(c) a correctly signed webhook post was not accepted (${hookOk.kind})`);
        for (const route of ['rooms', 'room']) {
            const label = route === 'rooms' ? '/hooks/rooms' : '/hooks/:room';
            const bad = await hook(route, { sig: 'bad' });
            if (bad.kind === 'ok')
                problems.push(`(c) webhook ${label} accepted a bad signature`);
            else
                expect(`(c) webhook ${label} bad signature`, bad, 'unauthorized');
            const stale = await hook(route, { ts: Date.now() - SEAMS.windowMs - 60_000 });
            if (stale.kind === 'ok')
                problems.push(`(c) webhook ${label} accepted a 6-minute-old timestamp`);
            else
                expect(`(c) webhook ${label} 6-minute-old timestamp`, stale, 'unauthorized');
        }
        // ---- (d) revocation, zero cache
        if (typeof mgr.grant !== 'function' || typeof mgr.revoke !== 'function') {
            problems.push('(d) seam missing (step 4): RoomManager.grant / RoomManager.revoke');
        }
        else {
            try {
                mgr.grant(room.id, 'eve', ['post']);
                for (const d of doors)
                    expect(`(d) ${d} post as 'eve' after grant`, await post(d, 'eve', eve), 'ok');
                expect('(d) webhook post as eve after grant', await hook('room', { from: 'eve' }), 'ok');
                mgr.revoke(room.id, 'eve');
                for (const d of doors)
                    expect(`(d) ${d} first call after revoke`, await post(d, 'eve', eve), 'forbidden');
                expect('(d) webhook first call after revoke', await hook('room', { from: 'eve' }), 'forbidden');
                const msgs = mgr.read(room.id, { limit: 1000 });
                if (!msgs.some((m) => m.meta?.grant) || !msgs.some((m) => m.meta?.revoke))
                    problems.push('(d) grant/revoke left no meta.grant / meta.revoke system message');
                if (!mgr.verify(room.id).ok)
                    problems.push('(d) the ledger chain does not verify after grant/revoke');
            }
            catch (err) {
                problems.push(`(d) threw: ${err.message.slice(0, 80)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 14).join('; ')}${problems.length > 14 ? '; ...' : ''}`);
        return '4 doors: forged principal, admin op, bad/stale signature and revocation all refused';
    },
};
//# sourceMappingURL=e06a-auth.js.map