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
exports.ModelCatalog = exports.DEFAULT_PROOF_MAX_AGE_MS = void 0;
const state_root_1 = require("../process/state-root");
const crypto = __importStar(require("node:crypto"));
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const lock_ticket_1 = require("../rooms/lock-ticket");
const DAY_MS = 24 * 60 * 60 * 1000;
/**
 * Default age after which a saved list no longer proves a model is missing (a stale list answers 'unverifiable', never 'unknown').
 * A list older than the daily refresh interval can only be in hand because the tool could not be asked again.
 */
exports.DEFAULT_PROOF_MAX_AGE_MS = DAY_MS;
/** How long a refresh waits for another writer's hold of models.json before it gives up saving (its list is still returned). */
const LOCK_WAIT_MS = 10_000;
function sleepSync(ms) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}
function reason(err) {
    return err instanceof Error ? err.message : String(err);
}
/**
 * Remembers each family's model list on disk (`<state dir>/models.json`) so the tools are asked at most once a day.
 * The lists themselves always come from the tools; nothing here is hard-coded.
 */
class ModelCatalog {
    router;
    file;
    maxAgeMs;
    proofMaxAgeMs;
    /**
     * `maxAgeMs`: how long a saved list is used before the tool is asked again (default one day).
     * `proofMaxAgeMs`: how old a saved list may be and still prove a model does not exist (default DEFAULT_PROOF_MAX_AGE_MS).
     */
    constructor(router, opts = {}) {
        this.router = router;
        const dir = opts.stateDir || (0, state_root_1.defaultStateRoot)();
        this.file = path.join(dir, 'models.json');
        this.maxAgeMs = typeof opts.maxAgeMs === 'number' && opts.maxAgeMs >= 0 ? opts.maxAgeMs : DAY_MS;
        this.proofMaxAgeMs = typeof opts.proofMaxAgeMs === 'number' && opts.proofMaxAgeMs > 0 ? opts.proofMaxAgeMs : exports.DEFAULT_PROOF_MAX_AGE_MS;
    }
    load() {
        try {
            const raw = JSON.parse(fs.readFileSync(this.file, 'utf8'));
            const lists = raw && typeof raw === 'object' && raw.lists && typeof raw.lists === 'object' && !Array.isArray(raw.lists) ? raw.lists : {};
            const out = {};
            for (const [key, value] of Object.entries(lists)) {
                const v = value;
                if (v && typeof v === 'object' && Array.isArray(v.models) && typeof v.fetchedAt === 'string')
                    out[key] = v;
            }
            return out;
        }
        catch {
            return {};
        }
    }
    save(lists) {
        const dir = path.dirname(this.file);
        fs.mkdirSync(dir, { recursive: true });
        const tmp = `${this.file}.${process.pid}.${Date.now()}.tmp`;
        fs.writeFileSync(tmp, JSON.stringify({ lists }, null, 2) + '\n', 'utf8');
        for (let attempt = 0;; attempt++) {
            try {
                fs.renameSync(tmp, this.file);
                return;
            }
            catch (err) {
                const code = err.code;
                if ((code === 'EPERM' || code === 'EBUSY') && attempt < 10) {
                    sleepSync(20 * (attempt + 1));
                    continue;
                }
                try {
                    fs.rmSync(tmp, { force: true });
                }
                catch {
                    /* ignore */
                }
                throw err;
            }
        }
    }
    /**
     * Runs `fn` while this process holds the catalog's lock (`models.json.lock`, the engine's lock ticket): the one place the
     * read, merge and save of models.json happen, so no other process can save between this one's read and its write.
     * A ticket whose owner is gone, whose lease ran out or whose pid was reused is taken over at once (staleTicket).
     */
    withLock(fn) {
        const lock = `${this.file}.lock`;
        fs.mkdirSync(path.dirname(lock), { recursive: true });
        const token = crypto.randomBytes(6).toString('hex');
        const deadline = Date.now() + LOCK_WAIT_MS;
        let fence = 1;
        for (;;) {
            const now = Date.now();
            const ticket = { pid: process.pid, startMs: lock_ticket_1.PROCESS_START_MS, leaseUntilMs: now + lock_ticket_1.LOCK_LEASE_MS, fence, token, since: new Date(now).toISOString() };
            const wrote = (0, lock_ticket_1.writeTicketExclusive)(lock, ticket);
            if (wrote === 'ok')
                break;
            if (wrote === 'exists') {
                const read = (0, lock_ticket_1.readTicket)(lock);
                // undefined: released this instant. 'unreadable': being written this instant (an old damaged one reads as {} = abandoned)
                if (read !== undefined && read !== 'unreadable' && (0, lock_ticket_1.staleTicket)(read)) {
                    // clear it only if it is still the very ticket judged abandoned, never one taken in between
                    const again = (0, lock_ticket_1.readTicket)(lock);
                    if (again !== undefined && again !== 'unreadable' && again.token === read.token && again.pid === read.pid) {
                        if (typeof read.fence === 'number')
                            fence = read.fence + 1;
                        try {
                            fs.unlinkSync(lock);
                        }
                        catch { /* someone else cleared it */ }
                    }
                    continue;
                }
            }
            // 'busy': Windows is still letting go of an old file; a live holder: wait for it
            if (Date.now() > deadline)
                throw new Error(`the model list file is locked by another process (${lock})`);
            sleepSync(5 + Math.floor(Math.random() * 15));
        }
        try {
            return fn();
        }
        finally {
            (0, lock_ticket_1.releaseTicket)(lock, token);
        }
    }
    /** Puts one provider's list into models.json: read, merge and save as one unit across processes. */
    store(provider, list) {
        this.withLock(() => {
            const lists = this.load();
            const kept = lists[provider];
            // the whole entry of one fetch, never a mix; a list fetched later than this one is not replaced by it
            if (kept && Date.parse(kept.fetchedAt) > Date.parse(list.fetchedAt))
                return;
            lists[provider] = list;
            this.save(lists);
        });
    }
    fresh(list) {
        const at = Date.parse(list.fetchedAt);
        if (!Number.isFinite(at))
            return false;
        const age = Date.now() - at;
        return this.maxAgeMs > 0 && age >= 0 && age < this.maxAgeMs;
    }
    async get(provider, opts = {}) {
        const lists = this.load();
        const cached = lists[provider];
        if (cached && !opts.refresh && this.fresh(cached))
            return cached;
        try {
            const list = await this.router.listModels(provider);
            // Empty or malformed discovery is not evidence that a whole family's models
            // disappeared. Retain the last complete observation with its original age.
            if (!list || list.provider !== provider || !Array.isArray(list.models) || !list.models.length ||
                !list.models.every(model => typeof model?.id === 'string' && model.id.trim().length > 0) ||
                !Number.isFinite(Date.parse(list.fetchedAt))) {
                throw new Error('Model discovery returned an empty or invalid observation; previous evidence retained');
            }
            try {
                this.store(provider, list);
            }
            catch {
                /* an unwritable cache must not hide a list we just got */
            }
            return list;
        }
        catch (err) {
            if (cached)
                return { ...cached, stale: true, error: reason(err) };
            throw err;
        }
    }
    async all(opts = {}) {
        const ids = this.router.listProviders();
        const out = {};
        await Promise.all(ids.map(async (id) => {
            try {
                out[id] = await this.get(id, opts);
            }
            catch (err) {
                out[id] = { error: reason(err) };
            }
        }));
        const ordered = {};
        for (const id of ids)
            ordered[id] = out[id];
        return ordered;
    }
    /** True when the list cannot prove a model missing: the tool could not be asked again just now, or it is older than the proof age limit. */
    tooOldToProve(list) {
        if (list.stale === true)
            return true;
        const at = Date.parse(list.fetchedAt);
        if (!Number.isFinite(at))
            return true;
        const age = Date.now() - at;
        return age < 0 || age >= this.proofMaxAgeMs;
    }
    /** True when the provider's driver can be asked for its models (so a refresh is worth suggesting). */
    canRefresh(provider) {
        if (typeof this.router.getProvider !== 'function')
            return true;
        try {
            return typeof this.router.getProvider(provider).listModels === 'function';
        }
        catch {
            return false;
        }
    }
    async check(provider, model) {
        const refreshHint = `callmesh models ${provider} --refresh`;
        let list;
        try {
            list = await this.get(provider);
        }
        catch (err) {
            const refreshable = this.canRefresh(provider);
            return {
                status: 'unverifiable',
                reason: 'never_fetched',
                refreshable,
                models: [],
                message: `${provider}'s models were never fetched, so "${model}" could not be checked: ${reason(err)}` +
                    (refreshable ? `. A refresh may settle it: ${refreshHint}` : ''),
            };
        }
        const ids = list.models.map((m) => m.id);
        const wanted = String(model).trim().toLowerCase();
        // a listed model is accepted whatever the age or scope of the list
        if (ids.some((id) => id.toLowerCase() === wanted))
            return { status: 'known', models: ids };
        // a list that is only examples never proves absence
        if (!list.complete) {
            return {
                status: 'unverifiable',
                reason: 'partial',
                refreshable: false,
                models: ids,
                message: `${provider} does not publish a full list of its models (${list.note || list.source}), so "${model}" could not be checked`,
            };
        }
        // a complete list proves absence only while it is fresh
        if (this.tooOldToProve(list)) {
            const refreshable = this.canRefresh(provider);
            return {
                status: 'unverifiable',
                reason: 'stale',
                since: list.fetchedAt,
                refreshable,
                models: ids,
                message: `${provider}'s model list is stale (fetched ${list.fetchedAt}${list.error ? `; the refresh failed: ${list.error}` : ''}), so "${model}" could not be checked` +
                    (refreshable ? `. A refresh may settle it: ${refreshHint}` : ''),
            };
        }
        return {
            status: 'unknown',
            models: ids,
            message: `"${model}" is not one of ${provider}'s models: ${ids.join(', ')}`,
        };
    }
}
exports.ModelCatalog = ModelCatalog;
//# sourceMappingURL=model-catalog.js.map