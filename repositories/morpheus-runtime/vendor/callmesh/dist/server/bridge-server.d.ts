import * as http from 'http';
import { CallmeshRouter } from '../router';
import { CallmeshMcpServer } from '../operators/mcp-server';
import { CallReceiptStore } from '../operators/call-receipts';
import type { FeatureSurface } from '../surface';
import { DEFAULT_MAX_BODY_BYTES } from './limits';
export { DEFAULT_MAX_BODY_BYTES };
/** The byte limit for request bodies: the option wins, then CALLMESH_MAX_BODY_BYTES, then the default. Only positive integers count. */
export declare function resolveMaxBodyBytes(option?: number, env?: NodeJS.ProcessEnv): number;
/**
 * Reads a request body as UTF-8 text, counting bytes as the chunks arrive. Once the total passes `limit` it stops reading,
 * drops what it has and fails with payload_too_large, so an endless body never fills memory.
 */
export declare function readBodyLimited(req: http.IncomingMessage, limit: number): Promise<string>;
export interface BridgeServerOptions {
    port?: number;
    host?: string;
    router?: CallmeshRouter;
    /** Largest request body in bytes (default 1 MiB, or the CALLMESH_MAX_BODY_BYTES variable). Larger bodies get 413. */
    maxBodyBytes?: number;
    /** Optional Bearer API key for Cloud MCP / remote HTTP deployments */
    apiKey?: string;
    /**
     * Browser origins allowed to call this server besides pages served from this machine (e.g. 'https://app.example.com').
     * Defaults to the comma-separated CALLMESH_ALLOWED_ORIGINS; '*' allows every origin and should be paired with an API key.
     */
    allowedOrigins?: string[];
    /** Feature surfaces to serve; defaults to the standard set for this router. */
    surfaces?: FeatureSurface[];
    /** Where receipts of calls made with an idempotency key are kept (default: <state dir>/calls) */
    callReceipts?: CallReceiptStore;
}
export declare class CallmeshBridgeServer {
    readonly router: CallmeshRouter;
    readonly mcpServer: CallmeshMcpServer;
    private server?;
    private boundPort?;
    private readonly host;
    private readonly requestedPort;
    private readonly apiKey?;
    private readonly allowedOrigins;
    private readonly callReceipts;
    private readonly maxBodyBytes;
    constructor(options?: BridgeServerOptions);
    getPort(): number | undefined;
    start(): Promise<{
        host: string;
        port: number;
        url: string;
    }>;
    stop(): Promise<void>;
    private handleRequest;
    /**
     * A build given inline asks for its model and effort in the owner's words: `selection`, or the same words (`model`,
     * `family`, `weight`, `effort`, `nativeEffort`) directly on the build. Every word is checked here, so a wrong one is a 400,
     * and the router resolves them once. A build named by id is a registered build and is used as registered.
     */
    private withSelection;
    private static isLoopbackName;
    private isAllowedOrigin;
    private sendJson;
    /** Answers 413 with a structured body and closes the connection, so the rest of an oversized body is not read. */
    private sendPayloadTooLarge;
    private readJsonBody;
}
//# sourceMappingURL=bridge-server.d.ts.map