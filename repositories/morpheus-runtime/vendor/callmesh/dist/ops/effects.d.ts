/**
 * Effect marking (F2). An admitted operation tells the admission layer the moment it is about to change something that
 * lasts: a ledger line, a member list, a claim, a started job. Until it does, a failure is a refusal and the operation
 * key is released. After it, a failure leaves an unknown outcome and the key is kept.
 *
 * The callback receives its context (`ctx.effectStarted()`). Code deeper in the engine, which has no context in hand,
 * marks the same context through `effectStarted()` here: the context travels with the running operation. Outside an
 * admitted operation both are no-ops.
 */
export interface EffectReferences {
    messageIds: string[];
    jobIds: string[];
}
export declare class EffectContext {
    readonly operationId?: string | undefined;
    private begun;
    private closed;
    readonly references: EffectReferences;
    constructor(operationId?: string | undefined);
    /** True once the operation said it is about to write. */
    get started(): boolean;
    /** Call immediately before the first durable write. Idempotent. */
    effectStarted(): void;
    referenceMessage(id: string): void;
    referenceJob(id: string): void;
    /** The admission layer closes the context when the callback has returned: a late write marks nothing. */
    close(): void;
}
export declare function runWithEffects<T>(ctx: EffectContext, fn: () => Promise<T>): Promise<T>;
/** Marks that the running admitted operation is about to write. */
export declare function effectStarted(): void;
export declare function referenceMessage(id: string): void;
export declare function referenceJob(id: string): void;
//# sourceMappingURL=effects.d.ts.map