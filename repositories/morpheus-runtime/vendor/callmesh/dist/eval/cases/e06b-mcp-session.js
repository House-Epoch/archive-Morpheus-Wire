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
exports.e06b = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const harness_1 = require("../harness");
const stop_contract_1 = require("../../process/stop-contract");
const router_1 = require("../../router");
const mcp_server_1 = require("../../operators/mcp-server");
const session_store_1 = require("../../operators/session-store");
/**
 * E6b (step 6, claret:P3): the MCP door and the session store hold under pressure.
 *  (a) 20 JSON-RPC frames, cut into odd chunks and written back to back to `node cli/index.js mcp` (stdin), come back
 *      as 20 valid JSON-RPC responses in request order. Frame 1 is a slow tool call, frames 2..20 are pings: an
 *      engine that handles frames concurrently answers the pings first.
 *      The CLI runs with CALLMESH_STATE_DIR set to a folder of this case; it is killed (tree) when the case ends.
 *  (b) callmesh_single_call's answer never carries a raw env value. A fake provider returns a commandSpec with
 *      env { E6B_TOKEN: <secret> }; the MCP text must not contain the secret (keys may stay, values read "[hidden]").
 *  (c) the session store writes by .tmp + rename: fs.writeFileSync is made to write half a file and throw; the
 *      earlier file must still parse and hold the earlier data.
 *  (d) a changed session binding fences the old provider session. Seam (documented here):
 *        PersistentSessionStore.restoreSession(router, sessionId, current?: { build: CallingBuild })
 *      `current.build` is the binding the caller wants now. When model, workspace (cd), isolated (profile), toolless
 *      (sandbox) or the SET OF ENV KEYS differ from the saved build, the restored session does NOT hydrate the old
 *      provider session id (the fake driver's hydrateState is never called with it) and reports a different
 *      getProviderSessionId(). A changed env VALUE with the same keys does not fence (raw values are not part of it).
 *      The control (same binding) must hydrate the old id, or the observation proves nothing.
 */
const SECRET = 'e6b-raw-secret-value-9f3a';
const OLD_PSID = 'old-provider-session';
function frames() {
    const out = [JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'callmesh_discover', arguments: { provider: 'claude' } } })];
    for (let i = 2; i <= 20; i++)
        out.push(JSON.stringify({ jsonrpc: '2.0', id: i, method: 'ping' }));
    return out;
}
const NL = String.fromCharCode(10);
/** The 20 response ids and the count of invalid lines, from the server's output text. */
function judge(out, problems) {
    const got = out.split(NL).map((l) => l.trim()).filter(Boolean);
    const ids = [];
    let bad = 0;
    for (const l of got) {
        try {
            const m = JSON.parse(l);
            if (m.jsonrpc !== '2.0' || !('id' in m))
                bad++;
            ids.push(m.id);
        }
        catch {
            bad++;
        }
    }
    if (got.length !== 20)
        problems.push(`(a) ${got.length} responses to 20 pipelined frames (${bad} invalid)`);
    if (bad)
        problems.push(`(a) ${bad} response line(s) are not valid JSON-RPC`);
    const want = Array.from({ length: 20 }, (_, i) => i + 1).join(',');
    if (ids.length === 20 && ids.join(',') !== want)
        problems.push(`(a) responses out of request order: ${ids.join(',')}`);
}
/**
 * Fast path (seam, step 6): CallmeshMcpServer.prototype.serve(input: Readable, output: Writable) is the stdio loop
 * that startStdio() runs on process.stdin/stdout. With it the server runs in this process on two streams (~50 ms).
 * Without it (today) the case falls back to spawning `callmesh mcp`, which costs about 2.5 s of process start.
 */
async function partAInProcess(ctx, problems) {
    const { CallmeshMcpServer } = require('../../operators/mcp-server');
    if (typeof CallmeshMcpServer?.prototype?.serve !== 'function')
        return false;
    const { PassThrough } = require('stream');
    const { CallmeshRouter } = require('../../router');
    const input = new PassThrough();
    const output = new PassThrough();
    let out = '';
    output.on('data', (d) => (out += d.toString('utf8')));
    const router = new CallmeshRouter({ extensions: false, hubDir: ctx.mkdir('mcp-hub') });
    const server = new CallmeshMcpServer(router);
    server.serve(input, output);
    const payload = frames().join(NL) + NL;
    const sizes = [7, 13, 3, 29, 5, 41, 11];
    for (let at = 0, i = 0; at < payload.length; i++) {
        const n = sizes[i % sizes.length];
        input.write(payload.slice(at, at + n));
        at += n;
        await (0, harness_1.sleep)(0);
    }
    const deadline = Date.now() + 3_000;
    while (out.split(NL).filter((l) => l.trim()).length < 20 && Date.now() < deadline)
        await (0, harness_1.sleep)(5);
    input.end();
    judge(out, problems);
    return true;
}
async function partA(ctx, problems) {
    if (await partAInProcess(ctx, problems))
        return;
    const cli = path.join(__dirname, '..', '..', 'cli', 'index.js');
    if (!fs.existsSync(cli)) {
        problems.push(`(a) cannot find the CLI at ${cli}`);
        return;
    }
    const state = ctx.mkdir('mcp-state');
    const child = (0, child_process_1.spawn)(process.execPath, [cli, 'mcp'], {
        cwd: ctx.dir,
        // hermetic: no real agent CLI can be found, so frame 1 (a discover) is slow-ish async work, never a real tool
        env: (() => {
            const empty = ctx.mkdir('empty-home');
            const keep = ['SystemRoot', 'SYSTEMROOT', 'windir', 'TEMP', 'TMP', 'ComSpec'];
            const env = {};
            for (const k of keep)
                if (process.env[k] !== undefined)
                    env[k] = process.env[k];
            return { ...env, PATH: empty, Path: empty, HOME: empty, USERPROFILE: empty, APPDATA: empty, LOCALAPPDATA: empty, CALLMESH_STATE_DIR: state };
        })(),
        stdio: ['pipe', 'pipe', 'pipe'],
        windowsHide: true,
    });
    ctx.defer(() => (0, stop_contract_1.hardKillTree)(child.pid));
    child.stdin.on('error', () => undefined);
    let out = '';
    child.stdout.on('data', (d) => (out += d.toString('utf8')));
    child.stderr.on('data', () => undefined);
    const lines = () => out.split('\n').map((l) => l.trim()).filter(Boolean);
    const payload = frames().join('\n') + '\n';
    const sizes = [7, 13, 3, 29, 5, 41, 11];
    for (let at = 0, i = 0; at < payload.length; i++) {
        const n = sizes[i % sizes.length];
        child.stdin.write(payload.slice(at, at + n));
        at += n;
        await (0, harness_1.sleep)(0); // a macrotask turn, not an answer: the next chunk is written without waiting for any reply
    }
    const deadline = Date.now() + 6_000;
    while (lines().length < 20 && Date.now() < deadline)
        await (0, harness_1.sleep)(10);
    judge(out, problems);
    await (0, stop_contract_1.hardKillTree)(child.pid);
}
function stubSession(build, providerSessionId) {
    return {
        sessionId: 'e6b-session',
        provider: build.provider,
        build,
        getProviderSessionId: () => providerSessionId,
        isClosed: () => false,
        getHistory: () => [],
    };
}
function result(build, turn, extra = {}) {
    return {
        provider: build.provider, buildId: build.id, mode: build.mode, turnNumber: turn.turnNumber, text: 'ok', rawStdout: '', rawStderr: '', events: [],
        exitCode: 0, durationMs: 1, processKilled: true, mediaFiles: [], grantedDirs: [], commandSpec: { executable: 'x', args: [], cwd: turn.cwd }, ...extra,
    };
}
async function partB(ctx, problems) {
    const state = ctx.mkdir('b-state');
    const router = new router_1.CallmeshRouter({ extensions: false });
    const claude = router.getProvider('claude');
    claude.executeSingleCall = async (build, turn) => result(build, turn, { commandSpec: { executable: 'x', args: [], cwd: turn.cwd, env: { E6B_TOKEN: SECRET } } });
    const before = process.env.CALLMESH_STATE_DIR;
    process.env.CALLMESH_STATE_DIR = state;
    let mcp;
    try {
        mcp = new mcp_server_1.CallmeshMcpServer(router, new session_store_1.PersistentSessionStore(path.join(state, 'sessions')), []);
    }
    finally {
        if (before === undefined)
            delete process.env.CALLMESH_STATE_DIR;
        else
            process.env.CALLMESH_STATE_DIR = before;
    }
    const res = await mcp.handleRequest({
        jsonrpc: '2.0',
        id: 1,
        method: 'tools/call',
        params: { name: 'callmesh_single_call', arguments: { provider: 'claude', userInput: 'hi', env: { E6B_TOKEN: SECRET } } },
    });
    const text = JSON.stringify(res);
    if (text.includes(SECRET))
        problems.push('(b) callmesh_single_call returned a raw env value in commandSpec.env');
    else if (!text.includes('E6B_TOKEN'))
        problems.push('(b) the env key vanished from commandSpec.env (keys should stay, values read [hidden])');
}
function partC(ctx, problems) {
    const dir = ctx.mkdir('c-sessions');
    const store = new session_store_1.PersistentSessionStore(dir);
    const build = { id: 'b', provider: 'claude', mode: 'conversational' };
    store.saveSession(stubSession(build, 'first-id'));
    const nodeFs = require('fs');
    const real = nodeFs.writeFileSync;
    let tore = 0;
    nodeFs.writeFileSync = (p, data, opts) => {
        if (String(p).startsWith(dir)) {
            tore++;
            real(p, String(data).slice(0, Math.floor(String(data).length / 2)), opts);
            throw new Error('simulated crash mid-write');
        }
        return real(p, data, opts);
    };
    try {
        store.saveSession(stubSession(build, 'second-id'));
        problems.push('(c) the simulated crash did not reach the save (no write went through fs.writeFileSync)');
    }
    catch {
        /* the crash */
    }
    finally {
        nodeFs.writeFileSync = real;
    }
    const after = store.loadSessionData('e6b-session');
    if (!tore)
        return;
    if (!after)
        problems.push('(c) after a crash mid-write the session file does not parse: the earlier save is lost (writes are in place)');
    else if (after.providerSessionId !== 'first-id')
        problems.push(`(c) after a crash mid-write the file holds '${after.providerSessionId}', expected the earlier 'first-id'`);
    const partial = fs.readdirSync(dir).filter((f) => f.endsWith('.json')).filter((f) => {
        try {
            JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
            return false;
        }
        catch {
            return true;
        }
    });
    if (partial.length)
        problems.push(`(c) a partial file is left under its final name: ${partial.join(',')}`);
}
async function partD(ctx, problems) {
    const dir = ctx.mkdir('d-sessions');
    const cd1 = ctx.mkdir('d-cd1');
    const cd2 = ctx.mkdir('d-cd2');
    const hydrated = [];
    const driver = {
        provider: 'fakebind',
        displayName: 'Fake bind',
        supportsToolless: true,
        async discover() {
            return { provider: 'fakebind', installed: true, binaryPath: process.execPath, Platform: process.platform, searchedPaths: [] };
        },
        async checkAuth() {
            return { authenticated: true, detail: 'fake' };
        },
        createSession(build) {
            let psid;
            return {
                sessionId: `fake-${Math.random().toString(36).slice(2)}`,
                provider: 'fakebind',
                build,
                getProviderSessionId: () => psid,
                getTurnCount: () => 0,
                isClosed: () => false,
                hydrateState(id) {
                    hydrated.push(id);
                    psid = id;
                },
                async sendTurn() {
                    throw new Error('not used');
                },
                async close() { },
            };
        },
    };
    const base = { id: 'bind', provider: 'fakebind', mode: 'conversational', model: 'm1', cd: cd1, cwd: cd1, toolless: true, env: { KEY_A: 'one' }, autoGrantPermissions: false };
    const store = new session_store_1.PersistentSessionStore(dir);
    store.saveSession(stubSession(base, OLD_PSID));
    const variants = [
        { label: 'control (same binding)', build: { ...base }, fences: false },
        { label: 'changed env value, same keys', build: { ...base, env: { KEY_A: 'two' } }, fences: false },
        { label: 'model', build: { ...base, model: 'm2' }, fences: true },
        { label: 'workspace', build: { ...base, cd: cd2, cwd: cd2 }, fences: true },
        { label: 'sandbox (toolless)', build: { ...base, toolless: false }, fences: true },
        { label: 'profile (isolated)', build: { ...base, isolated: false }, fences: true },
        { label: 'env keys', build: { ...base, env: { KEY_A: 'one', KEY_B: 'x' } }, fences: true },
    ];
    for (const v of variants) {
        const router = new router_1.CallmeshRouter({ extensions: false });
        router.registerProvider(driver);
        const mark = hydrated.length;
        try {
            const session = await store.restoreSession(router, 'e6b-session', { build: v.build });
            const used = hydrated.slice(mark).includes(OLD_PSID) || session.getProviderSessionId() === OLD_PSID;
            if (v.fences && used)
                problems.push(`(d) ${v.label} changed but the old provider session was resumed`);
            if (!v.fences && !used)
                problems.push(`(d) ${v.label}: the old provider session was dropped for no binding change`);
        }
        catch (err) {
            problems.push(`(d) ${v.label}: restore threw ${err.message.slice(0, 70)}`);
        }
        finally {
            await router.closeAllSessions().catch(() => undefined);
        }
    }
}
exports.e06b = {
    id: 'E6b',
    step: 6,
    title: 'MCP framing order, redacted commandSpec.env, atomic session store, session binding fence',
    timeoutMs: 15_000,
    async run(ctx) {
        const problems = [];
        const parts = [
            ['(a)', () => partA(ctx, problems)],
            ['(b)', () => partB(ctx, problems)],
            ['(c)', () => partC(ctx, problems)],
            ['(d)', () => partD(ctx, problems)],
        ];
        for (const [name, fn] of parts) {
            const t0 = Date.now();
            try {
                await fn();
                if (process.env.CALLMESH_EVAL_DEBUG)
                    console.error(`E6b part ${name} ${Date.now() - t0} ms`);
            }
            catch (err) {
                problems.push(`${name} threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}${problems.length > 10 ? '; ...' : ''}`);
        return 'framing, redaction, atomic save and binding fence hold';
    },
};
//# sourceMappingURL=e06b-mcp-session.js.map