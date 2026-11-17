import { CallingBuild, ConversationTurnRecord, ExecutionResult, ProviderId, TurnInput } from '../types/interaction';
import { ProviderSessionDriver } from '../providers/provider-contract';
import { InteractionComposer } from './interaction-composer';
import { MediaPathManager } from '../media/media-manager';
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
export declare class ConversationalSession {
    private readonly driverSession;
    private readonly composer;
    private readonly mediaManager;
    private customSessionId?;
    private readonly history;
    private readonly stagedMediaFiles;
    private needsHistoryReplay;
    private deliveryUncertain;
    private deliveryJournal?;
    /** Tail of the turn queue: each send() waits for the turn before it, so turns never overlap. */
    private turnQueue;
    constructor(driverSession: ProviderSessionDriver, composer: InteractionComposer, mediaManager: MediaPathManager);
    get sessionId(): string;
    restorePersistedState(sessionId: string, providerSessionId: string | undefined, history: ConversationTurnRecord[], deliveryUncertain?: boolean): void;
    get provider(): ProviderId;
    get build(): CallingBuild;
    /**
     * Returns the active working directory (`cd` / `cwd`) for this session.
     */
    getCwd(): string;
    /**
     * Updates the active working directory (`cd` / `cwd`) for subsequent turns in this session,
     * validating the directory and automatically unlocking workspace trust for it.
     */
    setCwd(newCd: string, options?: {
        createIfMissing?: boolean;
    }): string;
    getProviderSessionId(): string | undefined;
    setDeliveryJournal(journal: () => void): void;
    isDeliveryUncertain(): boolean;
    getTurnCount(): number;
    getHistory(): ConversationTurnRecord[];
    isClosed(): boolean;
    /**
     * Sends the next message in the ongoing conversational session.
     * Accepts either a plain prompt string or a `TurnInput` object with media attachments.
     */
    send(inputOrPrompt: string | TurnInput): Promise<ExecutionResult>;
    private sendTurnNow;
    /**
     * Closes the conversational session, terminates any persistent terminal process,
     * and cleans up any temporary media files staged during the conversation.
     */
    close(): Promise<void>;
}
//# sourceMappingURL=conversational-session.d.ts.map