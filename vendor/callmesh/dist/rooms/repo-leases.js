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
exports.canonicalRepoKey = canonicalRepoKey;
exports.acquireRepoLease = acquireRepoLease;
exports.takeover = takeover;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const lock_ticket_1 = require("./lock-ticket");
const holder_tree_1 = require("./holder-tree");
function realpath(p) {
    try {
        return fs.realpathSync.native(p);
    }
    catch {
        return path.resolve(p);
    }
}
/** The git common directory of the repository `cd` belongs to, found on disk without running git. */
function gitCommonDir(cd) {
    let dir = path.resolve(cd);
    for (let i = 0; i < 64; i++) {
        const dotGit = path.join(dir, '.git');
        let st;
        try {
            st = fs.statSync(dotGit);
        }
        catch {
            st = undefined;
        }
        if (st?.isDirectory())
            return dotGit;
        if (st?.isFile()) {
            // a linked worktree: ".git" names its private git dir, whose "commondir" names the shared one
            const m = /^gitdir:\s*(.+)\s*$/m.exec(fs.readFileSync(dotGit, 'utf8'));
            if (m) {
                const gitDir = path.resolve(dir, m[1].trim());
                try {
                    return path.resolve(gitDir, fs.readFileSync(path.join(gitDir, 'commondir'), 'utf8').trim());
                }
                catch {
                    return gitDir;
                }
            }
        }
        const up = path.dirname(dir);
        if (up === dir)
            return undefined;
        dir = up;
    }
    return undefined;
}
/** One key per repository: the real path of its git common directory (lower-cased on Windows). A folder outside
 *  any repository is its own key. */
function canonicalRepoKey(cd) {
    const key = realpath(gitCommonDir(cd) ?? cd);
    return process.platform === 'win32' ? key.toLowerCase() : key;
}
function files(key, dir = (0, holder_tree_1.defaultLeaseDir)()) {
    const base = path.join(dir, 'repo', crypto.createHash('sha256').update(key).digest('hex').slice(0, 32));
    fs.mkdirSync(path.dirname(base), { recursive: true });
    return { lock: base + '.lock', fence: base + '.fence' };
}
function readFence(file) {
    try {
        const n = Number(fs.readFileSync(file, 'utf8').trim());
        return Number.isFinite(n) && n > 0 ? n : 0;
    }
    catch {
        return 0;
    }
}
function writeFence(file, fence) {
    if (readFence(file) >= fence)
        return;
    const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
    fs.writeFileSync(tmp, String(fence));
    try {
        fs.renameSync(tmp, file);
    }
    catch {
        try {
            fs.unlinkSync(tmp);
        }
        catch { /* ignore */ }
    }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
/** One attempt to write the ticket. undefined = someone holds it. */
function tryGrant(key, holder, ttlMs, opts, floor = 0) {
    const f = files(key, opts.dir);
    const now = Date.now();
    const fence = Math.max(readFence(f.fence), floor) + 1;
    const token = crypto.randomBytes(8).toString('hex');
    const ticket = { pid: holder.pid, startMs: holder.startMs, leaseUntilMs: now + Math.max(1, ttlMs), fence, token, since: new Date(now).toISOString() };
    if ((0, lock_ticket_1.writeTicketExclusive)(f.lock, ticket) !== 'ok')
        return undefined;
    writeFence(f.fence, fence);
    const renew = opts.renew !== false && holder.pid === process.pid
        ? setInterval(() => (0, lock_ticket_1.renewTicket)(f.lock, token, ttlMs), Math.max(10, Math.min(lock_ticket_1.LEASE_RENEW_MS, Math.floor(ttlMs / 3))))
        : undefined;
    renew?.unref?.();
    const held = () => (0, lock_ticket_1.holdsTicket)(f.lock, token) && readFence(f.fence) === fence;
    return {
        fence,
        held,
        fencedWrite: (file, data) => {
            if (!held())
                throw Object.assign(new Error(`Fenced out: lease fence ${fence} is no longer current`), { code: 'fenced_out' });
            fs.writeFileSync(file, data);
        },
        release: () => {
            if (renew)
                clearInterval(renew);
            (0, lock_ticket_1.releaseTicket)(f.lock, token);
        },
    };
}
async function acquireRepoLease(key, holder, ttlMs, opts = {}) {
    const f = files(key, opts.dir);
    for (;;) {
        const lease = tryGrant(key, holder, ttlMs, opts);
        if (lease)
            return lease;
        const t = (0, lock_ticket_1.readTicket)(f.lock);
        if (t === undefined || t === 'unreadable') {
            await sleep(20);
            continue;
        }
        const pid = Number(t.pid);
        if (Object.keys(t).length && (0, lock_ticket_1.pidAlive)(pid)) {
            await sleep(50); // held (or past its lease with its holder still running: that is takeover's call)
            continue;
        }
        // the holder process is gone: nothing of its tree may still run before the lease changes hands
        await (0, holder_tree_1.stopHolderTree)(t);
        const again = (0, lock_ticket_1.readTicket)(f.lock);
        if (again && again !== 'unreadable' && again.token === t.token) {
            try {
                fs.unlinkSync(f.lock);
            }
            catch { /* someone else cleared it */ }
        }
    }
}
/** Takes over an expired lease (see the module note). Refuses a live one with code lease_live. */
async function takeover(key, holder, ttlMs = 10 * 60_000, opts = {}) {
    const f = files(key, opts.dir);
    const t = (0, lock_ticket_1.readTicket)(f.lock);
    const ticket = t && t !== 'unreadable' ? t : undefined;
    if (t === 'unreadable' || (ticket && (0, lock_ticket_1.pidAlive)(Number(ticket.pid)) && typeof ticket.leaseUntilMs === 'number' && ticket.leaseUntilMs > Date.now())) {
        throw Object.assign(new Error('The lease is still live: wait for it or for it to expire'), { code: 'lease_live' });
    }
    if (ticket) {
        await (0, holder_tree_1.stopHolderTree)(ticket);
        const again = (0, lock_ticket_1.readTicket)(f.lock);
        if (again && again !== 'unreadable' && again.token === ticket.token) {
            try {
                fs.unlinkSync(f.lock);
            }
            catch { /* someone else cleared it */ }
        }
    }
    const lease = tryGrant(key, holder, ttlMs, opts, typeof ticket?.fence === 'number' ? ticket.fence : 0);
    if (!lease)
        throw Object.assign(new Error('Another holder took the lease first'), { code: 'lease_live' });
    return lease;
}
//# sourceMappingURL=repo-leases.js.map