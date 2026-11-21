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
export declare const KEY_FILE = "signing.key";
export declare const WEBHOOK_WINDOW_MS: number;
/** Sandbox levels a token may allow, narrowest first */
export declare const SANDBOX_LEVELS: readonly ["read-only", "workspace-write", "full-host"];
export type SandboxLevel = (typeof SANDBOX_LEVELS)[number];
export interface TokenClaims {
    principal: string;
    /** Room ids (or names) this token reaches, or '*' for every room */
    rooms: string[] | '*';
    /** Actions: post, send, steer, read, invite, remove, close, room:create, or '*' */
    actions: string[];
    maxSandbox?: SandboxLevel | string;
    /** Absolute expiry, epoch ms */
    expMs: number;
    /** Issued at, epoch ms */
    iat?: number;
    /** Unique id */
    jti?: string;
    /** A turn token: the room the turn runs in. A room this token creates becomes its child, and stays in reach. */
    parentRoom?: string;
    controlGeneration?: number;
    applicationGenerations?: Record<string, number>;
    workFence?: {
        workRef: string;
        generation: number;
    };
}
/** The two codes an AuthError carries. */
export declare const AUTH_ERROR_CODES: readonly ["forbidden", "unauthorized"];
export declare class AuthError extends Error {
    readonly code: (typeof AUTH_ERROR_CODES)[number];
    constructor(code: (typeof AUTH_ERROR_CODES)[number], message: string);
}
export declare function keysDir(stateDir: string): string;
/** The signing key, or undefined when none was ever made for this state folder. */
export declare function readKey(stateDir: string): string | undefined;
/** Written when the operator mints a token: from then on every door must prove its caller. */
export declare const ENFORCE_FILE = "tokens-required";
/**
 * True once the operator has minted a token for this state folder: from then on every call must carry one. Tokens the
 * engine mints for agent turns make the key but never switch this on, so an engine nobody opted in stays open; a
 * token that is presented is always checked.
 */
export declare function authEnabled(stateDir: string): boolean;
/** The signing key, made on first use (32 random bytes, hex, owner-only). */
export declare function ensureKey(stateDir: string): string;
/** Mints a token for a caller (an operator act). `expMs` is an absolute expiry in epoch ms. Makes the key on first
 *  use, and from then on every door asks for a token. */
export declare function mintToken(stateDir: string, claims: TokenClaims): string;
/** Mints a token the engine hands an agent for one turn. Makes the key if needed; does not switch enforcement on. */
export declare function mintTurnToken(stateDir: string, claims: TokenClaims): string;
/** Checks a token's signature and expiry. Throws AuthError('unauthorized') when it is not valid. */
export declare function verifyToken(stateDir: string, token: string, now?: number): TokenClaims;
/** The text a webhook signs: timestamp, method, path and body. */
export declare function webhookSigningText(timestamp: number | string, method: string, pathname: string, body: string): string;
/** Checks a webhook's timestamp, signature and freshness. Throws AuthError('unauthorized') when any fails. */
export declare function verifyWebhook(stateDir: string, timestamp: string | undefined, signature: string | undefined, body: string, request: {
    method: string;
    pathname: string;
}, now?: number): void;
/** True when `asked` is no wider than `max` (an unknown level is treated as the widest). */
export declare function sandboxWithin(asked: string | undefined, max: string | undefined): boolean;
/** The action an operation needs. Reads need only a valid token that reaches the room. */
export declare function actionFor(op: string): string | undefined;
export declare function allows(claims: TokenClaims, action: string | undefined): boolean;
//# sourceMappingURL=tokens.d.ts.map