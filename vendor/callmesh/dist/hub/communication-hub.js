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
exports.CommunicationHub = void 0;
const state_root_1 = require("../process/state-root");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const events_1 = require("events");
const conversation_1 = require("../surface/conversation");
const resolve_1 = require("../selection/resolve");
const registry_1 = require("../ops/registry");
const access_1 = require("../process/access");
/**
 * Multi-Agent & App Communication Hub:
 * Connects host applications, Cloud MCP clients, local MCP clients, and the 5 CLI providers
 * (`claude`, `codex`, `agy`, `grok`, `kimi`) over a shared persistent + real-time pub/sub bus.
 */
class CommunicationHub {
    router;
    emitter = new events_1.EventEmitter();
    logFilePath;
    constructor(router, hubDir) {
        this.router = router;
        const baseDir = hubDir || path.join((0, state_root_1.defaultStateRoot)(), 'hub');
        fs.mkdirSync(baseDir, { recursive: true });
        this.logFilePath = path.join(baseDir, 'messages.jsonl');
        this.emitter.setMaxListeners(100);
    }
    /**
     * Publishes a message or event to the Communication Hub, persisting it to disk
     * and broadcasting it in real time to all connected in-app and SSE/Cloud subscribers.
     */
    /** The file every hub message is appended to; readers in other processes tail it. */
    get logPath() {
        return this.logFilePath;
    }
    publish(input) {
        const message = {
            id: `hub-msg-${crypto.randomUUID()}`,
            timestamp: new Date().toISOString(),
            channel: input.channel || 'general',
            sender: input.sender,
            recipient: input.recipient,
            type: input.type || 'message',
            text: input.text,
            media: input.media,
            metadata: input.metadata,
        };
        fs.appendFileSync(this.logFilePath, `${JSON.stringify(message)}\n`, 'utf8');
        this.emitter.emit('message', message);
        this.emitter.emit(`channel:${message.channel}`, message);
        return message;
    }
    /**
     * Reads persisted messages from the Communication Hub matching the given filter.
     */
    read(filter = {}) {
        if (!fs.existsSync(this.logFilePath)) {
            return [];
        }
        const lines = fs
            .readFileSync(this.logFilePath, 'utf8')
            .split(/\r?\n/)
            .filter((l) => l.trim().length > 0);
        const parsed = [];
        for (const line of lines) {
            try {
                const msg = JSON.parse(line);
                if (filter.channel && msg.channel !== filter.channel)
                    continue;
                if (filter.recipient && msg.recipient !== filter.recipient)
                    continue;
                if (filter.sender && msg.sender !== filter.sender)
                    continue;
                if (filter.since && msg.timestamp <= filter.since)
                    continue;
                parsed.push(msg);
            }
            catch {
                // Ignore malformed lines
            }
        }
        const limit = filter.limit ?? 50;
        return parsed.slice(-limit);
    }
    /**
     * Subscribes to live Hub messages in-process (or for SSE streaming to host apps / Cloud MCP).
     */
    subscribe(listener, channel) {
        const eventName = channel ? `channel:${channel}` : 'message';
        this.emitter.on(eventName, listener);
        return () => {
            this.emitter.off(eventName, listener);
        };
    }
    /**
     * Executes a direct Agent-to-Agent or App-to-Agent Handoff:
     * 1. Logs the outgoing handoff on the `handoffs` channel.
     * 2. Dispatches the task (+ contextPayload + media file paths + cd workspace trust bypass)
     *    to the target provider (`claude`, `codex`, `agy`, `grok`, `kimi`) in either `single-call`
     *    or `conversational` mode.
     * 3. Publishes the target agent's response back to the Hub and returns both the Hub receipts and execution result.
     */
    async handoff(input) {
        const targetConversationId = (0, conversation_1.pickIdSpelling)(input.targetConversationId, input.targetSessionId, 'targetConversationId', 'targetSessionId');
        // checked before anything is published; a conversation that already exists keeps the model and level it was opened with
        const selection = (0, resolve_1.selectionFrom)(input);
        if (targetConversationId && !(0, resolve_1.selectionIsEmpty)(selection)) {
            throw new registry_1.OperationError('invalid_input', 'a conversation keeps the model and level it was opened with; model, weight, family and effort cannot be given when handing off into one');
        }
        // the access controls, checked before anything is published; a conversation that already exists keeps its own
        const access = (0, access_1.accessFrom)(input, 'handoff');
        if (targetConversationId && Object.keys(access).length) {
            throw new registry_1.OperationError('invalid_input', 'a conversation keeps the access it was opened with; toolless, isolated, sandboxPolicy, confinement, autoGrantPermissions and mcpServers cannot be given when handing off into one');
        }
        const combinedPrompt = input.contextPayload
            ? `[Handoff Context from ${input.from}]\n${input.contextPayload}\n\n[Handoff Task]\n${input.userInput}`
            : input.userInput;
        const requestMessage = this.publish({
            channel: 'handoffs',
            sender: input.from,
            recipient: input.toProvider,
            type: 'handoff',
            text: combinedPrompt,
            media: input.media,
            metadata: {
                mode: input.mode || 'single-call',
                cd: input.cd,
                targetConversationId,
            },
        });
        let result;
        let activeSessionId = targetConversationId;
        if (targetConversationId) {
            const existing = this.router.getSession(targetConversationId);
            if (!existing) {
                throw new Error(`Target conversation '${targetConversationId}' not found for handoff.`);
            }
            if (input.cd) {
                existing.setCwd(input.cd);
            }
            result = await existing.send({
                userInput: combinedPrompt,
                cd: input.cd,
                media: input.media,
            });
        }
        else if (input.mode === 'conversational') {
            const session = await this.router.openSession((0, access_1.withAccess)({
                id: `handoff-chat-${input.toProvider}-${crypto.randomUUID().slice(0, 8)}`,
                provider: input.toProvider,
                mode: 'conversational',
                systemInstruction: input.systemInstruction,
                operation: input.operationType ? { operationType: input.operationType } : undefined,
                cd: input.cd,
                autoGrantPermissions: true,
                selection,
            }, access), { cd: input.cd });
            activeSessionId = session.sessionId;
            result = await session.send({
                userInput: combinedPrompt,
                media: input.media,
            });
        }
        else {
            result = await this.router.call((0, access_1.withAccess)({
                id: `handoff-single-${input.toProvider}-${crypto.randomUUID().slice(0, 8)}`,
                provider: input.toProvider,
                mode: 'single-call',
                systemInstruction: input.systemInstruction,
                operation: input.operationType ? { operationType: input.operationType } : undefined,
                cd: input.cd,
                autoGrantPermissions: true,
                selection,
            }, access), {
                userInput: combinedPrompt,
                media: input.media,
            }, { cd: input.cd });
        }
        const responseMessage = this.publish({
            channel: 'handoffs',
            sender: input.toProvider,
            recipient: input.from,
            type: 'handoff',
            text: result.text,
            metadata: {
                inReplyTo: requestMessage.id,
                conversationId: activeSessionId,
                providerSessionId: result.providerSessionId,
                durationMs: result.durationMs,
                processKilled: result.processKilled,
            },
        });
        return {
            requestMessage,
            responseMessage,
            conversationId: activeSessionId,
            sessionId: activeSessionId,
            result,
        };
    }
}
exports.CommunicationHub = CommunicationHub;
//# sourceMappingURL=communication-hub.js.map