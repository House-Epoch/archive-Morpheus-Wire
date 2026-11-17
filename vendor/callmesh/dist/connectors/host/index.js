"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ConnectorHost = void 0;
const windows_job_1 = require("../../process/windows-job");
/** Supervises only an explicit controller command; no job inputs or prompts are replayed. */
class ConnectorHost {
    options;
    stopping = false;
    running;
    active;
    wakeDelay;
    constructor(options) {
        this.options = options;
        if (!options.command.executable || !Number.isSafeInteger(options.maxRestarts) || options.maxRestarts < 0 ||
            !Number.isSafeInteger(options.backoffMs) || options.backoffMs < 0 || options.backoffMs > 60000 ||
            !Number.isSafeInteger(options.reconcileTimeoutMs ?? 15000) || (options.reconcileTimeoutMs ?? 15000) <= 0) {
            throw new Error('Invalid controller host configuration');
        }
    }
    emit(event) { try {
        this.options.onEvidence?.(event);
    }
    catch { /* observers cannot control supervision */ } }
    start() {
        if (!this.running)
            this.running = this.run();
        return this.running;
    }
    async stop() {
        this.stopping = true;
        this.wakeDelay?.();
        if (this.active)
            void this.active.cancel();
        return this.start();
    }
    async run() {
        let attempts = 0;
        let cleanup = 'not_started';
        const finish = (reason) => {
            this.emit({ type: 'stopped', reason });
            return { reason, attempts, cleanup };
        };
        while (!this.stopping) {
            let reconciled = false;
            let timer;
            try {
                reconciled = await Promise.race([
                    Promise.resolve().then(() => this.options.beforeStart(attempts)).then(() => true, () => false),
                    new Promise(resolve => {
                        timer = setTimeout(() => resolve(false), this.options.reconcileTimeoutMs ?? 15000);
                        this.wakeDelay = () => resolve(false);
                    }),
                ]);
            }
            finally {
                if (timer)
                    clearTimeout(timer);
                this.wakeDelay = undefined;
            }
            if (this.stopping)
                break;
            if (!reconciled)
                return finish('reconciliation_failed');
            if (this.stopping)
                break;
            this.emit({ type: 'starting', attempt: attempts });
            const command = this.options.command;
            const launched = await (0, windows_job_1.launchWindowsJob)(command.executable, command.args, { cwd: command.cwd, env: command.env, helperPath: command.helperPath });
            if (launched.status !== 'started') {
                cleanup = 'unknown';
                return finish(launched.status === 'unsupported' ? 'unsupported' : 'launch_unknown');
            }
            this.active = launched;
            attempts++;
            this.emit({ type: 'started', attempt: attempts, pid: launched.pid, executionId: launched.executionId });
            // Drain output without storing it. This API owns the host, not an interactive provider channel.
            launched.guardian.stdout.resume();
            launched.guardian.stderr.resume();
            launched.guardian.stdin.end();
            if (this.stopping)
                void launched.cancel();
            const observation = await launched.completion;
            this.active = undefined;
            cleanup = observation.status;
            this.emit({ type: 'cleanup', attempt: attempts, observation });
            if (observation.status !== 'empty')
                return finish('cleanup_unknown');
            if (this.stopping)
                break;
            if (attempts > this.options.maxRestarts)
                return finish('restart_budget_exhausted');
            this.emit({ type: 'restart_scheduled', attempt: attempts + 1, delayMs: this.options.backoffMs });
            await new Promise(resolve => {
                const timer = setTimeout(() => { this.wakeDelay = undefined; resolve(); }, this.options.backoffMs);
                this.wakeDelay = () => { clearTimeout(timer); this.wakeDelay = undefined; resolve(); };
            });
        }
        return finish('shutdown');
    }
}
exports.ConnectorHost = ConnectorHost;
//# sourceMappingURL=index.js.map