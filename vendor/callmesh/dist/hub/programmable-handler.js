"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ProgrammableHandler = void 0;
const conversation_1 = require("../surface/conversation");
const resolve_1 = require("../selection/resolve");
const registry_1 = require("../ops/registry");
const access_1 = require("../process/access");
/**
 * Programmable Handler for `callmesh`:
 * Acts as a programmable adapter, middleware pipeline, and command dispatcher that host
 * applications, Cloud MCP servers, and local plugins can program with custom actions,
 * hooks, and multi-provider workflows.
 */
class ProgrammableHandler {
    router;
    hub;
    actions = new Map();
    middlewares = [];
    beforeCallbacks = new Set();
    afterCallbacks = new Set();
    constructor(router, hub) {
        this.router = router;
        this.hub = hub;
    }
    /**
     * Registers a programmable action mapped either to a declarative `CallingBuild`
     * or a custom async function `(ctx) => ...`.
     */
    defineAction(spec) {
        if (spec.build) {
            this.router.registerBuild(spec.build);
        }
        this.actions.set(spec.name, spec);
        return this;
    }
    /**
     * Registers middleware that wraps every `dispatch()` call across SDK, HTTP, CLI, and MCP.
     */
    use(middleware) {
        this.middlewares.push(middleware);
        return this;
    }
    /**
     * Lifecycle hook fired before any programmable action or routed operation executes.
     */
    onBefore(fn) {
        this.beforeCallbacks.add(fn);
        return () => this.beforeCallbacks.delete(fn);
    }
    /**
     * Lifecycle hook fired after any programmable action or routed operation completes.
     */
    onAfter(fn) {
        this.afterCallbacks.add(fn);
        return () => this.afterCallbacks.delete(fn);
    }
    listActions() {
        return Array.from(this.actions.values()).map((a) => ({
            name: a.name,
            description: a.description,
            hasBuild: Boolean(a.build),
        }));
    }
    /**
     * Dispatches an action by name (or falls back to aregistered CallingBuild ID or direct provider call),
     * running all registered middlewares, before/after hooks, and publishing telemetry on the CommunicationHub.
     */
    async dispatch(action, payload) {
        const targetCd = payload.cd || payload.cwd;
        const conversationId = (0, conversation_1.pickIdSpelling)(payload.conversationId, payload.sessionId, 'conversationId', 'sessionId');
        const selection = (0, resolve_1.selectionFrom)(payload);
        if (conversationId && !(0, resolve_1.selectionIsEmpty)(selection)) {
            throw new registry_1.OperationError('invalid_input', 'a conversation keeps the model and level it was opened with; model, weight, family and effort cannot be given when dispatching into one');
        }
        // checked before any hook runs; a conversation that already exists keeps the access it was opened with
        const access = (0, access_1.accessFrom)(payload, 'dispatch');
        if (conversationId && Object.keys(access).length) {
            throw new registry_1.OperationError('invalid_input', 'a conversation keeps the access it was opened with; toolless, isolated, sandboxPolicy, confinement, autoGrantPermissions and mcpServers cannot be given when dispatching into one');
        }
        const ctx = {
            action,
            provider: payload.provider,
            conversationId,
            sessionId: conversationId,
            cd: targetCd,
            userInput: payload.userInput,
            systemInstruction: payload.systemInstruction,
            operationType: payload.operationType,
            operationInstructions: payload.operationInstructions,
            media: payload.media,
            metadata: payload.metadata,
            selection,
            access,
            router: this.router,
            hub: this.hub,
        };
        for (const beforeFn of this.beforeCallbacks) {
            await beforeFn(ctx);
        }
        const coreExec = async () => {
            const spec = this.actions.get(action);
            // 1. Custom programmable function handler
            if (spec?.handler) {
                return spec.handler(ctx);
            }
            // 2. Registered declarative build on the action
            if (spec?.build) {
                return this.executeBuildWithContext(spec.build, ctx);
            }
            // 3. Direct CallingBuild ID registered on router.builds
            if (this.router.builds.has(action)) {
                const build = this.router.builds.get(action);
                return this.executeBuildWithContext(build, ctx);
            }
            // 4. Ad-hoc provider execution using payload.provider (defaulting to 'claude')
            const provider = ctx.provider || 'claude';
            if (ctx.conversationId) {
                const session = this.router.getSession(ctx.conversationId);
                if (!session) {
                    throw new Error(`Conversation '${ctx.conversationId}' not found for action '${action}'.`);
                }
                if (ctx.cd) {
                    session.setCwd(ctx.cd);
                }
                return session.send({
                    userInput: ctx.userInput,
                    cd: ctx.cd,
                    media: ctx.media,
                });
            }
            return this.router.call((0, access_1.withAccess)({
                id: `dispatch-${action}`,
                provider,
                mode: 'single-call',
                cd: ctx.cd,
                systemInstruction: ctx.systemInstruction,
                operation: ctx.operationType || ctx.operationInstructions
                    ? {
                        operationType: ctx.operationType,
                        instructions: ctx.operationInstructions,
                    }
                    : undefined,
                autoGrantPermissions: true,
                selection: ctx.selection ?? {},
            }, (ctx.access ?? {})), {
                userInput: ctx.userInput,
                cd: ctx.cd,
                media: ctx.media,
            }, { cd: ctx.cd });
        };
        // Compose middleware chain
        let index = -1;
        const runPipeline = async (i) => {
            if (i <= index) {
                throw new Error('next() called multiple times in ProgrammableHandler middleware');
            }
            index = i;
            const fn = this.middlewares[i];
            if (!fn) {
                return coreExec();
            }
            return fn(ctx, () => runPipeline(i + 1));
        };
        const output = await runPipeline(0);
        for (const afterFn of this.afterCallbacks) {
            await afterFn(ctx, output);
        }
        const summaryText = typeof output === 'object' && output !== null && 'text' in output
            ? String(output.text)
            : typeof output === 'string'
                ? output
                : JSON.stringify(output);
        const hubEvent = this.hub.publish({
            channel: 'app-events',
            sender: `handler:${action}`,
            recipient: ctx.provider || 'app',
            type: 'app_command',
            text: summaryText,
            media: ctx.media,
            metadata: {
                action,
                cd: ctx.cd,
                sessionId: ctx.sessionId,
            },
        });
        return {
            action,
            hubEvent,
            output,
        };
    }
    async executeBuildWithContext(build, ctx) {
        const turnInput = {
            userInput: ctx.userInput,
            cd: ctx.cd,
            media: ctx.media,
        };
        build = await this.router.withCallSelection(build, ctx.selection);
        if (ctx.access && Object.keys(ctx.access).length)
            build = (0, access_1.withAccess)(build, ctx.access, 'dispatch');
        if (build.mode === 'conversational') {
            if (ctx.sessionId) {
                const existing = this.router.getSession(ctx.sessionId);
                if (existing) {
                    if (ctx.cd)
                        existing.setCwd(ctx.cd);
                    return existing.send(turnInput);
                }
            }
            const session = await this.router.openSession(build, { cd: ctx.cd });
            return session.send(turnInput);
        }
        return this.router.call(build, turnInput, { cd: ctx.cd });
    }
}
exports.ProgrammableHandler = ProgrammableHandler;
//# sourceMappingURL=programmable-handler.js.map