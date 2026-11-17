"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.WorkerPool = void 0;
const node_crypto_1 = __importDefault(require("node:crypto"));
const node_fs_1 = __importDefault(require("node:fs"));
const node_path_1 = __importDefault(require("node:path"));
const FOREVER = Number.MAX_SAFE_INTEGER;
class WorkerPool {
    o;
    maxConcurrent;
    maxAttempts;
    pauseAfter;
    pauseMs;
    backoffMs;
    records = {};
    live = 0;
    peakLive = 0;
    liveByProvider = new Map();
    consecutiveFails = new Map();
    pausedUntil = new Map();
    constructor(o) {
        this.o = o;
        if (!o.providers.length)
            throw new Error('WorkerPool needs at least one connected provider');
        this.maxConcurrent = o.maxConcurrent ?? 10;
        this.maxAttempts = Math.max(1, o.maxAttemptsPerItem ?? 1);
        this.pauseAfter = o.pauseAfterConsecutiveFailures ?? 3;
        this.pauseMs = o.pauseMs ?? 60_000;
        this.backoffMs = o.backoffMs ?? ((a) => Math.min(250 * 2 ** (a - 1), 8_000));
    }
    async run(items) {
        if (!this.o.pickProvider && this.o.providers.length > 1) {
            const unassigned = items.filter((it) => !it.provider).map((it) => it.id);
            if (unassigned.length) {
                throw new Error(`WorkerPool does not choose providers: set a provider on each item or supply pickProvider (no provider for ${unassigned.slice(0, 5).join(', ')}${unassigned.length > 5 ? ', ...' : ''})`);
            }
        }
        this.load();
        for (const it of items) {
            const inputDigest = digestInput(it.input);
            const r = this.records[it.id];
            // A saved record only counts for the input it was made from.
            if (!r || r.inputDigest !== inputDigest)
                this.records[it.id] = { status: 'pending', attempts: 0, inputDigest };
            else if (r.status === 'set_aside')
                r.status = 'pending';
        }
        const endRetry = this.o.retrySetAsideAtEnd === true;
        await this.drain(items.filter((it) => this.records[it.id].status === 'pending'), this.maxAttempts, endRetry ? 'set_aside' : 'flagged');
        if (endRetry)
            await this.drain(items.filter((it) => this.records[it.id].status === 'set_aside'), 1, 'flagged');
        const by = (s) => items.filter((it) => this.records[it.id].status === s).map((it) => it.id);
        return { done: by('done'), flagged: by('flagged'), records: this.records, peakLive: this.peakLive };
    }
    async drain(items, attemptsAllowed, onExhausted) {
        const queue = [...items];
        const running = new Set();
        while (queue.length || running.size) {
            // each running worker holds one slot for its whole life (including backoff)
            while (queue.length && running.size < this.maxConcurrent) {
                const item = queue.shift();
                const p = this.work(item, attemptsAllowed, onExhausted).finally(() => running.delete(p));
                running.add(p);
            }
            if (running.size)
                await Promise.race(running);
        }
    }
    async work(item, attemptsAllowed, onExhausted) {
        const rec = this.records[item.id];
        let used = 0;
        let last;
        while (used < attemptsAllowed) {
            used++;
            // The host names the provider; the pool only waits for room on it.
            let provider;
            try {
                provider = this.chooseProvider(item, rec.attempts + 1, last);
            }
            catch (err) {
                rec.lastError = err instanceof Error ? err.message : String(err);
                continue;
            }
            last = provider;
            if (!(await this.waitForRoom(provider))) {
                rec.lastError = `Provider ${provider} is not signed in`;
                continue;
            }
            rec.attempts++;
            this.acquire(provider);
            this.o.onEvent?.({ type: 'start', id: item.id, provider, attempt: rec.attempts, live: this.live });
            let res;
            try {
                res = await this.o.executor(item, provider, rec.attempts);
            }
            catch (err) {
                res = { ok: false, error: err instanceof Error ? err.message : String(err) };
            }
            finally {
                this.release(provider);
            }
            if (res.ok) {
                this.consecutiveFails.set(provider, 0);
                Object.assign(rec, { status: 'done', text: res.text, provider, lastError: undefined });
                this.save();
                this.o.onEvent?.({ type: 'done', id: item.id, provider });
                return;
            }
            rec.lastError = res.error ?? 'unknown error';
            this.noteFailure(provider, res.needsAuth === true);
            this.o.onEvent?.({ type: 'retry', id: item.id, provider, attempt: rec.attempts, error: rec.lastError });
            if (used < attemptsAllowed)
                await sleep(this.backoffMs(rec.attempts));
        }
        rec.status = onExhausted;
        this.save();
        if (onExhausted === 'flagged')
            this.o.onEvent?.({ type: 'flagged', id: item.id, error: rec.lastError ?? '' });
        else
            this.o.onEvent?.({ type: 'set_aside', id: item.id });
    }
    available(p) {
        if ((this.pausedUntil.get(p) ?? 0) > Date.now())
            return false;
        const cap = this.o.perProviderMax?.[p];
        return cap === undefined || (this.liveByProvider.get(p) ?? 0) < cap;
    }
    /** The provider the host named for this call. Throws when there is none or it is not one of `providers`. */
    chooseProvider(item, attempt, last) {
        const ps = this.o.providers;
        const provider = this.o.pickProvider
            ? this.o.pickProvider(item, attempt, last)
            : item.provider ?? (ps.length === 1 ? ps[0] : undefined);
        if (!provider)
            throw new Error(`No provider given for item ${item.id}`);
        if (!ps.includes(provider))
            throw new Error(`Provider ${provider} is not one of this pool's providers`);
        return provider;
    }
    /** Waits for a free slot on this provider. False when the provider is paused for the whole run. */
    async waitForRoom(p) {
        for (;;) {
            if (this.pausedUntil.get(p) === FOREVER)
                return false;
            if (this.available(p))
                return true;
            await sleep(25);
        }
    }
    acquire(p) {
        this.live++;
        this.peakLive = Math.max(this.peakLive, this.live);
        this.liveByProvider.set(p, (this.liveByProvider.get(p) ?? 0) + 1);
    }
    release(p) {
        this.live--;
        this.liveByProvider.set(p, (this.liveByProvider.get(p) ?? 1) - 1);
    }
    noteFailure(p, needsAuth) {
        const n = (this.consecutiveFails.get(p) ?? 0) + 1;
        this.consecutiveFails.set(p, n);
        if (needsAuth || n >= this.pauseAfter) {
            const until = needsAuth ? FOREVER : Date.now() + this.pauseMs;
            this.pausedUntil.set(p, until);
            this.consecutiveFails.set(p, 0);
            this.o.onEvent?.({ type: 'provider_paused', provider: p, untilMs: until });
        }
    }
    load() {
        const f = this.o.progressFile;
        if (!f || !node_fs_1.default.existsSync(f))
            return;
        try {
            this.records = JSON.parse(node_fs_1.default.readFileSync(f, 'utf8')).records ?? {};
        }
        catch {
            this.records = {};
        }
    }
    save() {
        const f = this.o.progressFile;
        if (!f)
            return;
        node_fs_1.default.mkdirSync(node_path_1.default.dirname(f), { recursive: true });
        const tmp = `${f}.tmp`;
        node_fs_1.default.writeFileSync(tmp, JSON.stringify({ records: this.records }, null, 2));
        node_fs_1.default.renameSync(tmp, f);
    }
}
exports.WorkerPool = WorkerPool;
function digestInput(input) {
    return node_crypto_1.default.createHash('sha256').update(String(input), 'utf8').digest('hex');
}
function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
}
//# sourceMappingURL=worker-pool.js.map