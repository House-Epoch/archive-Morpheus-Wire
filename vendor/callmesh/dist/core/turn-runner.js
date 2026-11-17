"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.TurnRunner = void 0;
exports.sanitizeExecutionResult = sanitizeExecutionResult;
exports.runTurn = runTurn;
const outcome_1 = require("../process/outcome");
const stop_contract_1 = require("../process/stop-contract");
const room_progress_1 = require("../rooms/room-progress");
const inputs_1 = require("../surface/inputs");
const MAX_STEER_RESTARTS = 5;
/** Redacts raw environment values in `result.commandSpec` (`env` and any MCP server environment values in `args`). */
function sanitizeExecutionResult(result, build) {
    if (!result?.commandSpec)
        return result;
    const secrets = Object.values(build?.mcpServers ?? {})
        .flatMap((s) => Object.values(s.env ?? {}))
        .filter((v) => typeof v === 'string' && v.length >= 3);
    if (!result.commandSpec.env && secrets.length === 0)
        return result;
    const spec = (0, inputs_1.hideEnvValues)(result.commandSpec);
    const args = secrets.length
        ? spec.args.map((a) => secrets.reduce((text, v) => text.split(v).join('[hidden]').split(JSON.stringify(v).slice(1, -1)).join('[hidden]'), a))
        : spec.args;
    return {
        ...result,
        commandSpec: { ...spec, args },
    };
}
/**
 * Unified turn execution engine shared by the SDK session path (`router.openSession` + `session.send`) and the room
 * path (`RoomManager` -> `createRoomAgentTurn` -> `router.openSession` + `session.send`).
 *
 * Guarantees identical semantics across both paths:
 * - Stop contract cancellation and tree cleanup before settlement
 * - Live progress extraction (`{ seq, member, kind, text, at }`) with secret redaction
 * - Mid-turn steering is injected only when the driver supports it; other drivers report unsupported
 * - Outcome classification and `commandSpec.env` redaction
 */
class TurnRunner {
    driver;
    onTurnStopped;
    running = new Set();
    progressSeq = 0;
    constructor(driver, onTurnStopped) {
        this.driver = driver;
        this.onTurnStopped = onTurnStopped;
    }
    get build() {
        return this.driver.build;
    }
    get supportsMidRunInput() {
        return this.driver.supportsMidRunInput === true && typeof this.driver.writeMidRunInput === 'function';
    }
    isRunning() {
        return this.running.size > 0;
    }
    async run(request) {
        const { input } = request;
        let markTurnSettled;
        const activeTurn = {
            input,
            pendingSteers: [],
            appliedSteers: [],
            settled: new Promise((resolve) => {
                markTurnSettled = resolve;
            }),
            markSettled: () => markTurnSettled(),
            processEvents: [],
        };
        const outer = input.signal;
        const forwardOuterAbort = () => {
            const opts = outer?.reason instanceof stop_contract_1.StopRequested
                ? { reason: outer.reason.stopReason, graceMs: outer.reason.graceMs }
                : { reason: 'aborted' };
            this.requestCancel(activeTurn, opts);
        };
        if (outer?.aborted)
            forwardOuterAbort();
        else
            outer?.addEventListener('abort', forwardOuterAbort, { once: true });
        const extractor = new room_progress_1.ProgressExtractor();
        const member = request.memberName || this.driver.build.id || this.driver.provider;
        const secrets = Object.values(this.driver.build.env || {});
        const emitProgress = (kind, rawText) => {
            if (!input.onProgress)
                return;
            const clean = (0, room_progress_1.oneLine)((0, room_progress_1.redactSecrets)(String(rawText ?? ''), secrets));
            if (!clean)
                return;
            const ev = {
                seq: ++this.progressSeq,
                member,
                kind,
                text: clean,
                at: new Date().toISOString(),
            };
            try {
                input.onProgress(ev);
            }
            catch {
                // Progress listeners never break a turn
            }
        };
        const onEvent = (ev) => {
            input.onEvent?.(ev);
            if (input.onProgress) {
                for (const p of extractor.push(ev))
                    emitProgress(p.kind, p.text);
            }
        };
        let currentPrepared = request.preparedTurn;
        let currentInput = input;
        this.running.add(activeTurn);
        try {
            for (let attemptIdx = 0;; attemptIdx++) {
                if (activeTurn.cancelOptions) {
                    throw new stop_contract_1.StopRequested(activeTurn.cancelOptions);
                }
                let markAttemptSettled;
                const attempt = {
                    abort: new AbortController(),
                    settled: new Promise((resolve) => {
                        markAttemptSettled = resolve;
                    }),
                    markSettled: () => markAttemptSettled(),
                    processEvents: [],
                };
                (0, stop_contract_1.bindStopContext)(attempt.abort.signal, {
                    graceMs: this.driver.build.stopGraceMs,
                    onStopped: (event) => attempt.processEvents.push(event),
                });
                activeTurn.currentAttempt = attempt;
                if (activeTurn.cancelOptions) {
                    attempt.stopRequest = new stop_contract_1.StopRequested(activeTurn.cancelOptions);
                    attempt.abort.abort(attempt.stopRequest);
                }
                let rawResult;
                let thrown;
                try {
                    rawResult = await this.driver.sendTurn(currentPrepared, {
                        ...currentInput,
                        signal: attempt.abort.signal,
                        onEvent,
                    });
                }
                catch (err) {
                    thrown = err;
                }
                finally {
                    attempt.markSettled();
                }
                if (!activeTurn.cancelOptions && activeTurn.pendingSteers.length > 0 && attemptIdx < MAX_STEER_RESTARTS) {
                    const batch = activeTurn.pendingSteers.splice(0);
                    activeTurn.appliedSteers.push(...batch);
                    const steeredUserInput = `Steer (${activeTurn.appliedSteers.length}) - your previous turn was interrupted; follow this first:\n` +
                        `${activeTurn.appliedSteers.map((s) => `- ${s}`).join('\n')}\n\n` +
                        `${input.userInput}`;
                    currentPrepared = request.reprepare
                        ? request.reprepare(steeredUserInput)
                        : {
                            ...request.preparedTurn,
                            userInput: steeredUserInput,
                            userPromptWithMedia: steeredUserInput,
                            fullPromptEnvelope: steeredUserInput,
                        };
                    currentInput = { ...input, userInput: steeredUserInput };
                    continue;
                }
                activeTurn.processEvents.push(...attempt.processEvents);
                if (thrown !== undefined)
                    throw thrown;
                if (activeTurn.cancelOptions)
                    throw new stop_contract_1.StopRequested(activeTurn.cancelOptions);
                if (input.onProgress) {
                    for (const p of extractor.flushText())
                        emitProgress(p.kind, p.text);
                }
                return sanitizeExecutionResult((0, outcome_1.classifyOutcome)(rawResult), this.driver.build);
            }
        }
        finally {
            outer?.removeEventListener('abort', forwardOuterAbort);
            this.running.delete(activeTurn);
            this.reportStopped(activeTurn);
            activeTurn.markSettled();
        }
    }
    requestCancel(turn, options) {
        if (!turn.cancelOptions) {
            turn.cancelOptions = options;
        }
        turn.pendingSteers.length = 0;
        const attempt = turn.currentAttempt;
        if (attempt && !attempt.stopRequest) {
            attempt.stopRequest = new stop_contract_1.StopRequested(turn.cancelOptions);
            attempt.abort.abort(attempt.stopRequest);
        }
    }
    reportStopped(turn) {
        if (!turn.cancelOptions && turn.processEvents.length === 0)
            return;
        const fromProcess = (0, stop_contract_1.strongestStopped)(turn.processEvents);
        const reason = turn.cancelOptions?.reason || fromProcess?.reason || 'stop';
        const event = fromProcess
            ? { ...fromProcess, reason }
            : {
                reason,
                outcome: 'unreported',
                exited: false,
                exitCode: null,
                signal: null,
                graceMs: 0,
                durationMs: 0,
            };
        turn.stopped = event;
        for (const listener of [turn.input.onStopped, this.onTurnStopped]) {
            try {
                listener?.(event);
            }
            catch {
                // Listener errors must never alter turn settlement
            }
        }
    }
    async steer(text, options) {
        const active = Array.from(this.running)
            .reverse()
            .find((t) => !t.cancelOptions);
        if (!active)
            return { mode: 'idle' };
        if (this.supportsMidRunInput) {
            try {
                await this.driver.writeMidRunInput(text);
                return { mode: 'injected' };
            }
            catch (err) {
                if (!this.isRunning())
                    return { mode: 'idle' };
                return { mode: 'unsupported', reason: `Mid-run input failed: ${err.message}` };
            }
        }
        const reason = this.driver.midRunInputReason ||
            `The '${this.driver.provider}' session driver does not declare mid-run input support.`;
        if (options?.allowRestart === false) {
            return { mode: 'unsupported', reason };
        }
        return { mode: 'unsupported', reason: `${reason} Restarting could repeat an already delivered operation.` };
    }
    async cancel(options = {}) {
        const turns = Array.from(this.running);
        if (turns.length === 0)
            return { cancelled: false, stopped: [] };
        for (const turn of turns) {
            this.requestCancel(turn, { reason: 'cancel', ...options });
        }
        await Promise.all(turns.map((turn) => turn.settled));
        return {
            cancelled: true,
            stopped: turns.flatMap((turn) => (turn.stopped ? [turn.stopped] : [])),
        };
    }
}
exports.TurnRunner = TurnRunner;
async function runTurn(driver, request, onTurnStopped) {
    const runner = new TurnRunner(driver, onTurnStopped);
    return runner.run(request);
}
//# sourceMappingURL=turn-runner.js.map