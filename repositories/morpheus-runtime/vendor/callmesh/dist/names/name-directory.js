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
exports.NameDirectory = exports.NAME_PATTERN = void 0;
exports.selectionLayer = selectionLayer;
const state_root_1 = require("../process/state-root");
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const inputs_1 = require("../surface/inputs");
const resolve_1 = require("../selection/resolve");
const profiles_1 = require("../selection/profiles");
exports.NAME_PATTERN = /^[a-z][a-z0-9_-]{0,31}$/;
const RESERVED = new Set(['all', 'everyone', 'room']);
const LOCK_WAIT_MS = 3000;
const LOCK_STALE_MS = 5000;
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
function sleepSync(ms) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}
function clean(v) {
    if (typeof v !== 'string')
        return undefined;
    const t = v.trim();
    return t === '' ? undefined : t;
}
/**
 * A name as the rest of the engine reads it. A record written before the selection contract holds the program's own level
 * in `effort`; it is read as `nativeEffort` and its model as exact, and is never reinterpreted.
 */
function readEntry(e) {
    if (e.selectionContract === 1 || e.effort === undefined)
        return e;
    const { effort, ...rest } = e;
    return { ...rest, nativeEffort: effort };
}
/** The selection words a saved name holds, as the lowest layer of a resolution. */
function selectionLayer(e) {
    const read = readEntry(e);
    const layer = {};
    for (const key of resolve_1.SELECTION_FIELDS)
        if (read[key] !== undefined)
            layer[key] = read[key];
    return layer;
}
class NameDirectory {
    file;
    knownProviders;
    constructor(opts = {}) {
        const dir = opts.stateDir || (0, state_root_1.defaultStateRoot)();
        this.file = path.join(dir, 'names.json');
        this.knownProviders = opts.knownProviders;
    }
    /** Changes made by set/remove/setSelf that have not been written yet, keyed by the data they produced. */
    pending = new WeakMap();
    /** The names file text as it is on disk right now, or undefined when there is no file. */
    readRaw() {
        try {
            return fs.readFileSync(this.file, 'utf8');
        }
        catch {
            return undefined;
        }
    }
    parse(text) {
        if (text === undefined)
            return { entries: {} };
        try {
            const raw = JSON.parse(text);
            const entries = raw && typeof raw === 'object' && raw.entries && typeof raw.entries === 'object' && !Array.isArray(raw.entries)
                ? raw.entries
                : {};
            const self = raw && typeof raw.self === 'string' && exports.NAME_PATTERN.test(raw.self) ? raw.self : undefined;
            return { self, entries };
        }
        catch {
            return { entries: {} };
        }
    }
    load() {
        return this.parse(this.readRaw());
    }
    /**
     * Read, change, write. The change is remembered together with the file text it started from, so
     * save() can tell when another writer got in between and redo the change on top of their version.
     */
    mutate(apply) {
        const base = this.readRaw();
        const data = this.parse(base);
        apply(data);
        this.pending.set(data, { base, apply });
        this.save(data);
    }
    /**
     * Holds the names file for one writer at a time, across processes. Returns the release function.
     * A lock whose process is gone, or that is older than LOCK_STALE_MS, is taken over.
     */
    acquireLock() {
        const lock = `${this.file}.lock`;
        const deadline = Date.now() + LOCK_WAIT_MS;
        for (;;) {
            try {
                fs.writeFileSync(lock, String(process.pid), { flag: 'wx' });
                return () => {
                    try {
                        fs.rmSync(lock, { force: true });
                    }
                    catch {
                        /* ignore */
                    }
                };
            }
            catch (err) {
                const code = err.code;
                if (code !== 'EEXIST' && code !== 'EPERM' && code !== 'EBUSY' && code !== 'EACCES')
                    throw err;
            }
            let stale = false;
            try {
                const age = Date.now() - fs.statSync(lock).mtimeMs;
                const holder = Number(fs.readFileSync(lock, 'utf8').trim());
                stale = age > LOCK_STALE_MS || (age > 50 && !pidAlive(holder));
            }
            catch {
                // lock went away, or is not readable yet: just try again
            }
            if (stale) {
                try {
                    fs.rmSync(lock, { force: true });
                }
                catch {
                    /* ignore */
                }
                continue;
            }
            if (Date.now() >= deadline) {
                throw new Error(`The names file is busy (another writer holds ${lock}). Try again.`);
            }
            sleepSync(10);
        }
    }
    save(data) {
        const dir = path.dirname(this.file);
        fs.mkdirSync(dir, { recursive: true });
        const release = this.acquireLock();
        try {
            let current = data;
            const change = this.pending.get(data);
            if (change) {
                this.pending.delete(data);
                const onDisk = this.readRaw();
                if (onDisk !== change.base) {
                    // Someone else saved since this change was computed: redo it on their version, so
                    // neither writer's update is lost.
                    current = this.parse(onDisk);
                    change.apply(current);
                }
            }
            this.writeFile(current);
        }
        finally {
            release();
        }
    }
    writeFile(data) {
        const out = { entries: data.entries };
        if (data.self)
            out.self = data.self;
        const tmp = `${this.file}.${process.pid}.${Date.now()}.tmp`;
        fs.writeFileSync(tmp, JSON.stringify(out, null, 2) + '\n', 'utf8');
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
    set(input) {
        if (!input || typeof input !== 'object')
            throw new Error('A name needs an alias');
        const alias = typeof input.alias === 'string' ? input.alias.trim().toLowerCase() : '';
        if (!exports.NAME_PATTERN.test(alias)) {
            throw new Error(`Bad name "${input.alias}". Use a lower-case letter first, then letters, digits, _ or - (up to 32 characters).`);
        }
        if (RESERVED.has(alias))
            throw new Error(`Name "${alias}" is reserved`);
        const kind = input.kind === 'external' ? 'external' : 'agent';
        const provider = clean(input.provider);
        if (kind === 'agent') {
            if (!provider)
                throw new Error(`Name "${alias}" needs a provider (for example codex), or mark it external`);
            if (this.knownProviders) {
                const known = this.knownProviders();
                if (!known.includes(provider)) {
                    throw new Error(`Unknown provider "${provider}". Known providers: ${known.join(', ')}. To add a new one, run: callmesh extension playbook`);
                }
            }
        }
        else if (provider || clean(input.model)) {
            throw new Error(`External name "${alias}" cannot have a provider or model`);
        }
        // the five selection words, checked once by the one resolver's own reader (low|normal|high, light|medium|heavy, no conflicts)
        const selection = (0, resolve_1.selectionFrom)({
            model: clean(input.model),
            family: clean(input.family),
            weight: clean(input.weight),
            effort: clean(input.effort),
            nativeEffort: clean(input.nativeEffort),
        }, `name "${alias}"`);
        const env = (0, inputs_1.parseEnvObject)(input.env);
        if (kind === 'external' && (Object.keys(selection).length > 0 || env || input.isolated !== undefined)) {
            throw new Error(`External name "${alias}" cannot have a model, an effort level, an environment or an isolation setting`);
        }
        // a name that could never resolve (a model the connector does not offer, a family it lacks) is refused now, not at first use;
        // a level that only the live catalog can settle is left to the use
        if (kind === 'agent' && provider && Object.keys(selection).length > 0) {
            try {
                (0, resolve_1.resolveSelection)({ connector: provider, layers: { call: selection } });
            }
            catch (err) {
                const code = err.code;
                if (!(code === 'capability_unknown' && profiles_1.PROFILES[provider]))
                    throw err;
            }
        }
        const now = new Date().toISOString();
        const designation = clean(input.designation);
        const persona = clean(input.persona);
        let entry;
        this.mutate((data) => {
            const prev = data.entries[alias];
            const next = {
                alias,
                kind,
                createdAt: prev && prev.createdAt ? prev.createdAt : now,
                updatedAt: now,
            };
            if (provider)
                next.provider = provider;
            if (kind === 'agent') {
                next.selectionContract = 1;
                Object.assign(next, selection);
            }
            if (designation)
                next.designation = designation;
            if (persona)
                next.persona = persona;
            if (kind === 'agent' && input.tools === true)
                next.tools = true;
            if (input.isolated === false)
                next.isolated = false;
            if (env)
                next.env = env;
            data.entries[alias] = next;
            entry = next;
        });
        return entry;
    }
    get(alias) {
        if (typeof alias !== 'string')
            return undefined;
        const e = this.load().entries[alias.trim().toLowerCase()];
        return e && typeof e === 'object' ? readEntry(e) : undefined;
    }
    list() {
        return Object.values(this.load().entries)
            .filter((e) => e && typeof e === 'object' && typeof e.alias === 'string')
            .map(readEntry)
            .sort((a, b) => (a.alias < b.alias ? -1 : a.alias > b.alias ? 1 : 0));
    }
    remove(alias) {
        const key = typeof alias === 'string' ? alias.trim().toLowerCase() : '';
        if (!Object.prototype.hasOwnProperty.call(this.load().entries, key))
            return false;
        let existed = false;
        this.mutate((data) => {
            existed = Object.prototype.hasOwnProperty.call(data.entries, key);
            delete data.entries[key];
        });
        return existed;
    }
    getSelf() {
        return this.load().self;
    }
    setSelf(alias) {
        let next;
        if (alias !== undefined && alias !== null) {
            next = String(alias).trim().toLowerCase();
            if (!exports.NAME_PATTERN.test(next)) {
                throw new Error(`Bad name "${alias}". Use a lower-case letter first, then letters, digits, _ or - (up to 32 characters).`);
            }
        }
        this.mutate((data) => {
            if (next === undefined)
                delete data.self;
            else
                data.self = next;
        });
    }
    channelIdentity() {
        const v = (process.env.CALLMESH_IDENTITY || '').trim().toLowerCase();
        return exports.NAME_PATTERN.test(v) ? v : undefined;
    }
    resolveSender(explicit) {
        const channel = this.channelIdentity();
        if (channel)
            return { from: channel, source: 'channel' };
        const ex = typeof explicit === 'string' ? explicit.trim() : '';
        if (ex)
            return { from: ex, source: 'explicit' };
        const self = this.getSelf();
        if (self)
            return { from: self, source: 'self' };
        throw new Error('No sender name: pass one, or set it once with: callmesh name me <name>');
    }
    toRoomMember(alias) {
        const e = this.get(alias);
        if (!e)
            throw new Error(`Unknown name: ${alias}`);
        return {
            name: e.alias,
            kind: e.kind,
            provider: e.provider,
            designation: e.designation,
            systemInstruction: e.persona,
            toolless: e.tools === true ? false : undefined,
            // the name's own words are the lowest layer; the room resolves them with whatever is given when the member is added
            ...(Object.keys(selectionLayer(e)).length ? { savedSelection: selectionLayer(e) } : {}),
            ...(e.isolated === false ? { isolated: false } : {}),
            ...(e.env ? { env: { ...e.env } } : {}),
        };
    }
}
exports.NameDirectory = NameDirectory;
//# sourceMappingURL=name-directory.js.map