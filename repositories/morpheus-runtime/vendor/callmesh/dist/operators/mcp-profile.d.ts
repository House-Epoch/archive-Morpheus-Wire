export declare const SUPPORTED_PROTOCOL_VERSIONS: string[];
/**
 * The instructions the initialize answer carries: what the engine is, where the full operating guide is, and the three rules a
 * client must not guess. Short on purpose (a test holds it under 1 KB); the guide itself is served by the tool callmesh_guide.
 */
export declare const MCP_INSTRUCTIONS: string;
/** The definitions of the core tools. `providers` fills the provider choices (the live engine passes the ids its router knows). */
export declare function coreToolDefinitions(providers: string[]): ({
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
})[];
//# sourceMappingURL=mcp-profile.d.ts.map