import { BeadsSource } from './opstead-beads';
import { MessageInterface } from './message-source';
import { VerifiedOwnerProof } from '../ops/provenance';
import { RoomMetadata } from './opstead-coordination';
import { ExternalCliOperator } from '../operators/cli-operator';
import { ConfinementKind, McpServerSpec, ParsedProviderEvent, ProviderId, ReasoningEffort, SandboxPolicy } from '../types/interaction';
import { SelectionReceipt, SelectionRequest } from '../selection/resolve';
import type { ProviderModel } from '../providers/provider-contract';
import { ProgressEvent } from './room-progress';
import { AgentJobSource, TurnRecord, AgentStateConfig, AgentStateView, AgentStreamEvent, CycleLimits } from './agent-state';
import { ReplySchema } from './reply-schema';
import { DeliveryLimit } from './envelope';
import { PathLease } from './path-leases';
import { PromoteOptions, PromoteResult } from './promote';
import { RoomExecutionState } from '../ops/kernel';
import type { AdmissionStore } from '../ops/admission';
import { MemberCaps, MemberUsage, SupervisorAsk } from './room-supervisor';
export interface RoomMember {
    /** Handle, unique in the room, /^[a-z][a-z0-9_-]{0,31}$/ (stored lower-case) */
    name: string;
    /** Engine-issued, immutable identity of this admission (opaque: mem-<uuid>). A handle admitted again gets a new one. */
    membershipId?: string;
    /** 1 for the first admission of this handle in the room, one more each time it is admitted again */
    generation?: number;
    /** agent = a CLI provider callmesh runs; external = a person/app/cloud agent that posts and reads through the API */
    kind: 'agent' | 'external';
    provider?: ProviderId;
    model?: string;
    /** The program's own reasoning level for this member's turns, as resolved when it was added; dropped for a provider that has no such option */
    effort?: ReasoningEffort;
    /** 1 when the model and level were resolved under the selection contract; absent on a member added before it (its `model` and `effort` are the program's own and are launched as they are) */
    selectionContract?: 1;
    /** The receipt of that resolution */
    selection?: SelectionReceipt;
    designation?: string;
    systemInstruction?: string;
    toolless?: boolean;
    /** undefined = isolated (the default); false = run with the tool's own setup (its instruction file, hooks, skills) */
    isolated?: boolean;
    /** Extra environment variables for this member's process. Values go to the child process only and are kept in the
     *  room's secret store on disk, never in room.json. */
    env?: Record<string, string>;
    /** The member's own working folder (its sandbox under <room cd>/.room/<member>/); unset = the room's cd */
    cwd?: string;
    /** How the sandbox was made: a git worktree of the room folder, or a copy */
    sandbox?: 'worktree' | 'copy';
    /** The member's callmesh conversational session, set after its first turn */
    sessionId?: string;
    /** Last room message this member has been shown */
    seenSeq: number;
    /** Last inbox message delivered to this member (its own lane) */
    inboxSeq?: number;
    /** Last steer delivered to this member (its own lane: a steer handled out of order never skips a held inbox message) */
    steerSeq?: number;
    /** Before the split lanes: last direct message of either kind. Read once on load into both lanes, then dropped. */
    directSeq?: number;
    joinedAt: string;
    /** Per-member limits: turns in this room, failed tries, minutes per turn (defaults 6, 3, 20) */
    caps?: MemberCaps;
    /** The sandbox level this member was let in with (read-only, workspace-write, full-host); see R8 */
    sandbox_level?: string;
    /** Declared sandbox policy derived for this member ('read-only' | 'workspace-write' | 'danger-full-access', R8) */
    sandboxPolicy?: SandboxPolicy;
    /** Minimum confinement level required from the provider driver ('os-sandbox' | 'folder-only' | 'none', R8) */
    confinement?: ConfinementKind;
    /** false = this member never skips its tool's permission prompts, even with tools on (tools-on members skip them by default) */
    autoGrantPermissions?: boolean;
    /** MCP servers this member loads (a member with tools only) */
    mcpServers?: Record<string, McpServerSpec>;
    /** What the member has used against its caps */
    usage?: MemberUsage;
}
/** post = a person/app wrote to the room; reply = an agent's answer; inbox = a direct message read at the member's next
 *  turn; steer = a direct message that interrupts the member's running turn; system/error = the room itself.
 *  'message' is the kind every message had before kinds existed. */
export type RoomMessageKind = 'post' | 'reply' | 'inbox' | 'steer' | 'system' | 'error' | 'message';
export interface RoomMessage {
    seq: number;
    id: string;
    timestamp: string;
    sourceInterface?: MessageInterface;
    from: string;
    text: string;
    /** Resolved member names */
    mentions: string[];
    kind: RoomMessageKind;
    /** Recipients of a direct message (inbox, steer) */
    to?: string[];
    inReplyTo?: number;
    /** The post that started the round this message belongs to */
    rootSeq?: number;
    /** The caller's operation id: a retry with the same id returns the original receipt instead of running again */
    operationId?: string;
    /** Structured facts the room records (e.g. the outcome of a steer) */
    meta?: Record<string, unknown>;
    /** Digest of every member's authority (provider, model, tools, folder...) when this message was written */
    membersDigest?: string;
    /** 2 = the hash covers every field of the message */
    v?: 2;
    /** Hash of the message before this one (the room's starting hash for the first message) */
    prevHash?: string;
    /** v2: sha256 over prevHash and every other field; v1: over seq, time, sender, kind, text and inReplyTo */
    hash?: string;
    durationMs?: number;
}
export interface Room {
    id: string;
    name: string;
    opstead?: RoomMetadata;
    topic?: string;
    cd?: string;
    /** true = every member works in the room's cd itself (no per-member sandbox) */
    sharedCwd?: boolean;
    /** The room that started this one, when it was opened from inside another room's turn */
    parentRoomId?: string;
    createdAt: string;
    changedAt?: string;
    createdByBasis?: 'declared' | 'token' | 'verified_owner';
    changedBy?: string;
    changedByBasis?: 'declared' | 'token' | 'verified_owner' | 'engine_turn' | 'service' | 'unknown';
    sourceRevision?: string;
    closed: boolean;
    /** Engine-owned room execution lifecycle, replayed from the hashed room ledger. */
    executionState?: RoomExecutionState;
    /** Fences child turns and retries admitted under an earlier control generation. */
    controlGeneration?: number;
    controlOperationId?: string;
    controlRequestedAt?: string;
    maxHops: number;
    members: RoomMember[];
    lastSeq: number;
    /** Hash of the newest message: the head of the chain */
    headHash?: string;
    /** The most any member cap can reach, through mentions or the supervisor */
    maxCaps?: MemberCaps;
    /** The supervisor: on unless enabled is false. It asks the model every `everyEvents` events or `everyMinutes`. */
    supervisor?: {
        enabled?: boolean;
        everyEvents?: number;
        everyMinutes?: number;
    };
    /** What the `data` of a member's reply envelope must satisfy (see reply-schema.ts); unset = any object */
    replySchema?: ReplySchema;
    /** Names that may post, send and steer without being members. Unset = the host's default principals. */
    principals?: string[];
    /** The principal whose token created this room (a child room opened inside a turn) */
    createdBy?: string;
    /** Grants given at create (any JSON object), part of the room's fixed configuration */
    grants?: unknown;
}
/**
 * A member as asked for. Its model and effort are the owner's words (model, family, weight, effort low|normal|high, or the
 * program's own level as nativeEffort); the room resolves them with the one resolver when the member is added.
 */
export type NewMember = Omit<RoomMember, 'membershipId' | 'generation' | 'seenSeq' | 'joinedAt' | 'sessionId' | 'kind' | 'cwd' | 'sandbox' | 'directSeq' | 'inboxSeq' | 'steerSeq' | 'caps' | 'usage' | 'effort' | 'selection' | 'selectionContract'> & SelectionRequest & {
    kind?: 'agent' | 'external';
    caps?: Partial<MemberCaps>;
    /** The words a saved name holds: the lowest layer, under whatever is given here */
    savedSelection?: SelectionRequest;
};
/** One member's progress line and budget, as `room read --progress` shows it. */
export interface MemberProgressView {
    member: string;
    running: boolean;
    /** Marked running but no event for 3 minutes: the process running it is likely gone */
    stale: boolean;
    last?: ProgressEvent;
    lastWork?: ProgressEvent;
    caps: MemberCaps;
    usage: MemberUsage;
    /** The member's derived agent state (idle, working or waiting) with its reason, note and health */
    agentState?: AgentStateView;
}
export type AgentTurnFn = (req: {
    room: Room;
    member: RoomMember;
    prompt: string;
    firstTurn: boolean;
    systemInstruction: string;
    signal?: AbortSignal;
    onOutput?: (chunk: string) => void;
    /** The turn may register a way to write a steer into its live session. The injector answers true when the text was
     *  delivered to the running process as its next input; false (or no injector) makes the room cancel and restart. */
    registerSteer?: (inject: (text: string) => Promise<boolean> | boolean) => void;
    /** The member's parsed stream (tool calls, messages): the same events the drivers already produce */
    onEvent?: (event: ParsedProviderEvent) => void;
    /** The turn tells the engine which process it started; the engine then watches that process itself (R6) */
    onSpawn?: (proc: {
        pid: number;
        startMs: number;
        identity?: string;
    }) => void;
    /** This turn's own token (R4): the member, this room, post/invite/room:create. Also given to the child as CALLMESH_TOKEN. */
    token?: string;
}) => Promise<{
    text: string;
    sessionId?: string;
    status?: 'ok' | 'needs_auth' | 'error';
    error?: string;
}>;
export interface PostResult {
    message: RoomMessage;
    replies: RoomMessage[];
    hopsUsed: number;
    stoppedBy?: 'max_hops' | 'member_failed' | 'cancelled' | 'closed';
    /** true = this was a retry of an operation already accepted; nothing ran again */
    deduplicated?: boolean;
}
export interface RoomSteerResult {
    message: RoomMessage;
    /** injected = written into the running session; restarted = the turn was cancelled and restarted with the steer
     *  first; queued = no turn was running, the member reads it at the start of its next turn; pending = a turn is
     *  running but has not answered yet */
    outcome: 'injected' | 'restarted' | 'queued' | 'pending';
    outcomeMessage?: RoomMessage;
}
export declare const DEFAULT_MAX_HOPS = 6;
/** The most agent turns one post may trigger, whatever maxHops asks for. */
export declare const MAX_HOPS_CEILING = 50;
/** Who may write to a room without being a member of it, when neither the room nor the host names anyone: nobody.
 *  There is no login: a sender is a declared name, and a name that is neither a member nor a principal is refused.
 *  The host may supply its own list (`defaultPrincipals` on the manager); a room's own `principals` replace both. */
export declare const DEFAULT_PRINCIPALS: readonly string[];
/** Longest single message pasted into a prompt; the rest is cut with a note. */
export declare const PROMPT_MESSAGE_BYTES: number;
/** A room's fixed configuration, written once at create (genesis.json) and bound into the hash chain. */
export interface RoomGenesis {
    /** 3 = written before the rename (hash domain kept in the migration module), 4 = written since */
    v: 3 | 4;
    config: Record<string, unknown>;
}
/** Rooms chained by parentRoomId may go this deep, the root counting as 1 */
export declare const MAX_ROOM_DEPTH = 3;
/** The hash that chains one room message to the one before it. */
export declare function messageHash(prevHash: string, m: Partial<RoomMessage> & Pick<RoomMessage, 'seq' | 'timestamp' | 'from' | 'kind' | 'text'>): string;
/** What a member is allowed to be and do; any change to it must be visible in the ledger. */
export declare function membersDigest(members: RoomMember[]): string;
export { LockTicket, staleTicket } from './lock-ticket';
export interface RoomVerifyResult {
    ok: boolean;
    messages: number;
    /** Messages written before chaining existed (not covered by the chain) */
    unchained: number;
    headHash: string;
    brokenAtSeq?: number;
    reason?: string;
}
interface QueueItem {
    name: string;
    mentionSeq: number;
    mentionFrom: string;
    /** 'mention' = addressed with @; 'return' = the answers to questions this member asked other agents */
    reason?: 'mention' | 'return';
    /** Who triggered the turn in which this mention was written (used to tell an answer from a new question) */
    parentFrom?: string;
}
/**
 * Merges into `ours` (in place) what another writer saved to room.json since `base` was read. A field we did not
 * change takes the other writer's value. A member the other writer added is kept and one it removed stays removed;
 * the same holds for our own adds and removes. Read positions and usage counts only ever move forward.
 */
export declare function mergeRoom(ours: Room, base: Room, theirs: Room): void;
export declare class RoomManager {
    private readonly agentTurn;
    private readonly dir;
    private readonly secretsDir;
    private readonly onMessage?;
    private readonly rooms;
    private readonly messages;
    private readonly ledgerState;
    /** The last fence this process saw for each lock file */
    private readonly fences;
    private readonly onLockHold?;
    private readonly genesisCache;
    /** The stop switches of the turns running in each room, in this process */
    private readonly liveTurns;
    /** What was last read of each ledger, so a refresh reads only the bytes appended since (see readLedger) */
    private readonly ledgerCache;
    private readonly chains;
    /** room.json as this manager last read or wrote it: what a later save compares the file on disk against */
    private readonly bases;
    /** Rooms whose snapshot disagreed with the ledger at the last refresh, with what the snapshot claimed */
    private readonly drift;
    /** Called for every member before it is added; throw to refuse it (e.g. a talk-only member that cannot be held to it). */
    private memberGuard?;
    /** Called when a member's conversation is over (room closed, member removed) so its session can be shut. */
    private onMemberSessionEnd?;
    private resolveMember?;
    private selectionCatalog?;
    /** Rooms whose lock this process holds right now (only inside a short, synchronous ledger write). */
    private readonly holding;
    private readonly turnWaitMs;
    private readonly turnPollMs;
    private readonly makeSandbox;
    /** true = sandboxes are made by prepareMemberSandbox, so a failed create can take back the ones it made */
    private readonly defaultSandbox;
    private ticketCounter;
    private readonly onProgress?;
    private readonly supervisorAsk;
    private readonly heartbeatMs?;
    private readonly supervisorEveryMs?;
    private readonly progressByRoom;
    private readonly defaultPrincipals;
    private readonly deliveryLimit?;
    /** Agent operational state (agent-state.ts): limits, clock, the jobs that target members, and the event callback */
    private readonly agentCfg;
    private readonly agentNow;
    private readonly agentJobs?;
    private readonly agentRequestTtlMs?;
    private readonly cycleLimits;
    private readonly verifyProcess;
    /** Start-time checks of turn processes in flight, and when each turn was last checked (real time) */
    private readonly verifying;
    private readonly verifiedAt;
    private readonly onAgentEvent?;
    private readonly startTurnHost?;
    private readonly relaunchLimit;
    private readonly replaySafe?;
    /** What the coordinator pass under way has started and closed (returned by coordinateAgents) */
    private coordReport?;
    private lastStartedJob?;
    /** Set when a settle started a turn: the admission is itself a cause, settled once more */
    private startedInSettle;
    private readonly onSettleError?;
    private readonly settleFailureCounts;
    private readonly agentStores;
    /** Members of this process whose provider prompt has not yet been followed by a line of their own (room id:member) */
    private readonly openPrompts;
    /** The membership whose turn is running in this process, by room id:handle (so a late event cannot reach a newer admission) */
    private readonly activeTurns;
    private readonly stopAgentJob?;
    private kernelControl?;
    private readonly holdSource?;
    constructor(opts: {
        agentTurn: AgentTurnFn;
        stateDir?: string;
        kernelControl?: AdmissionStore;
        holdSource?: BeadsSource;
        /** Where member environment values are kept (default: next to the rooms, never inside room.json) */
        secretsDir?: string;
        onMessage?: (room: Room, message: RoomMessage) => void;
        memberGuard?: (member: RoomMember) => void;
        onMemberSessionEnd?: (room: Room, member: RoomMember) => void;
        /** Looks a member up in the saved names directory when it is added by name alone. */
        resolveMember?: (name: string) => NewMember | undefined;
        /** The remembered live model list of a connector whose reasoning levels come from it (codex), for resolving a member's level */
        selectionCatalog?: (provider: string) => ProviderModel[] | undefined;
        /** How long a write or a member's turn waits for its lock before reporting the room busy (default 30 minutes). */
        turnWaitMs?: number;
        turnPollMs?: number;
        /** Makes a member's sandbox folder (default: a git worktree or a copy under <cd>/.room/<member>/) */
        makeSandbox?: (cd: string, member: string) => {
            cwd: string;
            mode: 'worktree' | 'copy';
        };
        /** Receives every progress event of a running turn (the surfaces publish it on the hub channel room:<id>) */
        onProgress?: (room: Room, event: ProgressEvent) => void;
        /** The supervisor's model call; none = only the plain loop check runs */
        supervisorAsk?: SupervisorAsk;
        /** Builds the model call on the first turn that needs it (so a key file is read only when a room runs) */
        supervisorAskFactory?: () => SupervisorAsk | undefined;
        /** Silence before a heartbeat (default 30 s) */
        heartbeatMs?: number;
        /** Supervisor check interval per running member (default: the room's, else 2 minutes) */
        supervisorEveryMs?: number;
        /** Who may write to a room that names no principals of its own (default: nobody). Supplied by the host. */
        defaultPrincipals?: readonly string[];
        /** Told how long every hold of the room's ledger lock lasted (R6: a hold stays under 50 ms) */
        onLockHold?: (roomId: string, ms: number, label: string) => void;
        /** How a member's driver takes a turn (its deliveryLimit()); the packer holds every turn to it */
        deliveryLimit?: (member: RoomMember) => DeliveryLimit | undefined;
        /**
         * Agent operational state. `jobs` lists the jobs the host runs (a member's owed work is a job of kind room_turn that
         * targets it); `now` is the clock the state code reads; the limits default to 200 bytes, 180 s and 180 s.
         */
        agentState?: Partial<AgentStateConfig> & Partial<CycleLimits> & {
            jobs?: () => AgentJobSource[];
            stopJob?: (jobId: string) => Promise<unknown>;
            now?: () => number;
            /** A blocking request that nobody answers expires after this long (default: it does not expire) */
            requestTtlMs?: number;
            /** When a process started (ms since the epoch): checks that a turn's process number still belongs to the process that ran it */
            verifyProcess?: (pid: number) => Promise<number | undefined>;
            /**
             * Starts one turn for a member (the host's job starter, the same way a background post does): `seq` is the message the
             * turn answers. Without it the engine never starts a turn, and a blocking request waits for its recipient.
             */
            startTurn?: (room: Room, turn: {
                member: string;
                seq: number;
                from: string;
                reason: 'request' | 'followup' | 'recovery' | 'relaunch';
                label: string;
                key?: string;
            }) => {
                id: string;
            } | undefined;
            /**
             * Whether an interrupted turn may be started again. A member that runs without tools is always safe to repeat; for a
             * member with tools the engine asks this, and without a yes the turn is not relaunched and its effects are recorded as
             * unknown. `key` of a relaunch is a stable operation key: start the job under it as its idempotency key.
             */
            replaySafe?: (room: Room, member: RoomMember, turn: TurnRecord) => boolean;
            /** How many times an interrupted turn is started again (default 1) */
            relaunchLimit?: number;
            /** Told of each failed settle (the write that caused it still goes through); counted per room as well */
            onSettleError?: (room: Room, error: unknown) => void;
            /** Told of every agent.state_changed and wait_cycle event as it is appended */
            onEvent?: (room: Room, event: AgentStreamEvent) => void;
        };
    });
    /** Reads every room from disk. Another process may have written since. */
    private loadAll;
    /**
     * Reads a room's ledger. A ledger only grows, so after the first read only the bytes appended since are read and
     * parsed: the last bytes already read are compared first, and anything unexpected (the file shrank, an earlier
     * byte changed, a line that cannot be read) falls back to reading the whole file. `full` always reads it all.
     */
    private readLedger;
    /** Keeps what was read of a ledger: its size, its last complete line's end and the bytes just before it. */
    private remember;
    /** Reads room.json as text. Under the room lock (`strict`) a read that fails is tried again, then reported: a
     *  writer must never go on with an old view of the room. */
    private readSnapshot;
    /** Gives each member its environment values back from the secret store (room.json keeps only the keys). */
    private hydrate;
    /** Reloads one room and its messages from disk into the objects already handed out. The ledger is the authority:
     *  everything room.json says about the messages (last number, head hash, read positions, closed) is rebuilt from
     *  messages.jsonl. A snapshot that disagrees is corrected in memory here and on disk at the next locked write. */
    private refresh;
    /** Writes a snapshot that disagreed with the ledger back in line with it. The caller holds the room lock and has
     *  just refreshed. A snapshot that claimed more messages than the ledger holds is put on record first. */
    private reconcileHeld;
    /** On load: a snapshot that disagrees with its ledger is corrected now, if no writer holds the room. */
    private reconcileOnLoad;
    private secretsFile;
    private readSecrets;
    private writeSecrets;
    private lockPath;
    private queueDir;
    /**
     * Tries to take a lock. A ticket whose holder is gone, whose lease ran out, or whose pid was reused is taken over
     * at once with the next fence. Nothing outside this process is asked: identity is the pid, its start time and the
     * lease written in the ticket.
     */
    private tryTakeLock;
    /** Renews a ticket this process holds, so a long turn never looks abandoned. */
    private renewLock;
    private releaseLock;
    /** True when a live process holds this member's turn right now. */
    memberTurnRunning(roomId: string, member: string): boolean;
    /** Waits in line for a lock. Resolves with the function that gives it back. */
    private acquire;
    /**
     * Waits in line for a lock. With `critical`, runs it synchronously the instant the lock is taken and gives the
     * lock back before resolving, so no other code of this process can run while it is held (a synchronous waiter
     * such as withRoom can never spin on a lock this process took but has not used yet).
     */
    private waitForLock;
    /** Runs a short synchronous change under the room lock, on fresh state; one at a time in this process. */
    private locked;
    /** The synchronous form, for membership changes and close (their API is synchronous). */
    /** Runs fn under a named lock of the room other than the ledger lock (synchronous; waits a few seconds at most). */
    private withScope;
    private reportHold;
    private withRoom;
    private endSession;
    /** Recomputes the hash chain from disk. `ok` is false when any message was changed, removed or reordered, when the
     *  snapshot disagrees with the ledger, or when the members on record differ from the ones the ledger last saw. */
    verify(roomId: string): RoomVerifyResult;
    private roomDir;
    /** Writes room.json. Callers hold the room lock. The file is read again first: if another writer changed it since
     *  this manager last read it, that writer's changes are merged in rather than overwritten by an older view. */
    private saveRoom;
    private require;
    create(input: {
        name: string;
        topic?: string;
        cd?: string;
        maxHops?: number;
        members?: NewMember[];
        opstead?: unknown;
        /** true = every member works in the room's cd itself, as before sandboxes existed */
        sharedCwd?: boolean;
        parentRoomId?: string;
        maxCaps?: Partial<MemberCaps>;
        supervisor?: Room['supervisor'];
        replySchema?: ReplySchema;
        /** Names that may write to this room without being members; replaces the host's default principals */
        principals?: string[];
        createdBy?: string;
        ownerProof?: VerifiedOwnerProof;
        ownerProofBody?: Record<string, unknown>;
        grants?: unknown;
    }): Room;
    get(idOrName: string): Room | undefined;
    list(includeClosed?: boolean): Room[];
    close(roomId: string): Room;
    private pushMember;
    validateOpsteadMember(roomId: string, seat: unknown): void;
    addOpsteadMember(roomId: string, seat: unknown, operationId: string, expectedGeneration: number, seatDigest: string, requestDigest: string, operationKey: string, readiness: (room: Room, member: RoomMember) => unknown): Record<string, unknown>;
    membershipEvidence(roomId: string, operationId: string): Record<string, any> | undefined;
    addMember(roomId: string, member: NewMember): Room;
    removeMember(roomId: string, name: string): Room;
    private removeMemberLocked;
    read(roomId: string, opts?: {
        sinceSeq?: number;
        limit?: number;
        from?: number;
        to?: number;
        seq?: number;
    }): RoomMessage[];
    /**
     * Who a message addresses. Exact names only: "@name" wakes the member whose name is exactly that (any letter case),
     * and "@all" wakes every agent. The "@" must not follow a letter, digit or "_", and the name must be the whole
     * token: nothing is matched by prefix, by likeness, or by provider, model or designation.
     */
    resolveMentions(room: Room, text: string, from: string): string[];
    /** The room's own principals, else the host's default list. */
    private principalsOf;
    /** A room's genesis record, or undefined for a room made before genesis records existed. */
    private genesisOf;
    /**
     * The room as its ledger says it is: the genesis configuration, then every member join and leave, read position,
     * grant and close on the ledger, in order. room.json is a snapshot of exactly this.
     */
    replayRoom(id: string, messages: RoomMessage[]): Room | undefined;
    /** Every ledger message after `cursor`, oldest first: how a consumer that missed a publish catches up. */
    catchUp(roomId: string, cursor: number): RoomMessage[];
    /** The folder this manager keeps its rooms (and its signing key) in */
    get stateDir(): string;
    /** The operation DB is the execution fence; set by the Callmesh surface before jobs are registered. */
    setKernelControl(store: AdmissionStore): void;
    getKernelControl(): AdmissionStore | undefined;
    /**
     * Grants and revokes on the room's ledger (R4), as they stand at the ledger head: the latest word on each principal
     * wins. Read fresh from disk unless `fresh` is false (the caller has just refreshed).
     */
    authState(roomId: string, fresh?: boolean): {
        granted: Map<string, string[]>;
        revoked: Set<string>;
    };
    /** Lets a principal act in a room (chained system message meta.grant). */
    grant(roomId: string, principal: string, actions: string[]): RoomMessage;
    /** Stops a principal acting in a room (chained system message meta.revoke); every door refuses its next call. */
    revoke(roomId: string, principal: string): RoomMessage;
    /** The names that may write to this room: its members, and its principals (the host's default list unless the
     *  room names its own). */
    allowedSenders(roomId: string): string[];
    /** Refuses a sender the room does not know, and puts the refused attempt on record. Under the room lock. */
    private assertSender;
    /** Appends one message. Callers hold the room lock (locked/withRoom) or own the room alone (create). */
    private append;
    private appendLocked;
    private briefing;
    /** Direct messages (inbox, and steers that never reached a running turn) not yet delivered to this member. */
    pendingDirect(room: Room, member: RoomMember): RoomMessage[];
    /** The delivery limit of a member's driver; without one from the host, a stdin route on this platform. */
    limitFor(member: RoomMember): DeliveryLimit;
    /**
     * The turn a member is sent, packed into its envelope (envelope.ts): the briefing, the framing and the message that
     * addressed it are never cut; steers, then direct messages oldest first, then history newest first fill the rest.
     * A turn whose fixed part does not fit is refused (ok: false) before anything is spawned.
     */
    private buildPrompt;
    /** The post already recorded under this idempotency key, if any. Without a key nothing is ever a retry. */
    private findRetry;
    private maxCaps;
    /** A member's caps, filled in for members that joined before caps existed. */
    private capsOf;
    private progressFor;
    /** A supervisor for one turn, unless the room turned it off (CALLMESH_SUPERVISOR=off turns it off everywhere). */
    private supervisorFor;
    /** Sets one member's caps (`room add --caps`, or later). Values are held to the room's maximum. */
    setCaps(roomId: string, name: string, caps: Partial<MemberCaps>): Room;
    /** The latest progress line and the budget of each agent member, running ones first. */
    progress(roomId: string): MemberProgressView[];
    /** Where this room's files live (progress.json, messages.jsonl). */
    /** Where path and promote leases live, shared by every process that keeps rooms here. */
    private get leaseDir();
    /** A member's write claim in a room whose members share one folder: resolves once no other holder's claim on an
     *  overlapping path is live (R3, path-leases.ts). Posts and reads never take one. */
    claim(roomId: string, member: string, globs: string[], opts?: {
        waitMs?: number;
    }): Promise<PathLease>;
    /** Gives a path claim back by its id, from any process. */
    releaseClaim(roomId: string, claimId: string): boolean;
    /** Promotes work into the room folder's repository under the per-repository lease (R3, promote.ts), then records it
     *  on the ledger. Lease first, ledger lock after; the work runs outside the ledger lock. */
    promote(roomId: string, opts?: PromoteOptions): Promise<PromoteResult>;
    roomPath(roomId: string): string;
    updateOpsteadDirection(roomId: string, expectedRevision: number, changes: {
        goal?: string;
        topic?: string;
    }, guard?: <T>(fn: () => T) => T): Promise<RoomMetadata>;
    post(roomId: string, input: {
        from: string;
        text: string;
        ownerProof?: VerifiedOwnerProof;
        ownerProofBody?: Record<string, unknown>;
        actorInstance?: string;
        deliver?: boolean;
        /** The last message number the sender had read. The post is refused (stale_head) if the room has moved on. */
        expectSeq?: number;
        /** The idempotency key: a repeat with the same key returns the first receipt (same message, its replies so far);
         *  the same key with different text is refused (idempotency_conflict). Without a key a post always runs. */
        operationId?: string;
        /** Another name for operationId */
        idempotencyKey?: string;
        signal?: AbortSignal;
        onOutput?: (chunk: string) => void;
        /** The background job running this post, recorded with its progress */
        jobId?: string;
        /** The blocking request this post answers (see answerTarget) */
        answers?: string;
    }): Promise<PostResult>;
    private doPost;
    /**
     * Runs the turns a recorded post started for the given members, and their follow-ups: the body of one background
     * job per addressed member. A member that already answered this post is not run again (a retried job).
     */
    deliverFrom(roomId: string, postSeq: number, members: string[], opts?: {
        signal?: AbortSignal;
        onOutput?: (chunk: string) => void;
        jobId?: string;
    }): Promise<PostResult>;
    conclusionInvitation(roomId: string, participants: string[]): Promise<RoomMessage>;
    deliverFinal(roomId: string, postSeq: number, member: string, participant: string, key: string, opts?: {
        signal?: AbortSignal;
        onOutput?: (chunk: string) => void;
        jobId?: string;
        synthesis?: boolean;
    }): Promise<unknown>;
    /**
     * Runs a post's agent turns. Every addressed member starts at once, each in its own turn; a reply is appended as
     * soon as it lands, chained to whatever message is newest at that moment. A member never runs two turns at the same
     * time (its own lock), and the room lock is held only for the instant of each append.
     */
    private deliver;
    /**
     * One member's turn, as its own unit of work: takes the member's lock (never the room's), runs the agent, watches
     * the ledger for steers addressed to it while it runs, and commits the outcome in one short room-locked write.
     */
    runTurn(room: Room, item: QueueItem, rootSeq: number, input?: {
        signal?: AbortSignal;
        onOutput?: (chunk: string) => void;
        jobId?: string;
        final?: {
            participant: string;
            key: string;
            synthesis?: boolean;
        };
    }): Promise<{
        kind: 'reply' | 'pass' | 'error' | 'discarded' | 'skipped';
        message?: RoomMessage;
        stoppedBy?: PostResult['stoppedBy'];
    }>;
    private directTarget;
    /** The outcome already recorded for a steer, if any. */
    private steerOutcome;
    /** Records that a steer waits for the member's next turn, unless an outcome is already on record. Under the room lock. */
    private recordQueuedSteer;
    /**
     * Puts a message in a member's inbox without starting a turn; it is read at the start of the member's next turn.
     * With awaitsReply the sender also has a blocking request outstanding until the recipient answers, the request is
     * withdrawn or it expires; the recipient is then a member or a principal of the room (see agent-state.ts).
     */
    send(roomId: string, input: {
        from: string;
        to: string;
        text: string;
        awaitsReply?: boolean;
        answers?: string;
        fromMembershipId?: string;
        toMembershipId?: string;
        signal?: AbortSignal;
    }): Promise<RoomMessage>;
    private agentStore;
    /** Every membership the room has had: the current members, and each one that was removed (the ledger records each leaving). */
    private memberships;
    /** The membership a handle stood for at a ledger position. */
    private membershipAt;
    /** A membership by id, or by handle (the current one, else the latest one that was removed). */
    private resolveMembership;
    /**
     * The request a message answers, decided when the engine admits the message (and recorded on it as meta.answers).
     * `explicit` names one: it must be open and addressed to the author, or the message is refused (invalid_input). With none
     * named, a message from the party waited on that addresses the waiting member answers the single oldest open request
     * between the two. One message answers one request.
     */
    private answerTarget;
    /** The blocking request a turn was started for: the message that addressed the member is that request, and it is still open. */
    private requestStartedFor;
    private newMembershipId;
    /** How many times a handle has left this room: its next admission is generation one more. */
    private generationFor;
    /**
     * Gives every member that has no identity an id and a generation, once and durably (the room file is replaced whole, so
     * a stop in the middle leaves it as it was). Members that already have one keep it; running it again changes nothing.
     */
    private ensureMembershipIds;
    private migrateMembershipIds;
    /** A provider's input or permission prompt (the progress kind `waiting`) is a blocking request from the member. */
    private recordHostPrompt;
    /** Records a provider prompt for a membership. A membership that has been removed cannot write one: stale_membership. */
    recordAgentPrompt(roomId: string, input: {
        membershipId: string;
        text: string;
        at?: string;
        progressSeq?: number;
    }): void;
    /**
     * Ends a turn the room recorded. A turn that already ended (the removal of its member ended it) or that belongs to a
     * membership that is no longer current is refused: false, and nothing is written.
     */
    endAgentTurn(roomId: string, turnId: string, how?: 'ended' | 'interrupted'): boolean;
    /**
     * Withdraws a blocking request: its sender no longer waits on it. The request is a blocking message or a recorded
     * provider prompt. `by` (when given) must be the sender or a principal of the room; withdrawing twice changes nothing.
     */
    withdrawRequest(roomId: string, requestId: string, by?: string): {
        roomId: string;
        requestId: string;
        withdrawn: true;
        sender: string;
    };
    /**
     * The facts the derivation reads for one membership, gathered from the engine's own records: the host's job list, the
     * ledger (blocking requests and the answers to them), the prompt records and the runtime adapter's progress record.
     */
    private agentFacts;
    /**
     * Works out every membership's agent state from the records and, for each one whose state differs from its newest
     * transition on record, appends one agent.state_changed event. The records are the whole input: the state is the
     * same from any door and after a restart. One writer at a time per room, across processes. `also` names memberships
     * that were removed but are asked about.
     */
    private syncAgentStates;
    private turnBudgetSpent;
    private hasOwedWork;
    /**
     * Gives an agent member a turn for a message that needs one. With no running or queued turn, one is started now;
     * mid-turn, one follow-up is queued (it runs when the turn ends, if the message still needs it). A member whose budget
     * is spent, in a closed room, or that the host cannot start, is unavailable.
     */
    private routeTurn;
    /** The blocking requests still open that wait on a membership (oldest first). */
    private openRequestsTo;
    /** Closes a request for a cause of the engine's own, and says so in the coordinator report. */
    private engineClose;
    /** Whether an interrupted turn may be started again: the member runs without tools, or the host says it is safe to repeat. */
    private replayEligible;
    /** What an interrupted turn's end record says about its effects: unknown, unless it ran without tools or the host vouched for it. */
    private effectsUnknown;
    /**
     * Whether a listed job is the replacement a reservation made: a room_turn job of this room, for the member and the post the
     * interrupted turn was running. A job key is chosen by whoever starts the job, so the key alone proves nothing.
     */
    private jobIsReplacement;
    /**
     * The root turn and attempt ordinal a turn belongs to. Read only from reservation records the engine wrote: the one whose
     * key the turn's job carries and whose interrupted turn that job is a real replacement for. A key that merely looks like a
     * relaunch key, on a job no reservation accounts for, says nothing.
     */
    private lineageOf;
    private closeWaiters;
    /**
     * A turn recorded as interrupted that still had owed work is started again when both the budget and the eligibility allow.
     * Two steps, each durable: first the relaunch is reserved (root turn, attempt ordinal, the replacement stable key), then it is
     * dispatched under that key and the job is written down. A stop between the steps is finished by the next coordinator pass: it
     * finds the job by its key (and confirms it) or starts it again under the same key, so there is never a second replacement
     * and never an orphaned wait. The budget counts attempts of the root turn, not links between jobs. When the budget is spent, or
     * the turn is not safe to repeat, every request waiting on that member is closed with recipient_turn_interrupted.
     */
    private relaunchInterruptedTurns;
    /** Step two of a relaunch: confirm the replacement under its key, or start it (again) under that key; then write it down. */
    private dispatchRelaunch;
    /** Delivers what was queued mid-turn: one follow-up turn per recipient, only for messages that still need one. */
    private runFollowUps;
    /**
     * A turn the engine started (or carried a request in) that has ended without answering it: the request is closed with
     * recipient_did_not_answer, and the waiter is told through the recovery catalog. A turn that was interrupted by its process
     * is not this: the relaunch rule owns it. Nothing is left waiting with no turn pending anywhere.
     */
    private closeUnansweredDeliveries;
    /**
     * Whenever the engine closes a request for a recovery cause, the waiting member gets one message from the recovery
     * catalog (recorded facts only, marked engine-authored) and, if it is an agent, a turn to read it. The ledger itself says
     * whether a request was already told, so this is once however often and from wherever it is noticed.
     */
    private issueRecoveries;
    /** Delivers a blocking request to an agent recipient: a turn now, a follow-up if it is mid-turn, or a close if it cannot be given one. */
    private routeRequest;
    /**
     * Checks, without making any read wait, that a live process number still belongs to the process that ran the turn:
     * the start time must match the one recorded when the turn began. A mismatch means the number was handed to another
     * program, so the turn is closed as interrupted through a record (cause process_replaced) and the state is settled.
     * A turn recorded without a start time is not checked: the process number alone decides, as before.
     */
    private verifyTurnProcess;
    /** Resolves when every start-time check begun so far has finished (tests, and a clean stop). */
    pendingAgentVerifications(): Promise<void>;
    private emitAgentEvent;
    /**
     * Records any transition the records already show. Observation only: it never starts, queues or relaunches a turn, never
     * delivers a recovery turn and never closes a request for a dispatch cause. Never throws.
     */
    settleAgentStates(roomId: string): void;
    private failedSettle;
    /**
     * The coordinator: the one step that starts, queues and relaunches turns, delivers recovery notices and closes requests for
     * dispatch causes. It runs at the writes that create an obligation (a blocking request admitted, a turn ended or found
     * interrupted, a member removed, a death found, a withdrawal) and through room.reconcile, never from a read. Returns what it
     * started and closed. Never throws.
     */
    coordinateAgents(roomId: string): {
        roomId: string;
        started: Array<{
            member: string;
            seq: number;
            reason: string;
            jobId: string;
        }>;
        closed: Array<{
            requestId: string;
            cause: string;
        }>;
        recoveries: string[];
    };
    /** How many settles of this room failed in this process. */
    settleFailures(roomId: string): number;
    /** One membership's agent state: state, reason, note and health, from the engine's records. Takes the membership id or the handle. */
    agentState(roomId: string, key: string): AgentStateView;
    /** Every current member's agent state, in member order. */
    agentStates(roomId: string): AgentStateView[];
    /** Agent members that can take new work: their health is available (idle describes owed work, not availability). */
    availableAgents(roomId: string): string[];
    /** The room's agent event stream (agent.state_changed and wait_cycle), oldest first, after `sinceSeq`. */
    agentEvents(roomId: string, sinceSeq?: number): AgentStreamEvent[];
    /** A member's inbox: direct messages not yet delivered (all of them with includeDelivered). */
    inbox(roomId: string, memberName: string, opts?: {
        includeDelivered?: boolean;
    }): RoomMessage[];
    /**
     * Interrupts a member's running turn. The steer is recorded as a room message (kind "steer"); the process running
     * the turn sees it within one poll and either writes it into the live session or queues it for the next turn.
     */
    steer(roomId: string, input: {
        from: string;
        to: string;
        text: string;
        waitMs?: number;
        signal?: AbortSignal;
    }): Promise<RoomSteerResult>;
}
export declare function createOperatorAgentTurn(operator: ExternalCliOperator): AgentTurnFn;
//# sourceMappingURL=room-manager.d.ts.map