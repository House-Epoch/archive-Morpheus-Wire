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
exports.LEASE_RENEW_MS = exports.LOCK_LEASE_MS = exports.PROCESS_START_MS = void 0;
exports.pidAlive = pidAlive;
exports.staleTicket = staleTicket;
exports.writeTicketExclusive = writeTicketExclusive;
exports.readTicket = readTicket;
exports.renewTicket = renewTicket;
exports.holdsTicket = holdsTicket;
exports.releaseTicket = releaseTicket;
const fs = __importStar(require("fs"));
/**
 * The one ticket every lock and lease writes (R6): who holds it ({pid, startMs}), until when it holds without renewal
 * (its lease), and its fence. Room and member locks, path leases and the promote lease all write and read it here.
 * Identity is read in-process: no helper process is started to decide whether a ticket is stale.
 */
/** When this process started, in ms since the epoch: with the pid, the identity a ticket names. */
exports.PROCESS_START_MS = Math.round(Date.now() - process.uptime() * 1000);
/** How long a ticket stays valid without being renewed. A holder renews its ticket while it holds. */
exports.LOCK_LEASE_MS = 30_000;
exports.LEASE_RENEW_MS = 10_000;
function pidAlive(pid) {
    if (!Number.isInteger(pid) || pid <= 0)
        return false;
    try {
        process.kill(pid, 0);
        return true;
    }
    catch (err) {
        return err.code === 'EPERM';
    }
}
/** Why a ticket no longer holds its lock, or undefined while it does. */
function staleTicket(t, now = Date.now()) {
    const pid = Number(t.pid);
    if (!pidAlive(pid))
        return 'its process is gone';
    if (typeof t.leaseUntilMs === 'number' && t.leaseUntilMs < now)
        return 'its lease ran out';
    if (pid === process.pid && typeof t.startMs === 'number' && Math.abs(t.startMs - exports.PROCESS_START_MS) > 2_000)
        return 'its pid was reused';
    return undefined;
}
/** Writes a ticket only if no ticket is there. 'busy' = Windows is still letting go of an old file: try again. */
function writeTicketExclusive(file, ticket) {
    try {
        fs.writeFileSync(file, JSON.stringify(ticket), { flag: 'wx' });
        return 'ok';
    }
    catch (err) {
        const code = err.code;
        if (code === 'EPERM' || code === 'EACCES' || code === 'EBUSY')
            return 'busy';
        if (code === 'EEXIST')
            return 'exists';
        throw err;
    }
}
/**
 * Reads a ticket. undefined = no ticket; 'unreadable' = being written this instant or damaged (an old unreadable
 * ticket, more than 5 s old, reads as an abandoned one: {}).
 */
function readTicket(file) {
    let raw;
    try {
        raw = fs.readFileSync(file, 'utf8');
    }
    catch {
        return undefined;
    }
    try {
        return JSON.parse(raw);
    }
    catch {
        try {
            return Date.now() - fs.statSync(file).mtimeMs < 5000 ? 'unreadable' : {};
        }
        catch {
            return undefined;
        }
    }
}
/** Renews a ticket this holder (token) still holds. False when it is gone or taken over. */
function renewTicket(file, token, leaseMs = exports.LOCK_LEASE_MS) {
    try {
        const held = JSON.parse(fs.readFileSync(file, 'utf8'));
        if (held.token !== token)
            return false;
        held.leaseUntilMs = Date.now() + leaseMs;
        const tmp = file + '.' + token + '.tmp';
        fs.writeFileSync(tmp, JSON.stringify(held));
        fs.renameSync(tmp, file);
        return true;
    }
    catch {
        return false;
    }
}
/** True while the ticket at `file` is still this holder's (token). */
function holdsTicket(file, token) {
    const t = readTicket(file);
    return !!t && t !== 'unreadable' && t.token === token;
}
/** Removes the ticket if this holder (token) still holds it. */
function releaseTicket(file, token) {
    try {
        if (JSON.parse(fs.readFileSync(file, 'utf8')).token === token)
            fs.unlinkSync(file);
    }
    catch { /* already gone */ }
}
//# sourceMappingURL=lock-ticket.js.map