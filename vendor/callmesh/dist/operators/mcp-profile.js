"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.MCP_INSTRUCTIONS = exports.SUPPORTED_PROTOCOL_VERSIONS = void 0;
exports.coreToolDefinitions = coreToolDefinitions;
const inputs_1 = require("../surface/inputs");
const access_1 = require("../process/access");
// What an MCP client first meets: the protocol versions this server answers, the short instructions it returns from
// initialize, and the definitions of the core tools. Kept apart from the server so the operating guide (src/guide) can read
// them without starting one.
// oldest first; the server offers tools only, whose list and call shapes are the same in these revisions
exports.SUPPORTED_PROTOCOL_VERSIONS = ['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'];
/**
 * The instructions the initialize answer carries: what the engine is, where the full operating guide is, and the three rules a
 * client must not guess. Short on purpose (a test holds it under 1 KB); the guide itself is served by the tool callmesh_guide.
 */
exports.MCP_INSTRUCTIONS = 'Callmesh runs agent command-line tools (claude, codex, agy, grok, kimi, muse) for you: single calls, retained conversations and shared rooms of agents. ' +
    'Its full operating guide (vocabulary, every operation with its inputs and errors, states, limits, recovery) is the tool callmesh_guide; call it with no input for the index, with section for one part, or with term for one word. ' +
    'Three rules never to guess: (1) for anything that changes state send a retry key, and look the key up with callmesh_room_operation before you repeat a call whose answer you did not see; ' +
    '(2) address members by their exact name; (3) read state from the engine, never infer it.';
/** The definitions of the core tools. `providers` fills the provider choices (the live engine passes the ids its router knows). */
function coreToolDefinitions(providers) {
    return [
        {
            name: 'callmesh_discover',
            description: 'Auto-detect installed CLI providers (claude, codex, agy, grok, kimi) across Windows, macOS, and Linux installation paths and inspect their versions.',
            inputSchema: {
                type: 'object',
                properties: {
                    provider: {
                        type: 'string',
                        enum: providers,
                        description: 'Optional single provider to discover. Omit to discover all 6 providers.',
                    },
                },
            },
        },
        {
            name: 'callmesh_maintain',
            description: 'Run automatic maintenance on a CLI provider: locate installation, install if missing, run update check (continuing if already up to date), and optionally launch browser login confirmation.',
            inputSchema: {
                type: 'object',
                properties: {
                    provider: {
                        type: 'string',
                        enum: providers,
                        description: 'Provider to maintain. Omit to maintain all 6 providers.',
                    },
                    autoInstall: { type: 'boolean', default: true },
                    autoUpdate: { type: 'boolean', default: true },
                    autoLogin: { type: 'boolean', default: false },
                },
            },
        },
        {
            name: 'callmesh_single_call',
            description: 'Takes the access controls (sandboxPolicy, confinement, autoGrantPermissions, mcpServers, toolless, isolated); a level the provider cannot hold is refused (unsupported_confinement) and the result carries an access receipt. Execute a Single-Off (single-call) operation on a target CLI provider (claude, codex, agy, grok, kimi). Sends System Instruction + Operation Framing + User Input + Media File Paths, automatically grants directory permissions for attached media paths, and kills the terminal process tree immediately after completion.',
            inputSchema: {
                type: 'object',
                required: ['provider', 'userInput'],
                properties: {
                    provider: {
                        type: 'string',
                        enum: providers,
                        description: 'Target CLI provider to execute the single call.',
                    },
                    userInput: {
                        type: 'string',
                        description: 'The prompt / user input for this single operation.',
                    },
                    systemInstruction: {
                        type: 'string',
                        description: 'System instruction defining the agent role/behavior.',
                    },
                    operationType: {
                        type: 'string',
                        description: 'Type of operation (e.g., code-review, visual-audit, bug-fix).',
                    },
                    operationInstructions: {
                        type: 'string',
                        description: 'Specific operational rules or output formatting instructions.',
                    },
                    media: {
                        type: 'array',
                        items: { type: 'string' },
                        description: 'Local file paths to images or media files. callmesh automatically unlocks directory permissions so the CLI agent can read them directly.',
                    },
                    operationId: { type: 'string', description: 'Another name for idempotencyKey.' },
                    operationKey: { type: 'string', description: 'Another name for idempotencyKey.' },
                    ...(0, inputs_1.selectionProperties)(),
                    cd: {
                        type: 'string',
                        description: 'Target directory (cd / cwd) to open the terminal in, with automatic workspace trust bypass.',
                    },
                    cwd: {
                        type: 'string',
                        description: 'Alias for cd (working directory for the terminal operation).',
                    },
                    env: {
                        type: 'object',
                        additionalProperties: { type: 'string' },
                        description: 'Additional environment variables passed only to the child process.',
                    },
                    ...(0, access_1.accessProperties)(),
                    idempotencyKey: {
                        type: 'string',
                        description: 'Your key for this call: a repeat with the same key returns the first call\'s stored result (deduplicated: true) instead of running the tool again; the same key with a different request is refused (idempotency_conflict). operationId is accepted as another name for it.',
                    },
                },
            },
        },
        {
            name: 'callmesh_conversation_open',
            description: 'Takes the access controls (sandboxPolicy, confinement, autoGrantPermissions, mcpServers, toolless, isolated); a level the provider cannot hold is refused (unsupported_confinement) and the result carries an access receipt. Open a retained conversation with a CLI provider (claude, codex, agy, grok, kimi) in a target directory (cd / cwd) with automatic workspace trust bypass. The System Instruction and Operation Framing are configured once when the conversation is opened (and sent only on Turn 1), while subsequent turns via callmesh_conversation_send only append new user inputs and media file paths. The answer carries conversationId; the provider\'s session id is returned as providerSessionId.',
            inputSchema: {
                type: 'object',
                required: ['provider'],
                properties: {
                    provider: {
                        type: 'string',
                        enum: providers,
                    },
                    systemInstruction: {
                        type: 'string',
                        description: 'System instruction sent once at the start of the conversation.',
                    },
                    operationType: {
                        type: 'string',
                        description: 'Operation framing type for the conversation.',
                    },
                    operationInstructions: {
                        type: 'string',
                        description: 'Operational rules for the conversation.',
                    },
                    initialPrompt: {
                        type: 'string',
                        description: 'Optional Turn 1 user input to send immediately upon opening the conversation.',
                    },
                    media: {
                        type: 'array',
                        items: { type: 'string' },
                        description: 'Optional media file paths for Turn 1.',
                    },
                    ...(0, inputs_1.selectionProperties)(),
                    cd: {
                        type: 'string',
                        description: 'Target working directory (cd) to open the conversation terminal in, with automatic workspace trust bypass.',
                    },
                    ...(0, access_1.accessProperties)(),
                    cwd: { type: 'string' },
                    env: {
                        type: 'object',
                        additionalProperties: { type: 'string' },
                        description: 'Additional environment variables passed only to the child process.',
                    },
                },
            },
        },
        {
            name: 'callmesh_conversation_send',
            description: 'Send the next turn into an open conversation. Turn 1 includes the System Instruction + Operation Framing once; Turn 2+ sends only the new userInput and media file paths.',
            inputSchema: {
                type: 'object',
                required: ['conversationId', 'userInput'],
                properties: {
                    conversationId: {
                        type: 'string',
                        description: 'The conversationId returned by callmesh_conversation_open.',
                    },
                    userInput: {
                        type: 'string',
                        description: 'The user message for this conversational turn.',
                    },
                    cd: {
                        type: 'string',
                        description: 'Optional new working directory (cd) to switch the conversation to.',
                    },
                    cwd: { type: 'string', description: 'Alias for cd.' },
                    media: {
                        type: 'array',
                        items: { type: 'string' },
                        description: 'Optional local file paths to images/media for this turn (permissions granted automatically).',
                    },
                },
            },
        },
        {
            name: 'callmesh_conversation_list',
            description: 'List active conversations and their turn counts.',
            inputSchema: {
                type: 'object',
                properties: {
                    includeClosed: { type: 'boolean', default: false },
                },
            },
        },
        {
            name: 'callmesh_conversation_history',
            description: 'Read a saved conversation and its ordered turn history without starting a process.',
            inputSchema: {
                type: 'object',
                required: ['conversationId'],
                properties: {
                    conversationId: { type: 'string', description: 'The conversationId to read.' },
                },
            },
        },
        {
            name: 'callmesh_conversation_close',
            description: 'Close an open conversation, kill any underlying persistent terminal process, and clean up staged media files.',
            inputSchema: {
                type: 'object',
                required: ['conversationId'],
                properties: {
                    conversationId: { type: 'string' },
                },
            },
        },
        {
            name: 'callmesh_hub_publish',
            description: 'Publish a message or event onto the shared callmesh Communication Hub for other agents, conversations, or host applications to consume.',
            inputSchema: {
                type: 'object',
                required: ['sender', 'text'],
                properties: {
                    channel: { type: 'string', default: 'general' },
                    sender: { type: 'string' },
                    recipient: { type: 'string' },
                    text: { type: 'string' },
                    media: { type: 'array', items: { type: 'string' } },
                },
            },
        },
        {
            name: 'callmesh_hub_read',
            description: 'Read messages or handoffs from the shared callmesh Communication Hub.',
            inputSchema: {
                type: 'object',
                properties: {
                    channel: { type: 'string' },
                    recipient: { type: 'string' },
                    sender: { type: 'string' },
                    limit: { type: 'number', default: 25 },
                },
            },
        },
        {
            name: 'callmesh_hub_handoff',
            description: 'Route a direct agent-to-agent or app-to-agent handoff through the Communication Hub into a target CLI provider (claude, codex, agy, grok, kimi) with automatic cd workspace trust bypass and media path unlocking.',
            inputSchema: {
                type: 'object',
                required: ['from', 'toProvider', 'userInput'],
                properties: {
                    from: { type: 'string' },
                    toProvider: {
                        type: 'string',
                        enum: providers,
                    },
                    mode: {
                        type: 'string',
                        enum: ['single-call', 'conversational'],
                        default: 'single-call',
                    },
                    targetConversationId: { type: 'string' },
                    cd: { type: 'string' },
                    systemInstruction: { type: 'string' },
                    operationType: { type: 'string' },
                    userInput: { type: 'string' },
                    ...(0, inputs_1.selectionProperties)(),
                    ...(0, access_1.accessProperties)(),
                    contextPayload: { type: 'string' },
                    media: { type: 'array', items: { type: 'string' } },
                },
            },
        },
        {
            name: 'callmesh_dispatch',
            description: 'Invoke a programmable action registered on the ProgrammableHandler (or a registered CallingBuild ID) with middleware & Hub telemetry.',
            inputSchema: {
                type: 'object',
                required: ['action', 'userInput'],
                properties: {
                    action: { type: 'string' },
                    userInput: { type: 'string' },
                    provider: {
                        type: 'string',
                        enum: providers,
                    },
                    conversationId: { type: 'string' },
                    cd: { type: 'string' },
                    systemInstruction: { type: 'string' },
                    operationType: { type: 'string' },
                    ...(0, inputs_1.selectionProperties)(),
                    ...(0, access_1.accessProperties)(),
                    media: { type: 'array', items: { type: 'string' } },
                },
            },
        },
    ];
}
//# sourceMappingURL=mcp-profile.js.map