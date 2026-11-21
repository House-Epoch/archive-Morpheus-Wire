"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.launchWindowsJob = launchWindowsJob;
const node_child_process_1 = require("node:child_process");
const node_crypto_1 = require("node:crypto");
const node_net_1 = require("node:net");
const node_path_1 = require("node:path");
const node_readline_1 = require("node:readline");
const contained_context_1 = require("./contained-context");
/** The helper owns the only job handle. Persist received observations in the caller's existing store. */
async function launchWindowsJob(command, args, options = {}) {
    const executionId = (0, node_crypto_1.randomUUID)();
    const beforeSpawn = (0, contained_context_1.currentContainedExecution)()?.beforeSpawn;
    if (process.platform !== 'win32')
        return { status: 'unsupported', executionId };
    const pipeName = `callmesh-job-${(0, node_crypto_1.randomUUID)()}`;
    const secret = (0, node_crypto_1.randomBytes)(32).toString('hex');
    const helperPath = options.helperPath ?? (0, node_path_1.join)(__dirname, 'windows-job-helper.ps1');
    const server = (0, node_net_1.createServer)();
    try {
        await new Promise((resolve, reject) => { server.once('error', reject); server.listen(`\\\\.\\pipe\\${pipeName}`, resolve); });
    }
    catch {
        return { status: 'unknown', executionId };
    }
    let guardian;
    try {
        guardian = (0, node_child_process_1.spawn)('powershell.exe', ['-NoProfile', '-NonInteractive', '-File', helperPath, '-Pipe', pipeName], { cwd: options.cwd, env: options.env, windowsHide: true, stdio: 'pipe' });
    }
    catch {
        server.close();
        return { status: 'unknown', executionId };
    }
    return await new Promise((resolve) => {
        let socket;
        let launched = false;
        let finished = false;
        let resolveCompletion;
        const completion = new Promise(r => { resolveCompletion = r; });
        const unknown = () => ({ status: 'unknown', executionId, coverage: 'windows-job' });
        const finish = (observation) => { if (finished)
            return; finished = true; clearTimeout(timer); server.close(); socket?.destroy(); if (launched)
            resolveCompletion(observation);
        else
            resolve({ status: 'unknown', executionId }); };
        const timer = setTimeout(() => { guardian.kill(); finish(unknown()); }, 30000);
        guardian.once('error', () => finish(unknown()));
        guardian.once('close', () => finish(unknown()));
        guardian.stdin.write(secret + '\n');
        server.on('connection', client => {
            if (socket) {
                client.destroy();
                return;
            }
            const lines = (0, node_readline_1.createInterface)({ input: client });
            let authenticated = false;
            client.on('error', () => { if (authenticated)
                finish(unknown()); });
            client.once('close', () => { if (authenticated)
                finish(unknown()); });
            lines.on('line', line => {
                if (!authenticated) {
                    const candidate = Buffer.from(line, 'utf8');
                    const expected = Buffer.from(secret, 'utf8');
                    if (socket || candidate.length !== expected.length || !(0, node_crypto_1.timingSafeEqual)(candidate, expected)) {
                        client.destroy();
                        return;
                    }
                    authenticated = true;
                    socket = client;
                    server.close();
                    try {
                        beforeSpawn?.();
                    }
                    catch {
                        authenticated = false;
                        client.destroy();
                        guardian.kill();
                        return;
                    }
                    client.write(JSON.stringify({ command, args, cwd: options.cwd ?? '', id: executionId }) + '\n');
                    return;
                }
                let message;
                try {
                    message = JSON.parse(line);
                }
                catch {
                    finish(unknown());
                    return;
                }
                if (message.id !== executionId) {
                    finish(unknown());
                    return;
                }
                if (message.event === 'started' && !launched && Number.isSafeInteger(message.pid) && message.pid > 0) {
                    launched = true;
                    clearTimeout(timer);
                    resolve({ status: 'started', executionId, pid: message.pid, guardian, completion, cancel: () => {
                            if (!finished) {
                                client.write('cancel\n');
                                const deadline = setTimeout(() => { if (!finished) {
                                    guardian.kill();
                                    finish(unknown());
                                } }, 15000);
                                void completion.then(() => clearTimeout(deadline));
                            }
                            return completion;
                        } });
                }
                else if (message.event === 'empty' && launched && typeof message.cancelled === 'boolean' && Number.isSafeInteger(message.exitCode)) {
                    finish({ status: 'empty', executionId, cancelled: message.cancelled, exitCode: message.exitCode, coverage: 'windows-job' });
                }
                else
                    finish(unknown());
            });
        });
    });
}
//# sourceMappingURL=windows-job.js.map