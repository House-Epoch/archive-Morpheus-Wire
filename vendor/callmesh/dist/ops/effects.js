"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.EffectContext = void 0;
exports.runWithEffects = runWithEffects;
exports.effectStarted = effectStarted;
exports.referenceMessage = referenceMessage;
exports.referenceJob = referenceJob;
const async_hooks_1 = require("async_hooks");
class EffectContext {
    operationId;
    begun = false;
    closed = false;
    references = { messageIds: [], jobIds: [] };
    constructor(operationId) {
        this.operationId = operationId;
    }
    /** True once the operation said it is about to write. */
    get started() {
        return this.begun;
    }
    /** Call immediately before the first durable write. Idempotent. */
    effectStarted() {
        if (!this.closed)
            this.begun = true;
    }
    referenceMessage(id) {
        if (!this.closed && !this.references.messageIds.includes(id))
            this.references.messageIds.push(id);
    }
    referenceJob(id) {
        if (!this.closed && !this.references.jobIds.includes(id))
            this.references.jobIds.push(id);
    }
    /** The admission layer closes the context when the callback has returned: a late write marks nothing. */
    close() {
        this.closed = true;
    }
}
exports.EffectContext = EffectContext;
const scope = new async_hooks_1.AsyncLocalStorage();
function runWithEffects(ctx, fn) {
    return scope.run(ctx, fn);
}
/** Marks that the running admitted operation is about to write. */
function effectStarted() {
    scope.getStore()?.effectStarted();
}
function referenceMessage(id) {
    scope.getStore()?.referenceMessage(id);
}
function referenceJob(id) {
    scope.getStore()?.referenceJob(id);
}
//# sourceMappingURL=effects.js.map