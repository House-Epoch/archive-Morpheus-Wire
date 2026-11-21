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
exports.PathLeaseTable = void 0;
exports.globsOverlap = globsOverlap;
exports.pathLeaseTableFor = pathLeaseTableFor;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const lock_ticket_1 = require("./lock-ticket");
const holder_tree_1 = require("./holder-tree");
function segments(glob) {
    return glob.replace(/\\/g, '/').replace(/^\.\//, '').split('/').filter((s) => s !== '' && s !== '.');
}
const hasWild = (s) => /[*?[\]{}]/.test(s);
function segRegex(seg) {
    const body = seg.replace(/[.+^$()|\\]/g, '\\$&').replace(/\*/g, '[^/]*').replace(/\?/g, '[^/]');
    return new RegExp(`^${body}$`);
}
/** Whether two segments can match one common name. */
function segmentsMeet(a, b) {
    const wa = hasWild(a);
    const wb = hasWild(b);
    if (!wa && !wb)
        return a === b;
    if (wa && !wb)
        return /[[\]{}]/.test(a) || segRegex(a).test(b);
    if (!wa && wb)
        return /[[\]{}]/.test(b) || segRegex(b).test(a);
    return true; // two patterns: assume they meet
}
function meet(a, i, b, j) {
    if (i === a.length && j === b.length)
        return true;
    if (i < a.length && a[i] === '**')
        return meet(a, i + 1, b, j) || (j < b.length && meet(a, i, b, j + 1));
    if (j < b.length && b[j] === '**')
        return meet(a, i, b, j + 1) || (i < a.length && meet(a, i + 1, b, j));
    if (i === a.length || j === b.length)
        return false;
    return segmentsMeet(a[i], b[j]) && meet(a, i + 1, b, j + 1);
}
/** True when some path could match both globs. */
function globsOverlap(a, b) {
    return meet(segments(a), 0, segments(b), 0);
}
const anyOverlap = (a, b) => a.some((x) => b.some((y) => globsOverlap(x, y)));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let arrivals = 0;
class PathLeaseTable {
    dir;
    own;
    pollMs;
    /** `dir` = the table's folder (shared by every process that names it); none = a private table of its own. */
    constructor(dir, opts = {}) {
        this.own = !dir;
        this.dir = dir ?? fs.mkdtempSync(path.join(os.tmpdir(), 'callmesh-paths-'));
        fs.mkdirSync(this.dir, { recursive: true });
        this.pollMs = opts.pollMs ?? 10;
    }
    /** Resolves once no earlier live claim of another holder overlaps `globs`. */
    async acquire(globs, holder, opts = {}) {
        const list = (globs || []).map(String).filter(Boolean);
        if (!list.length)
            throw new Error('A path lease needs at least one glob');
        const leaseMs = opts.leaseMs ?? lock_ticket_1.LOCK_LEASE_MS;
        const now = Date.now();
        const token = crypto.randomBytes(6).toString('hex');
        const name = `${String(now).padStart(15, '0')}-${String(arrivals++).padStart(6, '0')}-${process.pid}-${token}.ticket`;
        const file = path.join(this.dir, name);
        const ticket = {
            pid: process.pid, startMs: lock_ticket_1.PROCESS_START_MS, leaseUntilMs: now + leaseMs, fence: now, token, since: new Date(now).toISOString(),
            holder: String(holder), globs: list,
        };
        if ((0, lock_ticket_1.writeTicketExclusive)(file, ticket) !== 'ok')
            throw new Error('Could not write the path lease ticket');
        // a waiting claim renews too: it must never look abandoned while it waits
        const renew = setInterval(() => (0, lock_ticket_1.renewTicket)(file, token, leaseMs), Math.max(10, Math.min(lock_ticket_1.LEASE_RENEW_MS, Math.floor(leaseMs / 3))));
        renew.unref?.();
        const release = () => {
            clearInterval(renew);
            try {
                fs.unlinkSync(file);
            }
            catch { /* taken over or gone */ }
            if (this.own) {
                try {
                    fs.rmdirSync(this.dir);
                }
                catch { /* still in use */ }
            }
        };
        const deadline = opts.waitMs === undefined ? Infinity : Date.now() + Math.max(0, opts.waitMs);
        try {
            while (await this.blocked(name, ticket)) {
                if (Date.now() >= deadline)
                    throw Object.assign(new Error(`The paths ${list.join(', ')} are claimed by another holder`), { code: 'path_busy' });
                await sleep(this.pollMs);
            }
        }
        catch (err) {
            release();
            throw err;
        }
        const held = () => (0, lock_ticket_1.holdsTicket)(file, token);
        return {
            id: name,
            held,
            fencedWrite: (target, data) => {
                if (!held())
                    throw Object.assign(new Error('Fenced out: this path lease was taken over'), { code: 'fenced_out' });
                fs.writeFileSync(target, data);
            },
            release,
        };
    }
    /** Releases a claim by id, from any process. False when there is no such claim. */
    releaseById(id) {
        if (!/^[0-9]+-[0-9]+-[0-9]+-[0-9a-f]+\.ticket$/.test(id))
            return false;
        try {
            fs.unlinkSync(path.join(this.dir, id));
            return true;
        }
        catch {
            return false;
        }
    }
    /** The claims now holding, oldest first (for progress views and tests). */
    held() {
        const out = [];
        const seen = [];
        for (const f of this.names()) {
            const t = (0, lock_ticket_1.readTicket)(path.join(this.dir, f));
            if (!t || t === 'unreadable' || (0, lock_ticket_1.staleTicket)(t))
                continue;
            const tk = t;
            if (!seen.some((o) => o.holder !== tk.holder && anyOverlap(o.globs || [], tk.globs || [])))
                out.push({ holder: String(tk.holder), globs: tk.globs || [], pid: tk.pid });
            seen.push(tk);
        }
        return out;
    }
    names() {
        try {
            return fs.readdirSync(this.dir).filter((f) => f.endsWith('.ticket')).sort();
        }
        catch {
            return [];
        }
    }
    async blocked(mine, me) {
        for (const f of this.names()) {
            if (f >= mine)
                break;
            const p = path.join(this.dir, f);
            const t = (0, lock_ticket_1.readTicket)(p);
            if (t === undefined)
                continue;
            if (t === 'unreadable')
                return true; // being written this instant: wait for it
            const why = Object.keys(t).length ? (0, lock_ticket_1.staleTicket)(t) : 'its ticket is damaged';
            if (why) {
                // nothing of an abandoned claim's holder may still run when its claim goes away
                await (0, holder_tree_1.stopHolderTree)(t);
                const again = (0, lock_ticket_1.readTicket)(p);
                if (again && again !== 'unreadable' && again.token === t.token) {
                    try {
                        fs.unlinkSync(p);
                    }
                    catch { /* someone else cleared it */ }
                }
                continue;
            }
            if (t.holder !== me.holder && anyOverlap(t.globs || [], me.globs || []))
                return true;
        }
        return false;
    }
}
exports.PathLeaseTable = PathLeaseTable;
/** The table for a shared folder, kept in `leaseDir` (default <state dir>/rooms/leases): rooms and processes that
 *  share the folder share its table. */
function pathLeaseTableFor(folder, leaseDir = (0, holder_tree_1.defaultLeaseDir)()) {
    let key = path.resolve(folder);
    try {
        key = fs.realpathSync.native(key);
    }
    catch { /* not there yet: keep the resolved path */ }
    if (process.platform === 'win32')
        key = key.toLowerCase();
    return new PathLeaseTable(path.join(leaseDir, 'paths', crypto.createHash('sha256').update(key).digest('hex').slice(0, 32)));
}
//# sourceMappingURL=path-leases.js.map