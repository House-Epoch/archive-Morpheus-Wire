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
exports.runLive = runLive;
/**
 * E10 (step 9): the live case. Real agent CLIs, signed in. Never part of the keyless run.
 *
 * Run it from a checkout after `npm run build`:
 *     node dist/cli/index.js eval --live            (or: callmesh eval --live)
 *     node dist/cli/index.js eval --live --json
 * Optional: --providers claude,codex,grok,kimi,muse   (default: every registered driver that is installed)
 *           --timeout-ms 180000                        (per live turn)
 *
 * What it asserts (claret:R4, step 9):
 *  (a) checkExtension(router, id, { live: true }) passes for every chosen provider
 *  (b) one room, every chosen provider a member, more than 24 K of room history already present; one @all post:
 *      every member answers (no silent wedge, no dropout), each reply is chained, verify().ok === true
 *  (c) a steer sent to one member while its turn is running is answered with outcome injected or restarted,
 *      and that member's next reply carries the steer's token
 *  (d) no process started by the run is left alive afterwards (a snapshot of child processes before and after)
 *  (e) the OS sandbox escape check (a workspace-write member cannot write outside its folder) runs once the step 7
 *      sandbox policy exists; until then it is reported as not checked, never as passed
 */
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
function childPids() {
    try {
        if (process.platform === 'win32') {
            const out = (0, child_process_1.execFileSync)('powershell.exe', ['-NoProfile', '-Command', `Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq ${process.pid} } | ForEach-Object { $_.ProcessId }`], { encoding: 'utf8', windowsHide: true });
            return new Set(out.split(/\s+/).filter(Boolean).map(Number));
        }
        const out = (0, child_process_1.execFileSync)('ps', ['-o', 'pid=', '--ppid', String(process.pid)], { encoding: 'utf8' });
        return new Set(out.split(/\s+/).filter(Boolean).map(Number));
    }
    catch {
        return new Set();
    }
}
async function runLive(opts) {
    const { CallmeshRouter } = await Promise.resolve().then(() => __importStar(require('../router')));
    const { checkExtension } = await Promise.resolve().then(() => __importStar(require('../extensions/conformance')));
    const { createRoomSurface } = await Promise.resolve().then(() => __importStar(require('../rooms/room-surface')));
    const flags = opts.flags ?? {};
    const timeoutMs = typeof flags['timeout-ms'] === 'string' ? Number(flags['timeout-ms']) : 180_000;
    const checks = [];
    const t0 = Date.now();
    const step = async (key, fn) => {
        const s = Date.now();
        try {
            const detail = await fn();
            checks.push({ key, status: 'pass', ms: Date.now() - s, detail });
        }
        catch (err) {
            checks.push({ key, status: 'fail', ms: Date.now() - s, detail: err instanceof Error ? err.message : String(err) });
        }
        const c = checks[checks.length - 1];
        if (!opts.json)
            opts.print(`${c.status.toUpperCase().padEnd(4)}  E10.${key}  ${(c.ms / 1000).toFixed(1)}s  ${c.detail}`);
    };
    const stateDir = fs.mkdtempSync(path.join(os.tmpdir(), 'callmesh-eval-live-'));
    const before = childPids();
    const router = new CallmeshRouter();
    let providers = typeof flags.providers === 'string' ? flags.providers.split(',').map((s) => s.trim()).filter(Boolean) : [];
    if (!providers.length) {
        const found = await router.discoverAll();
        providers = Object.entries(found).filter(([, f]) => f.installed).map(([id]) => id);
    }
    try {
        // (a) live conformance per provider
        for (const id of providers) {
            await step(`conformance.${id}`, async () => {
                const r = await checkExtension(router, id, { live: true, timeoutMs });
                const bad = r.checks.filter((c) => c.status === 'fail');
                if (bad.length)
                    throw new Error(bad.map((c) => `${c.key}: ${c.detail}`).join('; ').slice(0, 400));
                return `${r.checks.length} checks`;
            });
        }
        const surface = createRoomSurface(router, { stateDir });
        const rooms = surface.rooms;
        const names = providers.map((p) => `${p.replace(/[^a-z0-9]/g, '')}1`);
        const room = rooms.create({
            name: 'eval-live',
            principals: ['eve'],
            members: providers.map((p, i) => ({ name: names[i], provider: p })),
        });
        // (b) a parallel round over more than 24 K of history
        await step('round', async () => {
            const filler = 'background note '.repeat(120);
            for (let i = 0; i < 16; i++)
                await rooms.post(room.id, { from: 'eve', text: `history ${i}: ${filler}`, deliver: false });
            const hist = rooms.read(room.id, { limit: 1000 }).reduce((n, m) => n + m.text.length, 0);
            if (hist <= 24_000)
                throw new Error(`history only ${hist} chars`);
            const res = await rooms.post(room.id, { from: 'eve', text: '@all Reply with exactly: LIVE-OK followed by your own name.' });
            const answered = new Set(res.replies.map((r) => r.from));
            const missing = names.filter((n) => !answered.has(n));
            if (missing.length)
                throw new Error(`no reply from ${missing.join(', ')} (stopped: ${res.stoppedBy ?? 'none'})`);
            const v = rooms.verify(room.id);
            if (!v.ok)
                throw new Error(`ledger broken: ${v.reason}`);
            return `${names.length} replies over ${hist} chars of history; ledger intact`;
        });
        // (c) a live mid-turn steer
        await step('steer', async () => {
            const target = names[0];
            const running = rooms.post(room.id, { from: 'eve', text: `@${target} Count slowly from 1 to 30, one number per line, then stop.` });
            await new Promise((r) => setTimeout(r, 4_000));
            const s = await rooms.steer(room.id, { from: 'eve', to: target, text: 'Stop counting. Reply with exactly: STEERED-OK', waitMs: 60_000 });
            await running;
            if (s.outcome !== 'injected' && s.outcome !== 'restarted')
                throw new Error(`steer outcome ${s.outcome}`);
            const last = rooms.read(room.id, { limit: 20 }).filter((m) => m.from === target).at(-1);
            if (!last || !/STEERED-OK/.test(last.text))
                throw new Error(`${target} did not act on the steer: ${JSON.stringify(last?.text?.slice(0, 120))}`);
            return `outcome ${s.outcome}; ${target} acted on it`;
        });
        rooms.close(room.id);
        // (e) the sandbox escape check needs the step 7 policy
        checks.push({ key: 'sandbox-escape', status: 'not-checked', ms: 0, detail: 'needs the step 7 sandbox policy seam' });
        if (!opts.json)
            opts.print('SKIP  E10.sandbox-escape  not checked: needs the step 7 sandbox policy seam');
    }
    finally {
        // (d) nothing left running
        await new Promise((r) => setTimeout(r, 1_000));
        const left = [...childPids()].filter((p) => !before.has(p));
        checks.push({ key: 'orphans', status: left.length ? 'fail' : 'pass', ms: 0, detail: left.length ? `left running: ${left.join(', ')}` : '0 processes left' });
        if (!opts.json)
            opts.print(`${left.length ? 'FAIL' : 'PASS'}  E10.orphans  ${checks[checks.length - 1].detail}`);
        fs.rmSync(stateDir, { recursive: true, force: true });
    }
    const failed = checks.filter((c) => c.status === 'fail').length;
    const summary = `RESULT  E10 live: ${checks.length - failed}/${checks.length} checks not failing in ${((Date.now() - t0) / 1000).toFixed(1)}s (providers: ${providers.join(', ') || 'none'})`;
    if (opts.json)
        opts.print(JSON.stringify({ id: 'E10', providers, checks, totalMs: Date.now() - t0, passed: failed === 0 }, null, 2));
    else
        opts.print(summary);
    return failed === 0 && providers.length > 0 ? 0 : 1;
}
//# sourceMappingURL=live.js.map