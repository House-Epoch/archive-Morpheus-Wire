import { CallingBuild, ConversationTurnRecord, ProviderId } from '../types/interaction';
import { CallmeshRouter } from '../router';
import { OperationError } from '../ops/registry';
import { ConversationalSession } from '../core/conversational-session';
/**
 * Normalized configuration and authority binding of a conversational session.
 * Contains zero raw secret/environment values: environment bindings record key names only.
 */
export interface SessionBindingRecord {
    provider: ProviderId;
    model: string | null;
    reasoningEffort: string | null;
    mode: string;
    workspace: string;
    allowedDirs: string[];
    toolless: boolean;
    isolated: boolean;
    noHooks: boolean;
    autoGrantPermissions: boolean;
    envKeys: string[];
    mcpServers: Record<string, {
        command: string;
        args: string[];
        envKeys: string[];
    }>;
    extraArgs: string[];
    binaryPath: string | null;
    providerOptions: Record<string, unknown>;
    metadata: Record<string, unknown>;
}
export interface PersistedSessionData {
    sessionId: string;
    provider: ProviderId;
    providerSessionId?: string;
    deliveryUncertain?: boolean;
    build: CallingBuild;
    binding?: SessionBindingRecord;
    revision?: number;
    createdAt: string;
    updatedAt: string;
    closed: boolean;
    history: ConversationTurnRecord[];
}
export interface SaveSessionOptions {
    createdAt?: string;
    expectedRevision?: number;
    /**
     * The record on disk is damaged: move it aside (as <file>.damaged-<timestamp>) and write this conversation in its place,
     * as revision 1. Without this a save over a damaged record is refused (conversation_damaged).
     */
    replaceDamaged?: boolean;
}
export interface RestoreSessionContext {
    build: CallingBuild;
}
export declare function computeSessionBinding(build: CallingBuild, router?: Pick<CallmeshRouter, 'supportsEffort'>): SessionBindingRecord;
export declare function bindingsMatch(a: SessionBindingRecord, b: SessionBindingRecord): boolean;
/**
 * The one base of every error the conversation store raises, so a door (command, HTTP, MCP) recognises them all the same way:
 * `code` (the engine's OperationError code), `message`, `details` (machine-readable facts, such as the current revision) and
 * the HTTP status the code is served with.
 */
export declare class ConversationStoreError extends OperationError {
    readonly httpStatus: number;
    constructor(code: OperationError['code'], message: string, httpStatus: number);
    get details(): Record<string, unknown> | undefined;
}
/** The id is not one a conversation can have (empty, ".", "..", a reserved device name, malformed text, too long, not a string). */
export declare class InvalidConversationIdError extends ConversationStoreError {
    constructor(message: string);
}
/**
 * Another writer changed the conversation after this writer read it. Nothing was written. The conversation's current
 * revision is in `currentRevision` (0 = the record is gone): re-read the conversation and carry on from there. The turn
 * that was already answered is not to be run again.
 */
export declare class StaleSessionRevisionError extends ConversationStoreError {
    readonly conversationId: string;
    readonly expectedRevision: number;
    readonly currentRevision: number;
    constructor(sessionId: string, expected: number, actual: number);
    /** What a door sends along with the code */
    get details(): Record<string, unknown>;
}
/** The conversation's lock was held by a live process for the whole wait. Nothing was written; try again shortly. */
export declare class ConversationBusyError extends ConversationStoreError {
    readonly conversationId: string;
    constructor(sessionId: string, waitedMs: number);
    get details(): Record<string, unknown>;
}
/**
 * The record of a conversation is there but cannot be used: it does not parse, it fails its shape check, or it names another
 * conversation than its file name claims. The file is kept exactly as it is. Repair it by hand, or save over it with
 * `replaceDamaged`, which first moves it aside under a timestamped name.
 */
export declare class ConversationDamagedError extends ConversationStoreError {
    readonly conversationId: string;
    readonly file: string;
    readonly reason: string;
    constructor(sessionId: string, file: string, reason: string);
    get details(): Record<string, unknown>;
}
/** The file system refused to read the record of a conversation (not a missing file, not bad content). Nothing was changed. */
export declare class ConversationUnreadableError extends ConversationStoreError {
    readonly conversationId: string;
    readonly file: string;
    readonly reason: string;
    constructor(sessionId: string, file: string, reason: string);
    get details(): Record<string, unknown>;
}
/** One record the inventory could not list: the file, why, and the conversation id when the record names one. */
export interface DamagedConversation {
    state: 'damaged' | 'unreadable';
    file: string;
    reason: string;
    conversationId?: string;
}
export interface ConversationInventory {
    sessions: PersistedSessionData[];
    damaged: DamagedConversation[];
}
/**
 * The file name stem of a conversation id: every byte of the id (as UTF-8) outside [A-Za-z0-9._-] is written as %XX, so two
 * different ids never name one file ("alias/a" is "alias%2Fa", "alias?a" is "alias%3Fa"). An id made only of [A-Za-z0-9_-]
 * keeps the name it always had. Refused as invalid_input: an id that is not a string, is empty, is "." or "..", has an unpaired
 * surrogate (it would not survive as UTF-8), names a Windows reserved device (CON, NUL, COM1 ...), or is longer than a file
 * name can carry.
 */
export declare function conversationFileStem(sessionId: unknown): string;
export interface PersistentSessionStoreOptions {
    /** How long a write waits for another process's lock on the same conversation (default: one lease plus five seconds) */
    lockWaitMs?: number;
}
/**
 * Disk-backed session store allowing External CLI Operator invocations
 * (`callmesh session open` -> `callmesh session send` -> `callmesh session close`)
 * to sustain multi-turn conversational state across separate terminal processes.
 */
export declare class PersistentSessionStore {
    private readonly storeDir;
    private readonly trackedRevisions;
    private readonly lockWaitMs;
    private readonly fences;
    constructor(storeDir?: string, options?: PersistentSessionStoreOptions);
    getStoreDir(): string;
    /** The lock file that guards one conversation's record (the same ticket every engine lock writes: lock-ticket.ts). */
    lockPathOf(sessionId: string): string;
    /**
     * Runs `fn` while this process holds the conversation's lock, so that reading the stored revision, checking it and writing
     * the file are one step across processes (save, close and delete of one conversation never interleave). The lock is the
     * engine's own ticket ({pid, startMs, lease, fence}): a ticket whose process is gone, whose lease ran out or whose pid was
     * reused is taken over at once. `fn` is short and synchronous, so the lease is never renewed.
     */
    private withLock;
    /** The lock take of RoomManager.tryTakeLock, for a file of this store. */
    private tryTakeLock;
    /** Journal every turn before dispatch and after its result is recorded. */
    trackSession(session: ConversationalSession): void;
    saveSession(session: ConversationalSession, createdAtOrOptions?: string | SaveSessionOptions): PersistedSessionData;
    /**
     * Moves a damaged record aside as <file>.damaged-<timestamp> (never deleted) and returns the name it was given. Takes the
     * conversation's lock. The record's own name is free afterwards: the conversation reads as absent.
     */
    quarantineDamaged(sessionId: string): string | undefined;
    private moveAside;
    /**
     * A plain id (only [A-Za-z0-9_-]) is filed under the very name an old-mapping id used for its record ("alias/a" was filed as
     * alias_a.json, and so is the id "alias_a"). When the file at this id's own name holds the old-mapping record of another id,
     * that record is moved to the other id's own name first (or, when that name is taken, aside), so saving never overwrites it.
     */
    private clearOtherIdsOldNameFile;
    /** Reads one file: missing, refused by the file system (after a few tries when it is only busy), or its text. */
    private readText;
    /**
     * What is on disk for one id: absent, ok, damaged (there, but it does not parse, fails the shape check, or names another id
     * than its file name claims) or unreadable (the file system refused). The new file name is looked up first, then the one the
     * store used before ids were encoded. A record found under the old name that belongs to another id is not this id's.
     */
    private probe;
    /** How a record's own id relates to the file it is in: its new name, its old-mapping name, or neither. */
    private namesFile;
    /** The text of a record as a record: parsed, shape-checked, its variable references decoded. Or why it is damaged. */
    private parseRecord;
    /**
     * One id, three outcomes: undefined (absent), the record, or a thrown error. A record that is there but cannot be used throws
     * ConversationDamagedError (conversation_damaged; the file is left exactly as it is) and one the file system refused throws
     * ConversationUnreadableError (conversation_unreadable). An id that cannot be a conversation id throws invalid_input.
     */
    loadSessionData(sessionId: string): PersistedSessionData | undefined;
    restoreSession(router: CallmeshRouter, sessionId: string, current?: RestoreSessionContext): Promise<ConversationalSession>;
    /**
     * Every record in the store, in two lists: the healthy ones (newest first) and the ones that cannot be listed as a
     * conversation, each with its file and the reason. A damaged or unreadable file is never skipped silently, never changed and
     * never deleted by listing.
     */
    inventory(includeClosed?: boolean): ConversationInventory;
    /** The healthy records only (see inventory for the ones that cannot be listed). */
    listSessions(includeClosed?: boolean): PersistedSessionData[];
    markClosed(sessionId: string): boolean;
    /**
     * Removes the record. A damaged record is not deleted but moved aside (as <file>.damaged-<timestamp>), so a repair is
     * still possible; either way the conversation is gone from the store and this returns true.
     */
    deleteSessionFile(sessionId: string): boolean;
    private getFilePath;
}
//# sourceMappingURL=session-store.d.ts.map