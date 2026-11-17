"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.openSystemBrowser = openSystemBrowser;
exports.extractAuthInfoFromOutput = extractAuthInfoFromOutput;
exports.runScriptedBrowserLogin = runScriptedBrowserLogin;
const legacy_name_1 = require("../migration/legacy-name");
const child_process_1 = require("child_process");
const process_supervisor_1 = require("../process/process-supervisor");
/**
 * Opens a URL in the user's default system browser on Windows, macOS, or Linux.
 */
async function openSystemBrowser(url) {
    if (!url || !/^https?:\/\//i.test(url)) {
        return false;
    }
    return new Promise((resolve) => {
        if (process.platform === 'win32') {
            (0, child_process_1.execFile)('cmd.exe', ['/c', 'start', '""', url], { windowsHide: true }, (err) => {
                resolve(!err);
            });
        }
        else if (process.platform === 'darwin') {
            (0, child_process_1.execFile)('open', [url], (err) => {
                resolve(!err);
            });
        }
        else {
            (0, child_process_1.execFile)('xdg-open', [url], (err) => {
                resolve(!err);
            });
        }
    });
}
/**
 * Extracts verification/OAuth URLs and device codes from CLI login stdout/stderr streams.
 */
function extractAuthInfoFromOutput(text) {
    const urlMatch = text.match(/https?:\/\/[^\s"'<>)+]+/i);
    // Look for patterns like "code: ABCD-1234" or "user code: XXXX-XXXX"
    const codeMatch = text.match(/(?:code|key|pin)\s*[:=]\s*([A-Z0-9]{4,8}-[A-Z0-9]{4,8})/i) ||
        text.match(/\b([A-Z0-9]{4}-[A-Z0-9]{4})\b/);
    return {
        url: urlMatch ? urlMatch[0] : undefined,
        deviceCode: codeMatch ? codeMatch[1] : undefined,
    };
}
/**
 * Runs a CLI login command, watches stdout/stderr for verification URLs or device codes,
 * launches the default browser if needed, and awaits confirmation completion.
 */
async function runScriptedBrowserLogin(options) {
    const { command, finalArgs, useShell } = (0, process_supervisor_1.resolveSpawnInvocation)(options.executable, options.args);
    const timeoutMs = options.timeoutMs ?? 180_000; // 3 minutes default for human browser confirmation
    return new Promise((resolve) => {
        const child = (0, child_process_1.spawn)(command, finalArgs, {
            env: { ...(0, legacy_name_1.withoutFormerVariables)(process.env), NO_COLOR: '1' },
            shell: useShell,
            windowsHide: true,
            stdio: ['pipe', 'pipe', 'pipe'],
        });
        let combinedOutput = '';
        let detectedUrl;
        let detectedCode;
        let browserOpened = false;
        let settled = false;
        const finish = async (success) => {
            if (settled)
                return;
            settled = true;
            clearTimeout(timer);
            await (0, process_supervisor_1.killProcessTree)(child.pid);
            resolve({
                success,
                authUrl: detectedUrl,
                deviceCode: detectedCode,
                output: combinedOutput.trim(),
            });
        };
        const timer = setTimeout(() => {
            options.onProgress?.(`[${options.provider}] Browser login timed out after ${timeoutMs}ms`);
            void finish(false);
        }, timeoutMs);
        const handleChunk = (chunk) => {
            combinedOutput += chunk;
            const info = extractAuthInfoFromOutput(combinedOutput);
            const isNewUrl = info.url && info.url !== detectedUrl;
            const isNewCode = info.deviceCode && info.deviceCode !== detectedCode;
            if (info.url)
                detectedUrl = info.url;
            if (info.deviceCode)
                detectedCode = info.deviceCode;
            if (isNewUrl || isNewCode) {
                options.onAuthPrompt?.({
                    provider: options.provider,
                    url: detectedUrl,
                    deviceCode: detectedCode,
                    rawOutput: combinedOutput,
                });
            }
            if (detectedUrl && !browserOpened && options.openBrowser !== false) {
                browserOpened = true;
                options.onProgress?.(`[${options.provider}] Opening browser for confirmation: ${detectedUrl}`);
                void openSystemBrowser(detectedUrl);
            }
        };
        child.stdout?.setEncoding('utf8');
        child.stdout?.on('data', handleChunk);
        child.stderr?.setEncoding('utf8');
        child.stderr?.on('data', handleChunk);
        child.on('error', (err) => {
            combinedOutput += `\nError: ${err.message}`;
            void finish(false);
        });
        child.on('close', (code) => {
            void finish(code === 0);
        });
    });
}
//# sourceMappingURL=browser-launcher.js.map