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
exports.ExternalCliOperator = exports.SESSION_OPEN_SCHEMA = exports.SINGLE_CALL_SCHEMA = void 0;
const crypto = __importStar(require("crypto"));
const router_1 = require("../router");
const resolve_1 = require("../selection/resolve");
const session_store_1 = require("./session-store");
const access_1 = require("../process/access");
const registry_1 = require("../ops/registry");
const call_receipts_1 = require("./call-receipts");
const ANY = {};
/** What a one-off call takes. Any other field is refused with invalid_input before anything is admitted or launched. */
exports.SINGLE_CALL_SCHEMA = {
    type: 'object',
    properties: {
        provider: ANY, userInput: ANY, systemInstruction: ANY, operationType: ANY, operationInstructions: ANY,
        model: ANY, family: ANY, weight: ANY, effort: ANY, nativeEffort: ANY,
        env: ANY, cd: ANY, cwd: ANY, createCwdIfMissing: ANY, media: ANY, idempotencyKey: ANY,
        ...(0, access_1.accessProperties)(),
    },
};
/** What opening a conversation takes. Any other field is refused with invalid_input before anything is launched or saved. */
exports.SESSION_OPEN_SCHEMA = {
    type: 'object',
    properties: {
        provider: ANY, systemInstruction: ANY, operationType: ANY, operationInstructions: ANY,
        model: ANY, family: ANY, weight: ANY, effort: ANY, nativeEffort: ANY,
        env: ANY, cd: ANY, cwd: ANY, createCwdIfMissing: ANY, initialPrompt: ANY, media: ANY, providerOptions: ANY,
        ...(0, access_1.accessProperties)(),
    },
};
/**
 * External CLI Operator:
 * Allows external terminal agents and shell scripts to drive `callmesh` across
 * both Single-Off calls and multi-turn Conversational sessions from the command line.
 */
class ExternalCliOperator {
    router;
    sessionStore;
    callReceipts;
    constructor(router, sessionStore, callReceipts) {
        this.router = router || new router_1.CallmeshRouter();
        this.sessionStore = sessionStore || new session_store_1.PersistentSessionStore();
        this.callReceipts = callReceipts || new call_receipts_1.CallReceiptStore();
    }
    /**
     * Executes a single-off call and guarantees process tree termination after completion.
     */
    async runSingleCall(params) {
        // the fields and the access controls are checked before anything is admitted, with or without a retry key
        const unknown = (0, registry_1.checkSchema)(params, exports.SINGLE_CALL_SCHEMA, 'call');
        if (unknown)
            throw new registry_1.OperationError('invalid_input', unknown);
        (0, access_1.accessFrom)(params, 'call');
        const key = (0, call_receipts_1.readIdempotencyKey)(params.idempotencyKey);
        if (!key)
            return this.runSingleCallNow(params);
        const request = {
            provider: params.provider, userInput: params.userInput, systemInstruction: params.systemInstruction,
            operationType: params.operationType, operationInstructions: params.operationInstructions,
            selection: (0, resolve_1.selectionFrom)(params), cd: params.cd || params.cwd, media: params.media, toolless: params.toolless,
            ...(params.env ? { envKeys: Object.keys(params.env).sort() } : {}),
            // every access control the request names: the same key with different access is a different request
            ...(0, access_1.accessDigest)(params),
        };
        return this.callReceipts.run(key, request, () => this.runSingleCallNow(params));
    }
    async runSingleCallNow(params) {
        const targetCd = params.cd || params.cwd;
        const build = {
            id: `ext-single-${params.provider}-${crypto.randomUUID().slice(0, 8)}`,
            provider: params.provider,
            mode: 'single-call',
            systemInstruction: params.systemInstruction,
            operation: params.operationType || params.operationInstructions
                ? {
                    operationType: params.operationType,
                    instructions: params.operationInstructions,
                }
                : undefined,
            selection: (0, resolve_1.selectionFrom)(params),
            env: params.env,
            cd: targetCd,
            cwd: targetCd,
            createCwdIfMissing: params.createCwdIfMissing,
        };
        return this.router.call((0, access_1.withAccess)(build, params, 'call'), {
            userInput: params.userInput,
            cd: targetCd,
            media: params.media,
        });
    }
    /**
     * Opens a persistent conversational session (persisted to disk so subsequent shell commands
     * can send turns via `sendSessionTurn` without repeating the system instruction).
     */
    async openSession(params) {
        const unknown = (0, registry_1.checkSchema)(params, exports.SESSION_OPEN_SCHEMA, 'conversation');
        if (unknown)
            throw new registry_1.OperationError('invalid_input', unknown);
        (0, access_1.accessFrom)(params, 'conversation');
        const targetCd = params.cd || params.cwd;
        const build = {
            id: `ext-chat-${params.provider}-${crypto.randomUUID().slice(0, 8)}`,
            provider: params.provider,
            mode: 'conversational',
            systemInstruction: params.systemInstruction,
            operation: params.operationType || params.operationInstructions
                ? {
                    operationType: params.operationType,
                    instructions: params.operationInstructions,
                }
                : undefined,
            selection: (0, resolve_1.selectionFrom)(params),
            env: params.env,
            cd: targetCd,
            cwd: targetCd,
            createCwdIfMissing: params.createCwdIfMissing,
            providerOptions: params.providerOptions,
        };
        const session = await this.router.openSession((0, access_1.withAccess)(build, params, 'conversation'), {
            cd: targetCd,
            createCwdIfMissing: params.createCwdIfMissing,
        });
        return this.finishOpenSession(session, params.initialPrompt, params.media);
    }
    /**
     * Opens and persists a conversational session from a registered build id or inline `CallingBuild`,
     * sharing the exact same store persistence path as `openSession`.
     */
    async openBuildSession(build, options) {
        const session = await this.router.openSession(build, {
            cd: options?.cd || options?.cwd,
            createCwdIfMissing: options?.createCwdIfMissing,
        });
        return this.finishOpenSession(session, options?.initialPrompt, options?.media);
    }
    async finishOpenSession(session, initialPrompt, media) {
        let firstTurnResult;
        // Persist an uncertainty fence before the first possible provider submission.
        // Restored conversations install the same journal in restoreSession().
        this.sessionStore.trackSession(session);
        if (initialPrompt) {
            firstTurnResult = await session.send({
                userInput: initialPrompt,
                media,
            });
        }
        const saved = this.sessionStore.saveSession(session);
        return {
            sessionId: saved.sessionId,
            provider: saved.provider,
            providerSessionId: saved.providerSessionId,
            cwd: session.getCwd(),
            turnCount: saved.history.length,
            revision: saved.revision,
            firstTurnResult,
            selection: session.build?.selectionReceipt,
            ...(session.build ? { access: this.router.describeAccess(session.build) } : {}),
            build: saved.build,
        };
    }
    /**
     * Sends the next turn into an existing conversational session by `sessionId`.
     * - If this is Turn 1 (because `openSession` was called without `initialPrompt`), sends
     *   `System Instruction + Operation Framing + User Input + Media File Paths`.
     * - If this is Turn 2+, resumes natively or replays saved history, then persists the updated record.
     */
    async sendSessionTurn(params) {
        const session = await this.sessionStore.restoreSession(this.router, params.sessionId);
        const overrideCd = params.cd || params.cwd;
        if (overrideCd) {
            session.setCwd(overrideCd);
        }
        const result = await session.send(params.turnInput ?? {
            userInput: params.userInput,
            cd: overrideCd,
            media: params.media,
        });
        const saved = this.sessionStore.saveSession(session);
        return {
            sessionId: saved.sessionId,
            provider: saved.provider,
            providerSessionId: saved.providerSessionId,
            cwd: session.getCwd(),
            turnNumber: result.turnNumber,
            revision: saved.revision,
            continuity: result.continuity,
            history: saved.history,
            result,
            selection: session.build?.selectionReceipt,
            ...(session.build ? { access: this.router.describeAccess(session.build) } : {}),
        };
    }
    /**
     * Delivers text to the session's running turn. 'injected' = written into the live process as its next input;
     * 'restarted' = running one-shot turn was cancelled and restarted with steer prepended; 'unsupported' = cannot take
     * input mid-run; 'idle' = no turn is running. Only turns running in this process can be reached.
     */
    async steerSession(input) {
        return this.router.steerSession(input.sessionId, input.text);
    }
    /** Cancels the session's running turn (if any) and resolves once the process has exited. */
    async cancelSessionTurn(sessionId, options = {}) {
        return this.router.cancelSessionTurn(sessionId, options);
    }
    /**
     * Stops the session's running turn by the stop contract (stop request, grace period, hard kill of the process
     * tree) and resolves once the process has exited, with the one `stopped` event of each stopped turn.
     */
    async stopSessionTurn(sessionId, options = {}) {
        return this.router.stopSessionTurn(sessionId, options);
    }
    listSessions(includeClosed = false) {
        return this.sessionStore.listSessions(includeClosed);
    }
    /** The healthy conversations and, beside them, the records that could not be listed (damaged or unreadable) with the reason. */
    listSessionsWithDamaged(includeClosed = false) {
        return this.sessionStore.inventory(includeClosed);
    }
    getSessionData(sessionId) {
        return this.sessionStore.loadSessionData(sessionId);
    }
    async closeSession(sessionId) {
        const closedInMemory = await this.router.closeSession(sessionId);
        const closedInStore = this.sessionStore.markClosed(sessionId);
        return { sessionId, closed: closedInStore || closedInMemory };
    }
}
exports.ExternalCliOperator = ExternalCliOperator;
//# sourceMappingURL=cli-operator.js.map