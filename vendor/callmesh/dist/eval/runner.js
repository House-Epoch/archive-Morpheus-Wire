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
exports.defaultRoot = defaultRoot;
exports.selectCases = selectCases;
exports.runCases = runCases;
exports.formatCaseLine = formatCaseLine;
exports.formatSummary = formatSummary;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("./harness");
const stop_contract_1 = require("../process/stop-contract");
/** The repository root: the folder above dist/ (or above src/ when run from source). */
function defaultRoot() {
    return path.resolve(__dirname, '..', '..');
}
function selectCases(all, opts) {
    let list = all;
    if (opts.upToStep !== undefined)
        list = list.filter((c) => c.step <= opts.upToStep);
    if (opts.only && opts.only.length) {
        const want = new Set(opts.only.map((s) => s.toUpperCase()));
        list = list.filter((c) => want.has(c.id.toUpperCase()));
    }
    return list;
}
function withTimeout(p, ms, id) {
    let t;
    return Promise.race([
        p.finally(() => t && clearTimeout(t)),
        new Promise((_, reject) => {
            t = setTimeout(() => reject(new Error(`${id} hung: no result in ${ms} ms`)), ms);
        }),
    ]);
}
/** Runs cases one after another (timing bounds are measured, so never two at once). */
async function runCases(cases, opts = {}) {
    const root = opts.root ?? defaultRoot();
    const runDir = (0, harness_1.tmpDir)('callmesh-eval-run-');
    const results = [];
    const allOrphans = [];
    const t0 = Date.now();
    try {
        for (const c of cases) {
            const pidDir = path.join(runDir, c.id);
            fs.mkdirSync(pidDir, { recursive: true });
            const ctx = (0, harness_1.createContext)(root, pidDir, c.id);
            const started = Date.now();
            let status = 'pass';
            let detail = '';
            try {
                const note = await withTimeout(c.run(ctx), c.timeoutMs ?? 10_000, c.id);
                detail = note || 'ok';
            }
            catch (err) {
                status = 'fail';
                detail = err instanceof Error ? err.message : String(err);
            }
            await ctx.cleanup();
            const ms = Date.now() - started;
            const left = (0, harness_1.orphans)(pidDir);
            if (left.length) {
                status = 'fail';
                detail += `; ${left.length} orphan process(es) left: ${left.join(', ')}`;
                allOrphans.push(...left);
                await Promise.all(left.map((pid) => (0, stop_contract_1.hardKillTree)(pid, { wait: true })));
            }
            const r = { id: c.id, step: c.step, title: c.title, status, ms, detail, orphans: left };
            results.push(r);
            opts.onResult?.(r);
        }
    }
    finally {
        (0, harness_1.rmrf)(runDir);
    }
    return { results, totalMs: Date.now() - t0, passed: results.every((r) => r.status === 'pass'), orphans: allOrphans };
}
function formatCaseLine(r) {
    const secs = (r.ms / 1000).toFixed(2).padStart(6);
    return `${r.status === 'pass' ? 'PASS' : 'FAIL'}  ${r.id.padEnd(4)} step ${r.step}  ${secs}s  ${r.title}${r.status === 'pass' ? '' : ' - ' + r.detail}`;
}
function formatSummary(run, budgetMs = 15_000) {
    const passed = run.results.filter((r) => r.status === 'pass').length;
    const over = run.totalMs > budgetMs ? ` OVER the ${budgetMs / 1000}s budget` : ` (budget ${budgetMs / 1000}s)`;
    return `RESULT  ${passed}/${run.results.length} passed in ${(run.totalMs / 1000).toFixed(2)}s${over}; orphans ${run.orphans.length}`;
}
//# sourceMappingURL=runner.js.map