"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ConversationalSession = void 0;
const outcome_js_1 = require("../process/outcome.js");
const registry_1 = require("../ops/registry");
const access_1 = require("../process/access");
const provider_contract_1 = require("../providers/provider-contract");
const tracked_session_driver_1 = require("./tracked-session-driver");
const turn_runner_1 = require("./turn-runner");
function hasNativeSessionId(id) {
    return typeof id === 'string' && id.trim() === id && id.trim().length > 0 && !/^(pending-|continue-)/i.test(id);
}
function formatHistoryReplay(history, currentInput) {
    const blocks = history.map((turn) => `Turn ${turn.turnNumber}:\nUser: ${turn.userInput}\nAssistant: ${turn.result.text}`);
    return `[Conversation History]\n${blocks.join('\n\n')}\n\n[Current User Input]\n${currentInput}`;
}
/**
 * High-level Conversational Session handle returned to applications.
 *
 * Lifecycle guarantee:
 * - Turn 1 sends the System Instruction + Operation Framing + Turn 1 User Input + Media File Paths.
 * - Turn 2, Turn 3, ... resume the provider's native session when available, or replay the saved turn history
 *   alongside the initial framing when native resume is unavailable, reporting which continuity mode ran.
 * - All media files attached during the session have their parent directories automatically unlocked.
 * - Closing the session kills any persistent terminal process and cleans up staged temporary media files.
 */
class ConversationalSession {
    driverSession;
    composer;
    mediaManager;
    customSessionId;
    history = [];
    stagedMediaFiles = [];
    needsHistoryReplay = false;
    deliveryUncertain = false;
    deliveryJournal;
    /** Tail of the turn queue: each send() waits for the turn before it, so turns never overlap. */
    turnQueue = Promise.resolve();
    constructor(driverSession, composer, mediaManager) {
        this.driverSession = driverSession;
        this.composer = composer;
        this.mediaManager = mediaManager;
    }
    get sessionId() {
        return this.customSessionId || this.driverSession.sessionId;
    }
    restorePersistedState(sessionId, providerSessionId, history, deliveryUncertain = false) {
        this.deliveryUncertain = deliveryUncertain;
        this.customSessionId = sessionId;
        this.history.splice(0, this.history.length, ...history);
        const canHydrate = this.driverSession instanceof tracked_session_driver_1.TrackedSessionDriver
            ? this.driverSession.canHydrateState()
            : typeof this.driverSession.hydrateState === 'function';
        const agyLivePipe = this.driverSession.provider === 'agy' && this.driverSession.build.providerOptions?.persistentStdio === true;
        if (hasNativeSessionId(providerSessionId) && canHydrate && !agyLivePipe) {
            this.driverSession.hydrateState(providerSessionId, history.length);
            this.needsHistoryReplay = false;
        }
        else {
            this.needsHistoryReplay = history.length > 0;
        }
    }
    get provider() {
        return this.driverSession.provider;
    }
    get build() {
        return this.driverSession.build;
    }
    /**
     * Returns the active working directory (`cd` / `cwd`) for this session.
     */
    getCwd() {
        return this.driverSession.build.cd || this.driverSession.build.cwd || process.cwd();
    }
    /**
     * Updates the active working directory (`cd` / `cwd`) for subsequent turns in this session,
     * validating the directory and automatically unlocking workspace trust for it.
     */
    setCwd(newCd, options) {
        const resolved = this.composer.trustManager.resolveWorkspaceCwd({
            cd: newCd,
            createIfMissing: options?.createIfMissing ?? this.driverSession.build.createCwdIfMissing,
            bypassTrust: (0, access_1.bypassAllowed)(this.driverSession.build),
        });
        this.driverSession.build.cd = resolved.cwd;
        this.driverSession.build.cwd = resolved.cwd;
        return resolved.cwd;
    }
    getProviderSessionId() {
        return this.driverSession.getProviderSessionId();
    }
    setDeliveryJournal(journal) { this.deliveryJournal = journal; }
    isDeliveryUncertain() { return this.deliveryUncertain; }
    getTurnCount() {
        return this.history.length;
    }
    getHistory() {
        return [...this.history];
    }
    isClosed() {
        return this.driverSession.isClosed();
    }
    /**
     * Sends the next message in the ongoing conversational session.
     * Accepts either a plain prompt string or a `TurnInput` object with media attachments.
     */
    send(inputOrPrompt) {
        // One turn at a time: a second send() waits for the first to finish (or fail),
        // so it gets the next turn number and the history stays in order.
        const run = this.turnQueue.then(() => this.sendTurnNow(inputOrPrompt));
        this.turnQueue = run.catch(() => undefined);
        return run;
    }
    async sendTurnNow(inputOrPrompt) {
        if (this.driverSession.isClosed()) {
            throw new Error(`Cannot send message: ConversationalSession '${this.sessionId}' is already closed.`);
        }
        if (this.deliveryUncertain)
            throw Object.assign(new Error('Previous delivery outcome is unknown; reconcile before sending again'), { code: 'outcome_unknown' });
        const input = typeof inputOrPrompt === 'string' ? { userInput: inputOrPrompt } : inputOrPrompt;
        const nextTurnNumber = this.history.length + 1;
        const priorCount = this.history.length;
        const hasIdGetter = typeof this.driverSession.getProviderSessionId === 'function';
        const nativeIdBefore = hasIdGetter ? this.driverSession.getProviderSessionId() : undefined;
        const useNativeResume = priorCount > 0 && !this.needsHistoryReplay && hasIdGetter && hasNativeSessionId(nativeIdBefore);
        if (priorCount > 0 && !useNativeResume)
            throw Object.assign(new Error('Exact continuation requires a usable provider session ID and a resumable driver'), { code: 'exact_session_unavailable' });
        const replayHistory = false;
        const continuity = priorCount === 0
            ? { mode: 'initial', replayedTurns: 0 }
            : useNativeResume
                ? { mode: 'native_resume', ...(nativeIdBefore ? { providerSessionId: nativeIdBefore } : {}), replayedTurns: 0 }
                : { mode: 'history_replayed', replayedTurns: priorCount };
        const effectiveTurnNumber = replayHistory ? 1 : nextTurnNumber;
        const effectiveInput = replayHistory
            ? { ...input, userInput: formatHistoryReplay(this.history, input.userInput) }
            : input;
        const preparedTurn = this.composer.prepareTurn(this.driverSession.build, effectiveInput, effectiveTurnNumber, this.sessionId);
        this.stagedMediaFiles.push(...preparedTurn.mediaFiles.filter((m) => m.stagedByRouter));
        await this.driverSession.prepareAdmission?.(preparedTurn);
        this.deliveryUncertain = true;
        try {
            this.deliveryJournal?.();
        }
        catch (err) {
            this.deliveryUncertain = false;
            if (err instanceof registry_1.OperationError)
                throw err;
            throw Object.assign(new Error(`Could not journal delivery before dispatch: ${err.message}`), { code: 'delivery_journal_failed' });
        }
        let rawResult;
        try {
            rawResult =
                this.driverSession instanceof tracked_session_driver_1.TrackedSessionDriver
                    ? await this.driverSession.runManagedTurn({
                        preparedTurn,
                        input: effectiveInput,
                        reprepare: (steeredUserInput) => this.composer.prepareTurn(this.driverSession.build, {
                            ...input,
                            userInput: replayHistory
                                ? formatHistoryReplay(this.history, steeredUserInput)
                                : steeredUserInput,
                        }, effectiveTurnNumber, this.sessionId),
                    })
                    : (0, turn_runner_1.sanitizeExecutionResult)((0, outcome_js_1.classifyOutcome)(await this.driverSession.sendTurn(preparedTurn, effectiveInput)), this.driverSession.build);
        }
        catch (err) {
            if (err instanceof provider_contract_1.ConnectorAdmissionError) {
                this.deliveryUncertain = false;
                try {
                    this.deliveryJournal?.();
                }
                catch (journalError) {
                    this.deliveryUncertain = true;
                    throw Object.assign(new Error(`Admission failed and the delivery journal could not be cleared: ${journalError.message}`), { code: 'outcome_unknown' });
                }
            }
            throw err;
        }
        this.deliveryUncertain = (0, outcome_js_1.classifyOutcome)(rawResult).status !== 'ok';
        const result = {
            ...(0, outcome_js_1.classifyOutcome)(rawResult),
            turnNumber: nextTurnNumber,
            continuity,
        };
        if (replayHistory && hasIdGetter && hasNativeSessionId(this.driverSession.getProviderSessionId())) {
            this.needsHistoryReplay = false;
        }
        this.history.push({
            turnNumber: nextTurnNumber,
            timestamp: new Date().toISOString(),
            userInput: input.userInput,
            mediaFiles: preparedTurn.mediaFiles,
            result,
        });
        try {
            this.deliveryJournal?.();
        }
        catch (err) {
            this.deliveryUncertain = true;
            throw Object.assign(new Error(`Turn completed but its journal could not be committed: ${err.message}`), { code: 'outcome_unknown' });
        }
        return result;
    }
    /**
     * Closes the conversational session, terminates any persistent terminal process,
     * and cleans up any temporary media files staged during the conversation.
     */
    async close() {
        await this.driverSession.close();
        this.mediaManager.cleanupStagedFiles(this.stagedMediaFiles, this.sessionId);
    }
}
exports.ConversationalSession = ConversationalSession;
//# sourceMappingURL=conversational-session.js.map