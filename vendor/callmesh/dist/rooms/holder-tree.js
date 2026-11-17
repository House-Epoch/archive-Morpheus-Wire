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
exports.defaultLeaseDir = defaultLeaseDir;
exports.processTree = processTree;
exports.stopHolderTree = stopHolderTree;
const state_root_1 = require("../process/state-root");
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const stop_contract_1 = require("../process/stop-contract");
const lock_ticket_1 = require("./lock-ticket");
const member_liveness_1 = require("./member-liveness");
/**
 * Before a stale lease is taken over, nothing of its holder may still be running: a holder that died can leave
 * children that keep writing. `stopHolderTree` ends the holder's whole tree and confirms every process of it is gone.
 */
/** Where leases live: <state dir>/rooms/leases (the folder the room manager keeps rooms in, unless it was given one). */
function defaultLeaseDir() {
    const root = (0, state_root_1.defaultStateRoot)();
    return path.join(root, 'rooms', 'leases');
}
function runPosixPs(args) {
    return new Promise((resolve) => {
        (0, child_process_1.execFile)('ps', args, { windowsHide: true, timeout: 15_000, maxBuffer: 16 * 1024 * 1024, env: process.env }, (err, stdout) => resolve(err ? '' : String(stdout)));
    });
}
/** The process (if alive) and every process below it, from the system's process table. Children whose parent is
 *  already gone are still found: the table keeps their parent's number. */
async function processTree(root) {
    const children = new Map();
    const group = [];
    if (process.platform === 'win32') {
        const rows = (await (0, stop_contract_1.listWindowsProcessTable)([root])) || [];
        for (const r of rows) {
            if (!Number.isInteger(r.pid) || !Number.isInteger(r.parent) || r.pid === r.parent)
                continue;
            (children.get(r.parent) ?? children.set(r.parent, []).get(r.parent)).push(r.pid);
        }
    }
    else {
        const out = await runPosixPs(['-A', '-o', 'pid=,ppid=,pgid=']);
        for (const line of out.split(/\r?\n/)) {
            const [pid, ppid, pgid] = line.trim().split(/\s+/).map(Number);
            if (!Number.isInteger(pid) || !Number.isInteger(ppid) || pid === ppid)
                continue;
            (children.get(ppid) ?? children.set(ppid, []).get(ppid)).push(pid);
            // posix: an orphan is re-parented, but it stays in the process group its leader (the holder) started
            if (pgid === root && pid !== root)
                group.push(pid);
        }
    }
    const tree = [];
    const queue = [root, ...group];
    while (queue.length && tree.length < 4096) {
        const p = queue.shift();
        if (tree.includes(p))
            continue;
        tree.push(p);
        queue.push(...(children.get(p) || []));
    }
    return tree.filter((p) => p !== process.pid);
}
/**
 * Ends what is left of a stale ticket's holder and confirms it is gone. A live pid is killed only when it is still
 * the holder ({pid, startMs} match); a pid now owned by another process is left alone (the fence then keeps the old
 * holder from writing). Throws when the tree did not stop: the caller must not take the lease over.
 */
async function stopHolderTree(t, confirmMs = 10_000) {
    const pid = Number(t.pid);
    if (!Number.isInteger(pid) || pid <= 0 || pid === process.pid)
        return;
    let tree;
    if ((0, lock_ticket_1.pidAlive)(pid)) {
        const started = await (0, member_liveness_1.processStartMs)(pid);
        const same = started !== undefined && (typeof t.startMs !== 'number' || Math.abs(started - t.startMs) <= member_liveness_1.START_TOLERANCE_MS);
        if (!same)
            return;
        tree = await processTree(pid);
        await (0, stop_contract_1.hardKillTree)(pid, { wait: true });
        for (const p of tree) {
            if (p !== pid && (0, lock_ticket_1.pidAlive)(p))
                await (0, stop_contract_1.hardKillTree)(p, { wait: true });
        }
    }
    else {
        tree = (await processTree(pid)).filter((p) => p !== pid);
        for (const p of tree) {
            if ((0, lock_ticket_1.pidAlive)(p))
                await (0, stop_contract_1.hardKillTree)(p, { wait: true });
        }
    }
    const deadline = Date.now() + confirmMs;
    while (tree.some((p) => (0, lock_ticket_1.pidAlive)(p))) {
        if (Date.now() > deadline)
            throw Object.assign(new Error("The old holder's processes did not stop: the lease was not taken over"), { code: 'takeover_failed' });
        await new Promise((r) => setTimeout(r, 25));
    }
}
//# sourceMappingURL=holder-tree.js.map