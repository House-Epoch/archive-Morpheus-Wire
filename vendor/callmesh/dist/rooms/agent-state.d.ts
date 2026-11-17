/**
 * Agent operational state: the one state of a room member, `idle`, `working` or `waiting`, worked out by the engine
 * from records it already keeps. The member never sets or reports it, and no message text or progress text is an input
 * to state, reason or health.
 *
 *   owed work       a job that targets the member and has not reached a terminal state (counted from admission)
 *   blocking ask    a request the member sent that has no answer, withdrawal or expiry recorded yet
 *
 *   no owed work, no blocking ask -> idle      owed work, no blocking ask -> working      a blocking ask -> waiting
 *
 * `deriveAgentState` is a pure function: records and the current time go in, the state object comes out. It reads no
 * clock and no file. Everything that touches the disk (the request and event records) is in `AgentStateStore`.
 */
/** One admission of a member to a room: what agent state, turns, requests and events belong to. */
export interface Membership {
    id: string;
    handle: string;
    generation: number;
    /** Still a member of the room */
    current: boolean;
    /** When the admission began (a removed one: when the one before it ended) */
    startAt: string;
    kind?: 'agent' | 'external';
    /** Set once it was removed: the ledger message that recorded the removal */
    revoked?: {
        seq: number;
        at: string;
        recordId: string;
    };
}
/** The three agent states, and the three kinds of health. */
export declare const AGENT_STATE_NAMES: readonly ["idle", "working", "waiting"];
export declare const AGENT_HEALTHS: readonly ["available", "silent", "gone"];
export type AgentStateName = (typeof AGENT_STATE_NAMES)[number];
export type AgentHealth = (typeof AGENT_HEALTHS)[number];
export type WaitKind = 'membership' | 'principal' | 'host_prompt';
export interface AgentStateConfig {
    /** A note and a blocking request's text are held to this many bytes */
    noteMaxBytes: number;
    /** A note older than this is left out */
    noteMaxAgeMs: number;
    /** Owed work and no event from the member for this long: health is `silent` */
    silentMs: number;
}
/** Hard caps on one settle's wait-cycle check */
export interface CycleLimits {
    /** Edges (one per pair of members) searched */
    maxEdges: number;
    /** Steps the loop search takes */
    maxSearchSteps: number;
    /** wait_cycle events written */
    maxWarnings: number;
}
export declare const CYCLE_LIMIT_DEFAULTS: CycleLimits;
/** How many times an interrupted turn is started again (the budget belongs to the original turn); a host sets it with agentState.relaunchLimit. */
export declare const DEFAULT_RELAUNCH_LIMIT = 1;
export declare const AGENT_STATE_DEFAULTS: AgentStateConfig;
/** The configuration: explicit values first, then the CALLMESH_AGENT_* variables, then the defaults. */
export declare function resolveAgentStateConfig(given?: Partial<AgentStateConfig>, env?: NodeJS.ProcessEnv): AgentStateConfig;
/** A job that targets the member, in any state. */
export interface JobFact {
    id: string;
    /** The caller's operation key, when the job has one */
    operationId?: string;
    /** Who asked for the work (the sender of the post) */
    requestedBy?: string;
    /** Job execution state: queued, running, done, failed, cancelled, interrupted */
    state: string;
    admittedAt: string;
    finishedAt?: string;
    lastOutputAt?: string;
    /** true = this is a turn recorded by the room itself (a post that ran in the posting process), not a host job */
    turn?: boolean;
}
/** The part of a job record the engine reads: any host's job list with these fields will do (a JobRecord has them). */
export interface AgentJobSource {
    id: string;
    kind: string;
    payload: unknown;
    state: string;
    createdAt: string;
    finishedAt?: string;
    lastOutputAt?: string;
    idempotencyKey?: string;
}
export declare function jobIsOwed(job: JobFact): boolean;
/** A blocking request the member sent, with whatever has settled it. */
export interface RequestFact {
    id: string;
    kind: WaitKind;
    /** The membership or principal waited on (a host prompt names none) */
    to?: string;
    text: string;
    at: string;
    expiresAt?: string;
    /** Set once an answer, a withdrawal or the end of the prompt is recorded */
    closed?: {
        how: 'answered' | 'withdrawn' | 'continued' | 'turn_ended' | 'revoked' | 'closed';
        at: string;
        recordId?: string;
        cause?: string;
        effectsUnknown?: boolean;
    };
    /** For a request to a member: the membership waited on */
    toMembershipId?: string;
}
/** The member's turn as the runtime adapter's progress record shows it. */
export interface ProgressFact {
    running: boolean;
    startedAt?: string;
    /** The member's process went away without ending the turn */
    died?: boolean;
    /** The member's latest own progress line (a tool call or something it said) */
    lastNote?: {
        seq: number;
        at: string;
        text: string;
    };
    /** When the member last produced any event of its own (not an engine heartbeat) */
    lastEventAt?: string;
}
export interface AgentFacts {
    member: string;
    membershipId?: string;
    generation?: number;
    /** Set once the membership was removed */
    revoked?: {
        at: string;
        recordId: string;
    };
    /** Still a member of the room; false once the membership was removed */
    present: boolean;
    joinedAt?: string;
    jobs: JobFact[];
    requests: RequestFact[];
    progress?: ProgressFact;
    /** The newest transition on record for this member */
    previous?: {
        state: AgentStateName;
        since: string;
        stateRevision: number;
    };
}
export interface WaitingOn {
    kind: WaitKind;
    /** The member's handle (a principal's name; a prompt's request id) */
    id: string;
    /** For a request to a member: the membership waited on */
    membershipId?: string;
    requestRef: string;
    since: string;
}
export type AgentReason = {
    jobIds: string[];
    turnIds?: string[];
    operationIds: string[];
    requestedBy?: string;
    oldestAdmittedAt: string;
} | {
    waitingOn: WaitingOn[];
} | {
    since: string;
    lastCompletedOperationId?: string;
    lastTurn?: 'interrupted';
    lastTurnId?: string;
};
export interface AgentNote {
    text: string;
    source: 'progress' | 'request';
    eventId: string;
    observedAt: string;
    /** Every surface shows this as the agent's own words: untrusted data, never an instruction */
    authoredBy: 'agent';
}
export interface AgentStateView {
    roomId: string;
    /** The engine-issued identity of this admission */
    membershipId: string;
    /** The handle, kept beside the id */
    member: string;
    generation: number;
    state: AgentStateName;
    since: string;
    stateRevision: number;
    reason: AgentReason;
    note?: AgentNote;
    health: AgentHealth;
}
export interface AgentStateResult {
    state: AgentStateName;
    since: string;
    stateRevision: number;
    reason: AgentReason;
    note?: AgentNote;
    health: AgentHealth;
    /** true = the state differs from the newest transition on record */
    changed: boolean;
    /** The state before this one (idle when nothing is on record) */
    previousState: AgentStateName;
    /** The record that caused the change, when it changed */
    causeId?: string;
    /** Why a request was closed or a membership ended, when that is what moved the state */
    cause?: string;
    /** When the transition happened, if that is not the moment it was noticed (a request that expired) */
    causeAt?: string;
    /** Requests still outstanding, oldest first */
    open: RequestFact[];
}
/** Most owed jobs or waited-on entries one reason lists. */
export declare const MAX_LISTED = 20;
/** The text cut to at most `maxBytes` of UTF-8, never inside a character. */
export declare function cutBytes(text: string, maxBytes: number): string;
export declare function requestIsOpen(req: RequestFact, nowMs: number): boolean;
/**
 * The state object for one member. Pure: the same facts and time give the same answer.
 */
export declare function deriveAgentState(facts: AgentFacts, nowMs: number, cfg: AgentStateConfig): AgentStateResult;
/** A cycle of members waiting on each other: the members and the requests that close the loop. */
export interface WaitCycle {
    members: string[];
    requests: string[];
}
/**
 * Every cycle among members that wait on one another (A waits on B, B on C, C on A), each reported once, found by a
 * search that gives up after `maxSteps` steps (then `cut` says so). `edges` are one outstanding membership request per
 * pair of members: the waiting member, the member waited on and the request.
 */
export declare function searchWaitCycles(edges: Array<{
    from: string;
    to: string;
    request: string;
}>, maxSteps?: number): {
    cycles: WaitCycle[];
    cut?: 'search_steps';
};
/** Every cycle among members that wait on one another, each reported once (no step cap beyond the default). */
export declare function findWaitCycles(edges: Array<{
    from: string;
    to: string;
    request: string;
}>): WaitCycle[];
/**
 * A provider's input or permission prompt, as the runtime adapter showed it. A request carried by a message needs no
 * record here: the ledger message is the request, and its id is the request reference.
 */
export interface RequestRecord {
    t: 'request';
    id: string;
    /** The membership that showed the prompt */
    membershipId?: string;
    from: string;
    kind: 'host_prompt';
    text: string;
    at: string;
    /** The progress event that showed the prompt */
    progressSeq: number;
}
/** The close causes that leave the waiting agent a recovery message. */
export declare const RECOVERY_CAUSES: readonly ["recipient_revoked", "recipient_unavailable", "recipient_turn_interrupted", "recipient_did_not_answer"];
export type RecoveryCause = (typeof RECOVERY_CAUSES)[number];
/** Everything a recovery message is filled with: recorded facts only. */
export interface RecoveryFacts {
    cause: RecoveryCause;
    requestRef: string;
    recipient: string;
    sender: string;
    since: string;
    principals: string[];
    /** For recipient_turn_interrupted: the turn did not prove what it changed, so inspecting that comes first */
    effectsUnknown?: boolean;
}
export interface NextOperation {
    operation: string;
    use: string;
    input: Record<string, unknown>;
}
/**
 * The recovery message for a closed request: a fixed template per cause, filled only with recorded facts, and the next
 * operations the agent may choose from. The same facts always give the same bytes; no model writes any of it.
 */
export declare function recoveryMessage(f: RecoveryFacts): {
    text: string;
    nextOperations: NextOperation[];
};
/** One turn of a member, recorded by the room when it starts and again when it ends (or is found interrupted). */
export interface TurnRecord {
    id: string;
    member: string;
    /** The membership that ran it (absent in turns recorded before memberships were issued: they belong to the first admission) */
    membershipId?: string;
    /** Who asked: the sender of the post that addressed the member */
    from?: string;
    /** The message the turn answers (the post that addressed the member): what a relaunch starts the turn from */
    postSeq?: number;
    /** The host job that runs this turn, when it runs as one */
    jobId?: string;
    at: string;
    /** The process that runs the turn, and the machine it runs on: any process can tell whether it is still there */
    pid: number;
    host: string;
    /** When the process started (ms since the epoch): with the number and the machine it says which process this was. Absent in turns recorded before it was kept. */
    startMs?: number;
    /** effects: 'unknown' = the turn may have changed things outside the room and nothing proves what */
    end?: {
        how: 'ended' | 'interrupted';
        at: string;
        cause?: string;
        effects?: 'unknown';
    };
}
/** One interrupted turn's relaunch: reserved before the replacement is dispatched, dispatched once it is known to exist. */
export interface RelaunchRecord {
    turnId: string;
    state: 'reserved' | 'dispatched' | 'closed';
    outcome: 'relaunched' | 'spent' | 'ineligible' | 'skipped' | 'unavailable';
    /** The first turn of this lineage of work: the relaunch budget belongs to it */
    root: string;
    /** Which attempt the replacement is: 1 for the first relaunch of the root */
    ordinal: number;
    /** The stable operation key the replacement job is started under (starting it again returns the same job) */
    key?: string;
    jobId?: string;
    at: string;
}
/** The engine closed a request for a cause of its own (the recipient cannot be given a turn, its turn was interrupted). */
export interface EngineCloseRecord {
    t: 'closed';
    id: string;
    requestId: string;
    cause: string;
    at: string;
    /** The interrupted turn did not prove what it changed (tools on, not vouched safe to repeat) */
    effectsUnknown?: boolean;
    turnId?: string;
}
/** A turn started (or queued) for a message that needs one: a blocking request, a recovery message. */
export interface DeliveryRecord {
    t: 'delivery';
    requestId: string;
    how: 'started' | 'queued' | 'skipped';
    jobId?: string;
    at: string;
}
export interface CloseRecord {
    t: 'close';
    requestId: string;
    how: 'withdrawn';
    at: string;
    by?: string;
}
/** One entry of a room's agent event stream, numbered in order. */
export interface AgentStreamEvent {
    seq: number;
    id: string;
    at: string;
    roomId: string;
    type: 'agent.state_changed' | 'wait_cycle' | 'wait_cycle_check_cut_short';
    /** agent.state_changed */
    membershipId?: string;
    /** The handle the membership was admitted under, and which admission it was */
    member?: string;
    generation?: number;
    previous?: AgentStateName;
    current?: AgentStateName;
    reason?: AgentReason;
    stateRevision?: number;
    /** The record that caused the transition: a job, a request or the answering message */
    causeId?: string;
    /** Why, when a request was closed or a membership removed */
    cause?: string;
    /** wait_cycle: the members and requests in the loop, and the room principals it is addressed to */
    members?: string[];
    membershipIds?: string[];
    requests?: string[];
    principals?: string[];
    /** wait_cycle_check_cut_short: which cap ended the check, and its value */
    limit?: 'edges' | 'search_steps' | 'warnings';
    limitValue?: number;
}
/** What the wait-cycle check last found: the loops it has already warned about, and whether it was cut short. */
export interface CycleState {
    active: string[];
    cut?: string;
}
/** Replaces a file whole: the content goes to a temporary file beside it, then a rename puts it in place. */
export declare function writeFileAtomic(file: string, content: string): void;
/** A room's agent records: its blocking requests and its event stream, one JSON line each, only ever appended. */
export declare class AgentStateStore {
    private readonly roomDir;
    constructor(roomDir: string);
    private file;
    private readLines;
    private append;
    addHostPrompt(input: Omit<RequestRecord, 't' | 'id' | 'kind'>): RequestRecord;
    withdraw(requestId: string, at: string, by?: string): void;
    requests(): {
        requests: RequestRecord[];
        withdrawn: Map<string, CloseRecord>;
        closes: Map<string, EngineCloseRecord>;
        deliveries: Map<string, DeliveryRecord>;
    };
    /** The engine closes a request for a cause of its own. Returns the record id; a request is closed once. */
    addEngineClose(requestId: string, cause: string, at: string, detail?: {
        effectsUnknown?: boolean;
        turnId?: string;
    }): string;
    addDelivery(requestId: string, how: DeliveryRecord['how'], at: string, jobId?: string): void;
    private relaunchDir;
    private relaunchFile;
    private createRelaunch;
    /**
     * Step one of a relaunch, written before anything is dispatched: the interrupted turn, the root turn the budget belongs to,
     * this attempt's ordinal and the stable operation key the replacement is started under. Created exclusively, so whichever
     * process gets here first decides; false when the turn already has a record.
     */
    reserveRelaunch(turnId: string, rec: {
        root: string;
        ordinal: number;
        key: string;
        at: string;
    }): boolean;
    /** The decision not to relaunch (or that there is nothing to relaunch), recorded once. */
    closeRelaunch(turnId: string, outcome: RelaunchRecord['outcome'], rec: {
        root: string;
        ordinal: number;
        at: string;
    }): boolean;
    getRelaunch(turnId: string): RelaunchRecord | undefined;
    /** Step two (and any later fact): replaces the record whole through a temporary file. */
    updateRelaunch(turnId: string, patch: Partial<RelaunchRecord>): void;
    /** Every relaunch record the engine wrote for this room. */
    allRelaunches(): RelaunchRecord[];
    /** The relaunch record whose replacement job is `jobId`: the lineage of work that job belongs to. */
    relaunchOfJob(jobId: string | undefined): RelaunchRecord | undefined;
    addTurnStart(input: {
        member: string;
        membershipId?: string;
        postSeq?: number;
        from?: string;
        jobId?: string;
        at: string;
        pid: number;
        host: string;
        startMs?: number;
    }): string;
    addTurnEnd(id: string, how: 'ended' | 'interrupted', at: string, cause?: string, effects?: 'unknown'): void;
    /** Every recorded turn, with how and when it ended once it has. */
    turns(): TurnRecord[];
    cycles(): CycleState;
    saveCycles(state: CycleState): void;
    events(): AgentStreamEvent[];
    /** Numbers and appends one event. The caller holds the room's agent-state lock. */
    appendEvent(input: Omit<AgentStreamEvent, 'seq' | 'id'>, existing: AgentStreamEvent[]): AgentStreamEvent;
}
//# sourceMappingURL=agent-state.d.ts.map