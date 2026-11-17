import { BeadsSource } from './opstead-beads';
import { CallmeshRouter } from '../router';
import { FeatureSurface, McpToolDefinition } from '../surface/feature-surface';
import { AdmissionStore } from '../ops/admission';
import { MemberProgressView, PostResult, Room, RoomManager } from './room-manager';
import { ProgressEvent } from './room-progress';
import { AgentStateView, AgentStreamEvent } from './agent-state';
import { OwnerProofPublicKey } from '../ops/provenance';
/** Publishes one progress event on the room's hub channel, in the fixed shape, under metadata.progress. */
export declare function publishRoomProgress(router: CallmeshRouter, room: Room, event: ProgressEvent): void;
/** Publishes one agent event (agent.state_changed or wait_cycle) on the room's hub channel, under metadata.agentEvent. */
export declare function publishAgentEvent(router: CallmeshRouter, room: Room, event: AgentStreamEvent): void;
/** Publishes a warning on the room's hub channel: the agent state record could not be settled. */
export declare function publishAgentWarning(router: CallmeshRouter, room: Room, error: unknown): void;
/** The block `room read --progress` prints under the transcript: each member's state, budget and latest line. */
export declare function renderProgress(views: MemberProgressView[]): string;
type StartJob = (kind: string, payload: unknown, label?: string) => {
    id: string;
};
/** The old background post job (one job ran the whole post). Kept for jobs recorded before 'room_turn' existed. */
export declare function roomPostJobExecutor(rooms: RoomManager, admissions?: AdmissionStore): (payload: {
    roomId: string;
    from: string;
    text: string;
    expectSeq?: number;
    deliver?: boolean;
    operationId?: string;
    controlGeneration?: number;
}, ctx: {
    signal: AbortSignal;
    onOutput: (c: string) => void;
    jobId?: string;
}) => Promise<PostResult>;
/** One addressed member's turn on a recorded post, and that turn's follow-ups: one background job per member. */
export declare function roomTurnJobExecutor(rooms: RoomManager, admissions?: AdmissionStore): (payload: {
    roomId: string;
    postSeq: number;
    member: string;
    from?: string;
    controlGeneration?: number;
    executionPolicy?: unknown;
}, ctx: {
    signal: AbortSignal;
    onOutput: (c: string) => void;
    jobId?: string;
}) => Promise<PostResult>;
export declare function roomFinalJobExecutor(rooms: RoomManager, admissions: AdmissionStore, onFinal?: (roomId: string) => void): (payload: {
    roomId: string;
    postSeq: number;
    member: string;
    participant: string;
    key: string;
    deadlineMs: number;
    executionPolicy: unknown;
    synthesis?: boolean;
}, ctx: {
    signal: AbortSignal;
    onOutput: (c: string) => void;
    jobId?: string;
}) => Promise<any>;
/** One member's agent state as text: the engine's reason first, then the agent's own note, labelled as such. */
export declare function renderAgentState(v: AgentStateView): string;
/** MCP tool name -> operation name. The tool's arguments are the operation's input as they are. */
export declare const MCP_OPS: Record<string, string>;
export declare const RETRY_KEY_DESCRIPTION = "Optional retry key. Send the same key again to repeat this exact request safely: the engine runs it once and returns the first result. A different request under the same key is refused. Look a key up with callmesh_room_operation.";
export declare const TOKEN_DESCRIPTION = "Optional access token for this room, when the host requires tokens. It is sign-in material: it is not part of the operation input and is never stored in the room.";
/**
 * The CLI door: each command's flags, and the input field each one fills. A flag not listed for the command is
 * refused (invalid_input). A value is never coerced: a number flag that is not a number, or a switch given a value,
 * reaches the operation as written and is refused there.
 */
export type FlagKind = 'string' | 'number' | 'switch' | 'list';
export type FlagRule = [field: string, kind: FlagKind, value?: unknown];
export declare const CLI_OPS: Record<string, {
    op: string;
    usage: string;
    flags: Record<string, FlagRule>;
    text?: [string, string];
}>;
/** How long room.claim waits for an overlapping claim when no waitMs is given. */
export declare const DEFAULT_CLAIM_WAIT_MS = 30000;
/** The name of the field that carries the access token beside an MCP tool's input. */
export declare const MCP_TOKEN_FIELD = "_token";
/** The name of the field that carries the retry key beside an MCP tool's input (CLI and HTTP have their own, see the guide). */
export declare const MCP_RETRY_KEY_FIELD = "operationKey";
/** The room tools as the tool list serves them: the definitions with the two envelope fields added. Needs no running engine. */
export declare function roomMcpTools(): McpToolDefinition[];
/**
 * The HTTP routes of each registry operation, as handleHttp serves them ({room} etc. are path segments). An operation with no
 * route is reachable on the other doors only. A test calls every route and checks that the handler recognises it.
 */
export declare const ROOM_HTTP_ROUTES: Record<string, string[]>;
/** The signed webhook routes (the webhook door): the body is signed with the engine's key. */
export declare const ROOM_WEBHOOK_ROUTES: Record<string, string[]>;
export declare function createRoomSurface(router: CallmeshRouter, opts?: {
    rooms?: RoomManager;
    admissions?: AdmissionStore;
    ownerProofPublicKeys?: Readonly<Record<string, OwnerProofPublicKey>>;
    beadsSource?: BeadsSource;
    stateDir?: string;
    startJob?: StartJob;
    stopJob?: (id: string) => Promise<{
        treeExit: 'observed_descendants_exit' | 'unknown';
        pid?: number;
    }>;
    /** Decides the sender name of a post: the channel's own name when it has one, else the caller's, else the saved operator name. */
    resolveSender?: (explicit?: string) => string;
    /** Who may write to a room that names no principals of its own (default: nobody) */
    defaultPrincipals?: readonly string[];
}): FeatureSurface & {
    rooms: RoomManager;
    kickConclusion: (roomId: string) => void;
};
export {};
//# sourceMappingURL=room-surface.d.ts.map