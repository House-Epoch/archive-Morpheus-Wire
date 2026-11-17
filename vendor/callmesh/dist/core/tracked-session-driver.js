"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.TrackedSessionDriver = void 0;
const turn_runner_1 = require("./turn-runner");
/**
 * Wraps a provider session driver with a unified `TurnRunner` so every caller (SDK, operator, rooms, jobs) shares
 * one turn execution path: stop-contract cancellation, progress events, mid-turn steering (`'injected'` on live pipes,
 * `'restarted'` on one-shot processes), outcome classification, and `commandSpec.env` redaction.
 */
class TrackedSessionDriver {
    inner;
    runner;
    constructor(inner, 
    /** Told about every stopped turn of this session, once per turn */
    onTurnStopped) {
        this.inner = inner;
        this.runner = new turn_runner_1.TurnRunner(inner, onTurnStopped);
    }
    get sessionId() {
        return this.inner.sessionId;
    }
    get provider() {
        return this.inner.provider;
    }
    get build() {
        return this.inner.build;
    }
    get supportsMidRunInput() {
        return this.runner.supportsMidRunInput;
    }
    get midRunInputReason() {
        return this.inner.midRunInputReason;
    }
    async prepareAdmission(preparedTurn) {
        await this.inner.prepareAdmission?.(preparedTurn);
    }
    getProviderSessionId() {
        return this.inner.getProviderSessionId();
    }
    getTurnCount() {
        return this.inner.getTurnCount();
    }
    hydrateState(providerSessionId, turnCount) {
        this.inner.hydrateState?.(providerSessionId, turnCount);
    }
    canHydrateState() {
        return typeof this.inner.hydrateState === 'function';
    }
    isClosed() {
        return this.inner.isClosed();
    }
    async close() {
        if (this.runner.isRunning()) {
            await this.runner.cancel({ reason: 'close', graceMs: 0 });
        }
        await this.inner.close();
    }
    isTurnRunning() {
        return this.runner.isRunning();
    }
    runManagedTurn(request) {
        return this.runner.run(request);
    }
    sendTurn(preparedTurn, input) {
        return this.runner.run({ preparedTurn, input });
    }
    writeMidRunInput(text) {
        if (!this.inner.writeMidRunInput)
            throw new Error('This session driver cannot take input mid-run');
        return this.inner.writeMidRunInput(text);
    }
    steer(text, options) {
        return this.runner.steer(text, options);
    }
    cancelTurn(options = {}) {
        return this.runner.cancel(options);
    }
}
exports.TrackedSessionDriver = TrackedSessionDriver;
//# sourceMappingURL=tracked-session-driver.js.map