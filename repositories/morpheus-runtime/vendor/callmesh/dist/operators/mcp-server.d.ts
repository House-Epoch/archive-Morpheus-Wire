import { CallmeshRouter } from '../router';
import { ExternalCliOperator } from './cli-operator';
import { PersistentSessionStore } from './session-store';
import { FeatureSurface } from '../surface';
/** The input schema of a tool, as the tool list states it. */
interface InputSchema {
    type?: string;
    required?: string[];
    anyOf?: unknown[];
    properties: Record<string, unknown>;
}
export interface JsonRpcRequest {
    jsonrpc: '2.0';
    id?: string | number | null;
    method: string;
    params?: Record<string, unknown>;
}
export interface JsonRpcResponse {
    jsonrpc: '2.0';
    id: string | number | null;
    result?: unknown;
    error?: {
        code: number;
        message: string;
        data?: unknown;
    };
}
/**
 * MCP (Model Context Protocol) Operator Server over stdio.
 * Allows any MCP-compatible agent (Claude Code, Claude Desktop, Cursor, Antigravity, Codex, Grok, Kimi)
 * to operate `callmesh` as an MCP tool provider.
 *
 * Supports both NDJSON (newline-delimited JSON-RPC, MCP 2024-11-05+) and Content-Length framed stdio.
 */
export declare class CallmeshMcpServer {
    readonly operator: ExternalCliOperator;
    /** Feature surfaces (jobs, rooms, extensions, ...) whose tools are served next to the core tools. */
    readonly surfaces: FeatureSurface[];
    constructor(router?: CallmeshRouter, sessionStore?: PersistentSessionStore, surfaces?: FeatureSurface[]);
    /** Provider ids for tool schemas: read from the router so extensions appear without a code change. */
    private providerEnum;
    /**
     * Returns the MCP tool definitions exposed to external agents.
     */
    getToolsList(): (import("../surface").McpToolDefinition | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            properties: {
                provider: {
                    type: string;
                    enum: string[];
                    description: string;
                };
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
            required?: undefined;
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            properties: {
                provider: {
                    type: string;
                    enum: string[];
                    description: string;
                };
                autoInstall: {
                    type: string;
                    default: boolean;
                };
                autoUpdate: {
                    type: string;
                    default: boolean;
                };
                autoLogin: {
                    type: string;
                    default: boolean;
                };
                conversationId?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
            required?: undefined;
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                idempotencyKey: {
                    type: string;
                    description: string;
                };
                cd: {
                    type: string;
                    description: string;
                };
                cwd: {
                    type: string;
                    description: string;
                };
                env: {
                    type: string;
                    additionalProperties: {
                        type: string;
                    };
                    description: string;
                };
                provider: {
                    type: string;
                    enum: string[];
                    description: string;
                };
                userInput: {
                    type: string;
                    description: string;
                };
                systemInstruction: {
                    type: string;
                    description: string;
                };
                operationType: {
                    type: string;
                    description: string;
                };
                operationInstructions: {
                    type: string;
                    description: string;
                };
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description: string;
                };
                operationId: {
                    type: string;
                    description: string;
                };
                operationKey: {
                    type: string;
                    description: string;
                };
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                cwd: {
                    type: string;
                    description?: undefined;
                };
                env: {
                    type: string;
                    additionalProperties: {
                        type: string;
                    };
                    description: string;
                };
                cd: {
                    type: string;
                    description: string;
                };
                provider: {
                    type: string;
                    enum: string[];
                    description?: undefined;
                };
                systemInstruction: {
                    type: string;
                    description: string;
                };
                operationType: {
                    type: string;
                    description: string;
                };
                operationInstructions: {
                    type: string;
                    description: string;
                };
                initialPrompt: {
                    type: string;
                    description: string;
                };
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description: string;
                };
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                userInput?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                conversationId: {
                    type: string;
                    description: string;
                };
                userInput: {
                    type: string;
                    description: string;
                };
                cd: {
                    type: string;
                    description: string;
                };
                cwd: {
                    type: string;
                    description: string;
                };
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description: string;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            properties: {
                includeClosed: {
                    type: string;
                    default: boolean;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
            required?: undefined;
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                conversationId: {
                    type: string;
                    description: string;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                conversationId: {
                    type: string;
                    description?: undefined;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                channel: {
                    type: string;
                    default: string;
                };
                sender: {
                    type: string;
                };
                recipient: {
                    type: string;
                };
                text: {
                    type: string;
                };
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description?: undefined;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                includeClosed?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            properties: {
                channel: {
                    type: string;
                    default?: undefined;
                };
                recipient: {
                    type: string;
                };
                sender: {
                    type: string;
                };
                limit: {
                    type: string;
                    default: number;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                userInput?: undefined;
                cd?: undefined;
                cwd?: undefined;
                media?: undefined;
                includeClosed?: undefined;
                text?: undefined;
            };
            required?: undefined;
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                contextPayload: {
                    type: string;
                };
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description?: undefined;
                };
                from: {
                    type: string;
                };
                toProvider: {
                    type: string;
                    enum: string[];
                };
                mode: {
                    type: string;
                    enum: string[];
                    default: string;
                };
                targetConversationId: {
                    type: string;
                };
                cd: {
                    type: string;
                    description?: undefined;
                };
                systemInstruction: {
                    type: string;
                    description?: undefined;
                };
                operationType: {
                    type: string;
                    description?: undefined;
                };
                userInput: {
                    type: string;
                    description?: undefined;
                };
                provider?: undefined;
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                conversationId?: undefined;
                cwd?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: {
            type: string;
            required: string[];
            properties: {
                media: {
                    type: string;
                    items: {
                        type: string;
                    };
                    description?: undefined;
                };
                action: {
                    type: string;
                };
                userInput: {
                    type: string;
                    description?: undefined;
                };
                provider: {
                    type: string;
                    enum: string[];
                    description?: undefined;
                };
                conversationId: {
                    type: string;
                    description?: undefined;
                };
                cd: {
                    type: string;
                    description?: undefined;
                };
                systemInstruction: {
                    type: string;
                    description?: undefined;
                };
                operationType: {
                    type: string;
                    description?: undefined;
                };
                autoInstall?: undefined;
                autoUpdate?: undefined;
                autoLogin?: undefined;
                cwd?: undefined;
                includeClosed?: undefined;
                channel?: undefined;
                sender?: undefined;
                recipient?: undefined;
                text?: undefined;
                limit?: undefined;
            };
        };
    } | {
        name: string;
        description: string;
        inputSchema: InputSchema;
    })[];
    /** The old tool names (callmesh_session_*): still served, listed as one line each, and answered through the same code. */
    private aliasTools;
    private coreTools;
    /**
     * Handles a single JSON-RPC 2.0 request and returns a JSON-RPC 2.0 response (or undefined for notifications).
     */
    handleRequest(req: JsonRpcRequest): Promise<JsonRpcResponse | undefined>;
    executeToolCall(name: string, args: Record<string, unknown>): Promise<unknown>;
    private runTool;
    /**
     * Serves JSON-RPC 2.0 requests from `input` onto `output` strictly in arrival order (FIFO),
     * slicing complete NDJSON or Content-Length frames synchronously across arbitrary chunk boundaries.
     */
    serve(input: NodeJS.ReadableStream, output: NodeJS.WritableStream): void;
    /**
     * Starts listening on process.stdin and writing responses on process.stdout.
     */
    startStdio(): void;
}
export {};
//# sourceMappingURL=mcp-server.d.ts.map