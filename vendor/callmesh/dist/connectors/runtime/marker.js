"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.markManagedExecutable = markManagedExecutable;
exports.discoverForExecution = discoverForExecution;
const PINNED = Symbol('managed connector admission');
/** Only the managed gate stamps this after validating the exact native executable. */
function markManagedExecutable(build) { build[PINNED] = build.binaryPath; }
/** Existing unmanaged driver overrides retain their discovery contract. Managed execution uses its admitted path. */
async function discoverForExecution(driver, build) {
    const pinned = build[PINNED];
    if (!pinned)
        return driver.discover(build.binaryPath);
    if (build.binaryPath !== pinned)
        throw new Error('Managed executable binding changed');
    return { provider: driver.provider, installed: true, binaryPath: pinned, Platform: process.platform, searchedPaths: [] };
}
//# sourceMappingURL=marker.js.map