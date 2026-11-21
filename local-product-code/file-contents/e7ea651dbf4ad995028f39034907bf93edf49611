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
exports.ENFORCE_FILE = exports.AuthError = exports.AUTH_ERROR_CODES = exports.SANDBOX_LEVELS = exports.WEBHOOK_WINDOW_MS = exports.KEY_FILE = void 0;
exports.keysDir = keysDir;
exports.readKey = readKey;
exports.authEnabled = authEnabled;
exports.ensureKey = ensureKey;
exports.mintToken = mintToken;
exports.mintTurnToken = mintTurnToken;
exports.verifyToken = verifyToken;
exports.webhookSigningText = webhookSigningText;
exports.verifyWebhook = verifyWebhook;
exports.sandboxWithin = sandboxWithin;
exports.actionFor = actionFor;
exports.allows = allows;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
/**
 * Principal tokens (R4). A token names who is calling (principal), which rooms it reaches, what it may do there, the
 * widest sandbox it may ask for, and when it stops being valid. It is signed with the engine's key, which lives in
 * <stateDir>/keys/ (owner-only where the platform allows) and never in any room file. Every door (CLI --token,
 * HTTP Authorization: Bearer, MCP args._token) checks the token, and the room's ledger head on every call: a revoke
 * on the ledger refuses the very next call, with nothing cached.
 *
 * The webhook door is signed instead: x-callmesh-timestamp (ms) and x-callmesh-signature = hex HMAC-SHA256 of
 * `${timestamp}.${METHOD}.${path}.${body}` with the same key, inside a five-minute window. Binding the method and path
 * means a body signed for one room or route cannot be replayed against another; a signature is accepted once.
 */
exports.KEY_FILE = 'signing.key';
exports.WEBHOOK_WINDOW_MS = 5 * 60_000;
/** Sandbox levels a token may allow, narrowest first */
exports.SANDBOX_LEVELS = ['read-only', 'workspace-write', 'full-host'];
/** The two codes an AuthError carries. */
exports.AUTH_ERROR_CODES = ['forbidden', 'unauthorized'];
class AuthError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
    }
}
exports.AuthError = AuthError;
const b64 = (buf) => Buffer.from(buf).toString('base64url');
function keysDir(stateDir) {
    return path.join(stateDir, 'keys');
}
/** The signing key, or undefined when none was ever made for this state folder. */
function readKey(stateDir) {
    try {
        const k = fs.readFileSync(path.join(keysDir(stateDir), exports.KEY_FILE), 'utf8').trim();
        return k || undefined;
    }
    catch {
        return undefined;
    }
}
/** Written when the operator mints a token: from then on every door must prove its caller. */
exports.ENFORCE_FILE = 'tokens-required';
/**
 * True once the operator has minted a token for this state folder: from then on every call must carry one. Tokens the
 * engine mints for agent turns make the key but never switch this on, so an engine nobody opted in stays open; a
 * token that is presented is always checked.
 */
function authEnabled(stateDir) {
    return readKey(stateDir) !== undefined && fs.existsSync(path.join(stateDir, exports.ENFORCE_FILE));
}
/** The signing key, made on first use (32 random bytes, hex, owner-only). */
function ensureKey(stateDir) {
    const existing = readKey(stateDir);
    if (existing)
        return existing;
    const dir = keysDir(stateDir);
    fs.mkdirSync(dir, { recursive: true });
    try {
        fs.chmodSync(dir, 0o700);
    }
    catch { /* not supported here */ }
    const key = crypto.randomBytes(32).toString('hex');
    try {
        fs.writeFileSync(path.join(dir, exports.KEY_FILE), key, { mode: 0o600, flag: 'wx' });
    }
    catch (err) {
        if (err.code !== 'EEXIST')
            throw err;
    }
    try {
        fs.chmodSync(path.join(dir, exports.KEY_FILE), 0o600);
    }
    catch { /* not supported here */ }
    return readKey(stateDir);
}
/** Mints a token for a caller (an operator act). `expMs` is an absolute expiry in epoch ms. Makes the key on first
 *  use, and from then on every door asks for a token. */
function mintToken(stateDir, claims) {
    const token = mintTurnToken(stateDir, claims);
    try {
        fs.writeFileSync(path.join(stateDir, exports.ENFORCE_FILE), `${new Date().toISOString()}\n`, { flag: 'a' });
    }
    catch { /* the token is still valid */ }
    return token;
}
/** Mints a token the engine hands an agent for one turn. Makes the key if needed; does not switch enforcement on. */
function mintTurnToken(stateDir, claims) {
    const key = ensureKey(stateDir);
    const body = {
        principal: String(claims.principal || '').trim().toLowerCase(),
        rooms: claims.rooms === '*' ? '*' : [...(claims.rooms || [])].map(String),
        actions: [...(claims.actions || [])].map(String),
        maxSandbox: claims.maxSandbox,
        expMs: Number(claims.expMs),
        parentRoom: claims.parentRoom,
        controlGeneration: claims.controlGeneration,
        applicationGenerations: claims.applicationGenerations,
        workFence: claims.workFence,
        iat: Date.now(),
        jti: crypto.randomBytes(8).toString('hex'),
    };
    if (!body.principal)
        throw new Error('A token needs a principal');
    if (!Number.isFinite(body.expMs))
        throw new Error('A token needs an absolute expiry (expMs)');
    const payload = b64(JSON.stringify(body));
    const sig = crypto.createHmac('sha256', key).update(payload).digest('base64url');
    return `crt1.${payload}.${sig}`;
}
/** Checks a token's signature and expiry. Throws AuthError('unauthorized') when it is not valid. */
function verifyToken(stateDir, token, now = Date.now()) {
    const key = readKey(stateDir);
    if (!key)
        throw new AuthError('unauthorized', 'No signing key: tokens cannot be checked here');
    const parts = String(token || '').split('.');
    if (parts.length !== 3 || parts[0] !== 'crt1')
        throw new AuthError('unauthorized', 'Not a callmesh token');
    const want = crypto.createHmac('sha256', key).update(parts[1]).digest();
    let got;
    try {
        got = Buffer.from(parts[2], 'base64url');
    }
    catch {
        throw new AuthError('unauthorized', 'Bad token signature');
    }
    if (got.length !== want.length || !crypto.timingSafeEqual(got, want))
        throw new AuthError('unauthorized', 'Bad token signature');
    let claims;
    try {
        claims = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
    }
    catch {
        throw new AuthError('unauthorized', 'Unreadable token');
    }
    if (!(claims.expMs > now))
        throw new AuthError('unauthorized', 'The token has expired');
    return claims;
}
/** The text a webhook signs: timestamp, method, path and body. */
function webhookSigningText(timestamp, method, pathname, body) {
    return `${timestamp}.${String(method).toUpperCase()}.${pathname}.${body}`;
}
/** Signatures already accepted, kept until their window has passed (a replay inside the window is refused). */
const seenSignatures = new Map();
/** Checks a webhook's timestamp, signature and freshness. Throws AuthError('unauthorized') when any fails. */
function verifyWebhook(stateDir, timestamp, signature, body, request, now = Date.now()) {
    const key = readKey(stateDir);
    if (!key)
        throw new AuthError('unauthorized', 'No signing key: webhooks cannot be checked here');
    const ts = Number(timestamp);
    if (!Number.isFinite(ts) || Math.abs(now - ts) > exports.WEBHOOK_WINDOW_MS)
        throw new AuthError('unauthorized', 'The webhook timestamp is missing or outside the five-minute window');
    const want = crypto.createHmac('sha256', key).update(webhookSigningText(ts, request.method, request.pathname, body)).digest();
    const got = /^[0-9a-f]+$/i.test(String(signature || '')) ? Buffer.from(String(signature), 'hex') : Buffer.alloc(0);
    if (got.length !== want.length || !crypto.timingSafeEqual(got, want))
        throw new AuthError('unauthorized', 'Bad webhook signature');
    for (const [sig, until] of seenSignatures)
        if (until < now)
            seenSignatures.delete(sig);
    const id = `${stateDir}|${got.toString('hex')}`;
    if (seenSignatures.has(id))
        throw new AuthError('unauthorized', 'This signed webhook was already used');
    seenSignatures.set(id, ts + exports.WEBHOOK_WINDOW_MS);
}
/** True when `asked` is no wider than `max` (an unknown level is treated as the widest). */
function sandboxWithin(asked, max) {
    if (!asked)
        return true;
    const rank = (s) => {
        const i = exports.SANDBOX_LEVELS.indexOf(String(s));
        return i < 0 ? exports.SANDBOX_LEVELS.length : i;
    };
    return rank(asked) <= rank(max ?? 'workspace-write');
}
/** The action an operation needs. Reads need only a valid token that reaches the room. */
function actionFor(op) {
    switch (op) {
        case 'room.direction':
        case 'room.conclude': return 'room:lead';
        case 'room.create': return 'room:create';
        case 'room.add': return 'invite';
        case 'room.remove': return 'remove';
        case 'room.post': return 'post';
        case 'room.send': return 'send';
        case 'room.withdraw': return 'send';
        case 'room.reconcile': return 'send';
        case 'room.steer': return 'steer';
        case 'room.close': return 'close';
        case 'room.grant': return 'grant';
        case 'room.revoke': return 'revoke';
        case 'room.claim': return 'post';
        case 'room.release': return 'post';
        case 'room.promote': return 'promote';
        default: return undefined;
    }
}
function allows(claims, action) {
    if (!action)
        return true;
    const a = claims.actions || [];
    return a.includes('*') || a.includes(action);
}
//# sourceMappingURL=tokens.js.map