import { CallmeshRouter } from '../router';
import { ExecutionResult, ProviderId } from '../types/interaction';
import { SelectionRequest } from '../selection/resolve';
import { AccessFields } from '../process/access';
export interface HubMessage {
    id: string;
    timestamp: string;
    channel: string;
    sender: string;
    recipient?: string;
    type: 'message' | 'handoff' | 'session_event' | 'app_command';
    text: string;
    media?: string[];
    metadata?: Record<string, unknown>;
}
export interface HubPublishInput {
    channel?: string;
    sender: string;
    recipient?: string;
    type?: 'message' | 'handoff' | 'session_event' | 'app_command';
    text: string;
    media?: string[];
    metadata?: Record<string, unknown>;
}
export interface HubReadFilter {
    channel?: string;
    recipient?: string;
    sender?: string;
    since?: string;
    limit?: number;
}
/** Model and effort are asked for in the owner's words (model, family, weight, effort, nativeEffort) and resolved by the router. */
export interface HubHandoffInput extends SelectionRequest, Partial<AccessFields> {
    /** Source agent, app component, or conversation id initiating the handoff */
    from: string;
    /** Target CLI provider ('claude' | 'codex' | 'agy' | 'grok' | 'kimi') */
    toProvider: ProviderId;
    /** Mode for the target execution ('single-call' kills on completion; 'conversational' opens/sustains a conversation) */
    mode?: 'single-call' | 'conversational';
    /** Existing conversation to hand off into, if one is already open */
    targetConversationId?: string;
    /** The old name of targetConversationId, still accepted */
    targetSessionId?: string;
    /** Target working directory (cd / cwd) with automatic workspace trust bypass */
    cd?: string;
    /** System instruction for the receiving agent */
    systemInstruction?: string;
    /** Operation type framing for the receiving agent */
    operationType?: string;
    /** Handoff task / user input for the receiving agent */
    userInput: string;
    /** Optional context/output from the previous agent to attach to the handoff */
    contextPayload?: string;
    /** Optional local media file paths to pass along (permissions unlocked automatically) */
    media?: string[];
}
/**
 * Multi-Agent & App Communication Hub:
 * Connects host applications, Cloud MCP clients, local MCP clients, and the 5 CLI providers
 * (`claude`, `codex`, `agy`, `grok`, `kimi`) over a shared persistent + real-time pub/sub bus.
 */
export declare class CommunicationHub {
    private readonly router;
    private readonly emitter;
    private readonly logFilePath;
    constructor(router: CallmeshRouter, hubDir?: string);
    /**
     * Publishes a message or event to the Communication Hub, persisting it to disk
     * and broadcasting it in real time to all connected in-app and SSE/Cloud subscribers.
     */
    /** The file every hub message is appended to; readers in other processes tail it. */
    get logPath(): string;
    publish(input: HubPublishInput): HubMessage;
    /**
     * Reads persisted messages from the Communication Hub matching the given filter.
     */
    read(filter?: HubReadFilter): HubMessage[];
    /**
     * Subscribes to live Hub messages in-process (or for SSE streaming to host apps / Cloud MCP).
     */
    subscribe(listener: (msg: HubMessage) => void, channel?: string): () => void;
    /**
     * Executes a direct Agent-to-Agent or App-to-Agent Handoff:
     * 1. Logs the outgoing handoff on the `handoffs` channel.
     * 2. Dispatches the task (+ contextPayload + media file paths + cd workspace trust bypass)
     *    to the target provider (`claude`, `codex`, `agy`, `grok`, `kimi`) in either `single-call`
     *    or `conversational` mode.
     * 3. Publishes the target agent's response back to the Hub and returns both the Hub receipts and execution result.
     */
    handoff(input: HubHandoffInput): Promise<{
        requestMessage: HubMessage;
        responseMessage: HubMessage;
        conversationId?: string;
        /** The old name of conversationId, kept for callers that read it */
        sessionId?: string;
        result: ExecutionResult;
    }>;
}
//# sourceMappingURL=communication-hub.d.ts.map