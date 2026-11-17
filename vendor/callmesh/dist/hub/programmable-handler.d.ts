import { CallmeshRouter } from '../router';
import { CallingBuild, ProviderId } from '../types/interaction';
import { CommunicationHub, HubMessage } from './communication-hub';
import { SelectionRequest } from '../selection/resolve';
import { AccessFields } from '../process/access';
export interface HandlerActionContext {
    action: string;
    provider?: ProviderId;
    /** The conversation the action runs in, when one is named */
    conversationId?: string;
    /** The old name of conversationId, still filled in */
    sessionId?: string;
    cd?: string;
    userInput: string;
    systemInstruction?: string;
    operationType?: string;
    operationInstructions?: string;
    media?: string[];
    metadata?: Record<string, unknown>;
    /** Model and effort the caller asked for, in the owner's words */
    selection?: SelectionRequest;
    /** The access controls the caller named (none = the build's own, or the default) */
    access?: Partial<AccessFields>;
    router: CallmeshRouter;
    hub: CommunicationHub;
}
export type ProgrammableActionFn = (ctx: HandlerActionContext) => Promise<unknown>;
export type HandlerMiddlewareFn = (ctx: HandlerActionContext, next: () => Promise<unknown>) => Promise<unknown>;
export interface RegisteredActionSpec {
    name: string;
    description?: string;
    /** Declarative CallingBuild to execute when this action is invoked */
    build?: CallingBuild;
    /** Or custom programmable callback that can orchestrate one or more CLI providers */
    handler?: ProgrammableActionFn;
}
/**
 * Programmable Handler for `callmesh`:
 * Acts as a programmable adapter, middleware pipeline, and command dispatcher that host
 * applications, Cloud MCP servers, and local plugins can program with custom actions,
 * hooks, and multi-provider workflows.
 */
export declare class ProgrammableHandler {
    readonly router: CallmeshRouter;
    readonly hub: CommunicationHub;
    private readonly actions;
    private readonly middlewares;
    private readonly beforeCallbacks;
    private readonly afterCallbacks;
    constructor(router: CallmeshRouter, hub: CommunicationHub);
    /**
     * Registers a programmable action mapped either to a declarative `CallingBuild`
     * or a custom async function `(ctx) => ...`.
     */
    defineAction(spec: RegisteredActionSpec): this;
    /**
     * Registers middleware that wraps every `dispatch()` call across SDK, HTTP, CLI, and MCP.
     */
    use(middleware: HandlerMiddlewareFn): this;
    /**
     * Lifecycle hook fired before any programmable action or routed operation executes.
     */
    onBefore(fn: (ctx: HandlerActionContext) => void | Promise<void>): () => void;
    /**
     * Lifecycle hook fired after any programmable action or routed operation completes.
     */
    onAfter(fn: (ctx: HandlerActionContext, result: unknown) => void | Promise<void>): () => void;
    listActions(): Array<{
        name: string;
        description?: string;
        hasBuild: boolean;
    }>;
    /**
     * Dispatches an action by name (or falls back to aregistered CallingBuild ID or direct provider call),
     * running all registered middlewares, before/after hooks, and publishing telemetry on the CommunicationHub.
     */
    dispatch(action: string, payload: {
        userInput: string;
        provider?: ProviderId;
        conversationId?: string;
        /** The old name of conversationId, still accepted */
        sessionId?: string;
        cd?: string;
        cwd?: string;
        systemInstruction?: string;
        operationType?: string;
        operationInstructions?: string;
        media?: string[];
        metadata?: Record<string, unknown>;
        model?: string;
        family?: string;
        weight?: string;
        effort?: string;
        nativeEffort?: string;
    } & Partial<AccessFields>): Promise<{
        action: string;
        hubEvent: HubMessage;
        output: unknown;
    }>;
    private executeBuildWithContext;
}
//# sourceMappingURL=programmable-handler.d.ts.map