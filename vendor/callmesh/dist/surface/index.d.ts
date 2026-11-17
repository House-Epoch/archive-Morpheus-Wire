import type { CallmeshRouter } from '../router';
import type { FeatureSurface } from './feature-surface';
import { AgentTurnFn } from '../rooms/room-manager';
import { SupervisorRun } from '../rooms/supervisor-host';
import { PersistentSessionStore } from '../operators/session-store';
export * from './feature-surface';
/**
 * One room member's turn: the member keeps its own persisted conversational session, so it remembers the room
 * across posts and across processes. Cancellation and live output are passed through, so a room post running as a
 * background job can be cancelled and is seen as alive while its agents are producing output.
 */
export declare function createRoomAgentTurn(router: CallmeshRouter, store?: PersistentSessionStore): AgentTurnFn;
/**
 * One keyless, non-interactive, talk-only turn through a provider CLI the router already drives, in a throwaway
 * folder, for the room supervisor. The session is closed when the turn ends.
 */
export declare function createSupervisorRun(router: CallmeshRouter): SupervisorRun;
/** The host's default principals: CALLMESH_PRINCIPALS (comma separated) and the operator's saved name. */
export declare function hostPrincipals(names: {
    getSelf(): string | undefined;
}, env?: NodeJS.ProcessEnv): string[];
/**
 * Builds every feature surface for one router. The command, the HTTP bridge and the MCP server each call this once
 * and then serve whatever it returns.
 */
export declare function createFeatureSurfaces(router: CallmeshRouter): FeatureSurface[];
//# sourceMappingURL=index.d.ts.map