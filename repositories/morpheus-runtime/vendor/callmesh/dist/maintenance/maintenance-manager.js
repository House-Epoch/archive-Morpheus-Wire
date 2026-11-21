"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ensureProviderMaintained = ensureProviderMaintained;
/**
 * Runs automatic lifecycle maintenance for an individual CLI provider:
 * 1. Auto-detects installation across known OS install locations & PATH.
 * 2. If missing and `autoInstall === true`, runs the provider's official install command.
 * 3. If `autoUpdate === true`, runs the provider's update command (if already up to date,
 *    it reports `alreadyUpToDate: true` and continues seamlessly).
 * 4. Checks authentication status; if unauthenticated and `autoLogin === true`, runs
 *    the scripted browser confirmation flow and re-verifies readiness.
 */
async function ensureProviderMaintained(driver, options = {}, customBinaryPath) {
    const autoInstall = options.autoInstall ?? false;
    const autoUpdate = options.autoUpdate ?? false;
    const autoLogin = options.autoLogin ?? false;
    const report = {
        provider: driver.provider,
        installed: false,
        installAttempted: false,
        updateAttempted: false,
        alreadyUpToDate: false,
        loginAttempted: false,
        ready: false,
    };
    // Step 1: Locate binary
    options.onProgress?.(`[${driver.provider}] Searching for installation...`);
    let discovery = await driver.discover(customBinaryPath);
    report.installed = discovery.installed;
    report.binaryPath = discovery.binaryPath;
    report.versionBefore = discovery.version;
    report.versionAfter = discovery.version;
    // Step 2: Install if not found
    if (!discovery.installed) {
        if (!autoInstall) {
            report.error = `${driver.displayName} CLI is not installed and autoInstall is disabled.`;
            return report;
        }
        options.onProgress?.(`[${driver.provider}] Not found. Running automatic installation...`);
        report.installAttempted = true;
        const installRes = await driver.install((msg) => options.onProgress?.(msg));
        report.installOutput = installRes.output;
        report.installSucceeded = installRes.success;
        if (!installRes.success) {
            report.error = `Failed to install ${driver.displayName}: ${installRes.output}`;
            return report;
        }
        // Re-discover after install
        discovery = await driver.discover(customBinaryPath);
        report.installed = discovery.installed;
        report.binaryPath = discovery.binaryPath;
        report.versionAfter = discovery.version;
        if (!discovery.installed || !discovery.binaryPath) {
            report.error = `${driver.displayName} install command ran, but binary could not be located afterwards.`;
            return report;
        }
    }
    // Step 3: Auto-update ("if the model/CLI is up to date, worst case it will just say already updated and continue")
    if (autoUpdate && report.binaryPath) {
        options.onProgress?.(`[${driver.provider}] Checking/applying CLI updates...`);
        report.updateAttempted = true;
        const updateRes = await driver.update(report.binaryPath, (msg) => options.onProgress?.(msg));
        report.updateSucceeded = updateRes.success;
        report.alreadyUpToDate = updateRes.alreadyUpToDate;
        report.updateOutput = updateRes.output;
        if (!updateRes.success) {
            report.error = `Failed to update ${driver.displayName}: ${updateRes.output}`;
            return report;
        }
        // Refresh version after update check
        const postUpdateDiscovery = await driver.discover(report.binaryPath);
        if (!postUpdateDiscovery.installed || !postUpdateDiscovery.binaryPath || postUpdateDiscovery.binaryPath !== report.binaryPath || (report.versionBefore && postUpdateDiscovery.version && report.versionBefore !== postUpdateDiscovery.version)) {
            report.versionAfter = postUpdateDiscovery.version;
            report.error = `Updated binary requires revalidation before readiness.`;
            return report;
        }
        if (postUpdateDiscovery.version) {
            report.versionAfter = postUpdateDiscovery.version;
        }
    }
    // Step 4: Check authentication & optionally launch browser login confirmation
    if (report.binaryPath) {
        const authStatus = await driver.checkAuth(report.binaryPath);
        report.authenticated = authStatus.authenticated;
        if (!authStatus.authenticated && autoLogin) {
            options.onProgress?.(`[${driver.provider}] Authentication required. Launching browser confirmation...`);
            report.loginAttempted = true;
            const loginRes = await driver.loginWithBrowser(report.binaryPath, {
                openBrowser: options.openBrowser,
                onAuthPrompt: options.onAuthPrompt,
                onProgress: options.onProgress,
            });
            report.authUrl = loginRes.authUrl;
            if (loginRes.success) {
                const recheck = await driver.checkAuth(report.binaryPath);
                report.authenticated = recheck.authenticated;
            }
        }
    }
    report.ready = Boolean(report.installed && report.binaryPath && report.authenticated === true);
    return report;
}
//# sourceMappingURL=maintenance-manager.js.map