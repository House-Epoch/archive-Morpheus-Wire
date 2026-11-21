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
exports.CallReceiptStore = void 0;
exports.readIdempotencyKey = readIdempotencyKey;
const state_root_1 = require("../process/state-root");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const inputs_1 = require("../surface/inputs");
function stableJson(value) {
    if (value === null || typeof value !== 'object')
        return JSON.stringify(value ?? null);
    if (Array.isArray(value))
        return '[' + value.map(stableJson).join(',') + ']';
    const obj = value;
    return '{' + Object.keys(obj).filter((k) => obj[k] !== undefined).sort().map((k) => JSON.stringify(k) + ':' + stableJson(obj[k])).join(',') + '}';
}
function sha256(text) {
    return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}
/** Reads the key under either of its names. */
function readIdempotencyKey(...values) {
    for (const v of values) {
        if (typeof v === 'string' && v.trim())
            return v.trim();
    }
    return undefined;
}
class CallReceiptStore {
    dir;
    /** Calls running right now in this process, by key hash: a repeat waits for the first instead of running beside it */
    running = new Map();
    constructor(dir) {
        this.dir = dir || path.join((0, state_root_1.defaultStateRoot)(), 'calls');
    }
    file(keyHash) {
        return path.join(this.dir, `${keyHash}.json`);
    }
    read(key) {
        try {
            const receipt = JSON.parse(fs.readFileSync(this.file(sha256(key)), 'utf8'));
            return receipt && receipt.v === 1 && receipt.result ? receipt : undefined;
        }
        catch {
            return undefined;
        }
    }
    write(receipt) {
        fs.mkdirSync(this.dir, { recursive: true });
        const file = this.file(receipt.keyHash);
        const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
        fs.writeFileSync(tmp, JSON.stringify(receipt, null, 2), { encoding: 'utf8', mode: 0o600 });
        try {
            fs.renameSync(tmp, file);
        }
        catch (err) {
            try {
                fs.unlinkSync(tmp);
            }
            catch { /* ignore */ }
            throw err;
        }
    }
    fromReceipt(receipt, key) {
        const r = receipt.result;
        return {
            provider: r.provider, buildId: r.buildId, model: r.model, mode: r.mode, turnNumber: 1,
            text: r.text, status: r.status, error: r.error,
            rawStdout: '', rawStderr: '', events: [],
            exitCode: r.exitCode, durationMs: r.durationMs, processKilled: r.processKilled,
            mediaFiles: r.mediaFiles || [], grantedDirs: r.grantedDirs || [],
            commandSpec: {
                executable: r.commandSpec?.executable || '',
                args: [],
                cwd: r.commandSpec?.cwd || '',
                ...(r.commandSpec?.env !== undefined ? { env: (0, inputs_1.hideEnvValues)(r.commandSpec.env) } : {}),
            },
            deduplicated: true, idempotencyKey: key,
        };
    }
    /**
     * Runs `call` once per key. `request` is what identifies the call (provider, prompt, ...): a repeat must carry the
     * same request. A call that was never started (the tool is not signed in) and a call that threw leave no receipt,
     * so they can be tried again under the same key.
     */
    async run(key, request, call) {
        const keyHash = sha256(key);
        const digest = sha256(stableJson(request));
        const conflict = () => Object.assign(new Error(`Idempotency key ${key} was already used for a different call.`), { code: 'idempotency_conflict' });
        const stored = this.read(key);
        if (stored) {
            if (stored.digest !== digest)
                throw conflict();
            return this.fromReceipt(stored, key);
        }
        const inFlight = this.running.get(keyHash);
        if (inFlight) {
            if (inFlight.digest !== digest)
                throw conflict();
            const first = await inFlight.promise;
            return { ...first, deduplicated: true };
        }
        const promise = (async () => {
            const res = await call();
            if (res.status !== 'needs_auth') {
                this.write({
                    v: 1, keyHash, digest, at: new Date().toISOString(),
                    result: {
                        provider: res.provider, buildId: res.buildId, model: res.model, mode: res.mode, text: res.text,
                        status: res.status, error: res.error, exitCode: res.exitCode, durationMs: res.durationMs, processKilled: res.processKilled,
                        mediaFiles: res.mediaFiles, grantedDirs: res.grantedDirs,
                        commandSpec: res.commandSpec
                            ? {
                                executable: res.commandSpec.executable,
                                cwd: res.commandSpec.cwd,
                                ...(res.commandSpec.env !== undefined ? { env: (0, inputs_1.hideEnvValues)(res.commandSpec.env) } : {}),
                            }
                            : undefined,
                    },
                });
            }
            return { ...res, idempotencyKey: key };
        })();
        this.running.set(keyHash, { digest, promise });
        try {
            return await promise;
        }
        finally {
            this.running.delete(keyHash);
        }
    }
}
exports.CallReceiptStore = CallReceiptStore;
//# sourceMappingURL=call-receipts.js.map