"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.expandOsPath = expandOsPath;
exports.findInSystemPath = findInSystemPath;
exports.packageManagerBinDirs = packageManagerBinDirs;
exports.probeBinaryVersion = probeBinaryVersion;
exports.locateProviderBinary = locateProviderBinary;
exports.locateProviderBinaryReadOnly = locateProviderBinaryReadOnly;
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const process_supervisor_1 = require("../process/process-supervisor");
/**
 * Expands environment placeholders (%USERPROFILE%, %APPDATA%, %LOCALAPPDATA%, ~)
 * into real absolute paths for the current OS user.
 */
function expandOsPath(templatePath) {
    const home = os.homedir();
    const appData = process.env.APPDATA || path.join(home, 'AppData', 'Roaming');
    const localAppData = process.env.LOCALAPPDATA || path.join(home, 'AppData', 'Local');
    const userProfile = process.env.USERPROFILE || home;
    let expanded = templatePath
        .replace(/^~(?=$|[\\/])/, home)
        .replace(/%USERPROFILE%/gi, userProfile)
        .replace(/%APPDATA%/gi, appData)
        .replace(/%LOCALAPPDATA%/gi, localAppData)
        .replace(/\$HOME/g, home);
    return path.normalize(expanded);
}
/**
 * Resolves a command name on the system PATH using `where.exe` (Windows) or `which` (macOS/Linux).
 */
async function findInSystemPath(binaryNames) {
    const locatorCmd = process.platform === 'win32' ? 'where.exe' : 'which';
    for (const name of binaryNames) {
        const found = await new Promise((resolve) => {
            (0, child_process_1.execFile)(locatorCmd, [name], { windowsHide: true, timeout: 4000 }, (err, stdout) => {
                if (err || !stdout) {
                    resolve(undefined);
                    return;
                }
                const lines = stdout
                    .split(/\r?\n/)
                    .map((l) => l.trim())
                    .filter(Boolean);
                if (lines.length === 0) {
                    resolve(undefined);
                    return;
                }
                // On Windows, prefer .exe, .cmd, or .ps1 over extensionless POSIX shell shims
                if (process.platform === 'win32') {
                    const exeMatch = lines.find((l) => l.toLowerCase().endsWith('.exe'));
                    if (exeMatch && fs.existsSync(exeMatch))
                        return resolve(exeMatch);
                    const cmdMatch = lines.find((l) => l.toLowerCase().endsWith('.cmd'));
                    if (cmdMatch && fs.existsSync(cmdMatch))
                        return resolve(cmdMatch);
                    const ps1Match = lines.find((l) => l.toLowerCase().endsWith('.ps1'));
                    if (ps1Match && fs.existsSync(ps1Match))
                        return resolve(ps1Match);
                    // Check if a .cmd or .ps1 or .exe sibling exists next to extensionless npm shim
                    for (const candidate of lines) {
                        if (fs.existsSync(`${candidate}.exe`))
                            return resolve(`${candidate}.exe`);
                        if (fs.existsSync(`${candidate}.cmd`))
                            return resolve(`${candidate}.cmd`);
                        if (fs.existsSync(`${candidate}.ps1`))
                            return resolve(`${candidate}.ps1`);
                    }
                }
                const firstExisting = lines.find((l) => fs.existsSync(l));
                resolve(firstExisting);
            });
        });
        if (found) {
            return found;
        }
    }
    return undefined;
}
function runQuiet(cmd, args) {
    return new Promise((resolve) => {
        (0, child_process_1.execFile)(cmd, args, { windowsHide: true, timeout: 5000, shell: process.platform === 'win32' }, (err, stdout) => {
            const out = (stdout || '').trim().split(/\r?\n/)[0]?.trim();
            resolve(err || !out ? undefined : out);
        });
    });
}
let pmDirsCache;
/**
 * Asks installed package managers where they put global binaries (npm, pnpm, bun, yarn,
 * volta, scoop, brew), plus their conventional env vars. Nothing user-specific is hardcoded.
 */
function packageManagerBinDirs() {
    if (pmDirsCache)
        return pmDirsCache;
    pmDirsCache = (async () => {
        const win = process.platform === 'win32';
        const home = os.homedir();
        const dirs = [];
        const npmPrefix = await runQuiet('npm', ['prefix', '-g']);
        if (npmPrefix)
            dirs.push(win ? npmPrefix : path.join(npmPrefix, 'bin'));
        dirs.push(await runQuiet('pnpm', ['bin', '-g']));
        dirs.push(await runQuiet('yarn', ['global', 'bin']));
        const bunInstall = process.env.BUN_INSTALL || path.join(home, '.bun');
        dirs.push(path.join(bunInstall, 'bin'));
        const volta = process.env.VOLTA_HOME || (win ? path.join(process.env.LOCALAPPDATA || '', 'Volta') : path.join(home, '.volta'));
        dirs.push(path.join(volta, 'bin'));
        if (win)
            dirs.push(path.join(process.env.SCOOP || path.join(home, 'scoop'), 'shims'));
        else {
            const brew = await runQuiet('brew', ['--prefix']);
            if (brew)
                dirs.push(path.join(brew, 'bin'));
            dirs.push(path.join(home, '.local', 'bin'));
        }
        return [...new Set(dirs.filter((d) => !!d && fs.existsSync(d)))];
    })();
    return pmDirsCache;
}
/**
 * Probes `--version` on a located binary to confirm it executes properly.
 */
async function probeBinaryVersion(binaryPath, versionArgs = ['--version']) {
    try {
        const res = await (0, process_supervisor_1.runSupervisedSingleProcess)({
            executable: binaryPath,
            args: versionArgs,
            timeoutMs: 8000,
        });
        const combined = `${res.stdout}\n${res.stderr}`.trim();
        const firstNonEmpty = combined
            .split(/\r?\n/)
            .map((l) => l.trim())
            .find((l) => l.length > 0 && !l.startsWith('At line:') && !l.startsWith('+'));
        return firstNonEmpty || undefined;
    }
    catch {
        return undefined;
    }
}
/**
 * Cross-platform binary auto-detector that checks:
 * 1. Explicit custom binary path (if provided)
 * 2. Known common OS installation directories (Windows, macOS, Linux)
 * 3. System PATH (`where.exe` / `which`)
 */
async function locateProviderBinary(spec, customBinaryPath) {
    const platform = process.platform;
    const searchedPaths = [];
    // 1. Custom override
    if (customBinaryPath) {
        const expandedCustom = expandOsPath(customBinaryPath);
        searchedPaths.push(expandedCustom);
        if (fs.existsSync(expandedCustom)) {
            const version = await probeBinaryVersion(expandedCustom, spec.versionArgs);
            return {
                provider: spec.provider,
                installed: true,
                binaryPath: expandedCustom,
                detectedVia: 'custom-override',
                version,
                Platform: platform,
                searchedPaths,
            };
        }
    }
    // 2. Known OS-specific install points (works even if desktop app PATH is stripped!)
    const osTemplates = platform === 'win32'
        ? spec.knownPaths.win32
        : platform === 'darwin'
            ? spec.knownPaths.darwin
            : spec.knownPaths.linux;
    for (const rawTemplate of osTemplates) {
        const candidate = expandOsPath(rawTemplate);
        searchedPaths.push(candidate);
        if (fs.existsSync(candidate)) {
            const version = await probeBinaryVersion(candidate, spec.versionArgs);
            return {
                provider: spec.provider,
                installed: true,
                binaryPath: candidate,
                detectedVia: 'known-os-path',
                version,
                Platform: platform,
                searchedPaths,
            };
        }
    }
    // 3. System PATH fallback
    const binaryNames = platform === 'win32' ? spec.binaryNames.win32 : spec.binaryNames.posix;
    const pathHit = await findInSystemPath(binaryNames);
    if (pathHit) {
        searchedPaths.push(pathHit);
        const version = await probeBinaryVersion(pathHit, spec.versionArgs);
        return {
            provider: spec.provider,
            installed: true,
            binaryPath: pathHit,
            detectedVia: 'system-path',
            version,
            Platform: platform,
            searchedPaths,
        };
    }
    // 4. Package-manager bin dirs, asked of the managers themselves (covers stripped PATH in GUI apps)
    for (const dir of await packageManagerBinDirs()) {
        for (const name of binaryNames) {
            const candidate = path.join(dir, name);
            searchedPaths.push(candidate);
            if (fs.existsSync(candidate)) {
                const version = await probeBinaryVersion(candidate, spec.versionArgs);
                return {
                    provider: spec.provider,
                    installed: true,
                    binaryPath: candidate,
                    detectedVia: 'package-manager',
                    version,
                    Platform: platform,
                    searchedPaths,
                };
            }
        }
    }
    return {
        provider: spec.provider,
        installed: false,
        Platform: platform,
        searchedPaths,
    };
}
/** Metadata-only discovery: no CLI, locator or package manager is started. */
async function locateProviderBinaryReadOnly(spec, customBinaryPath) {
    const platform = process.platform, searchedPaths = [];
    const names = platform === 'win32' ? spec.binaryNames.win32 : spec.binaryNames.posix;
    const templates = platform === 'win32' ? spec.knownPaths.win32 : platform === 'darwin' ? spec.knownPaths.darwin : spec.knownPaths.linux;
    const candidates = [];
    if (customBinaryPath)
        candidates.push({ path: expandOsPath(customBinaryPath), via: 'custom-override' });
    for (const name of templates)
        candidates.push({ path: expandOsPath(name), via: 'known-os-path' });
    for (const dir of (process.env.PATH || '').split(path.delimiter).filter(Boolean))
        for (const name of names)
            candidates.push({ path: path.resolve(dir, name), via: 'system-path' });
    for (const candidate of candidates) {
        searchedPaths.push(candidate.path);
        try {
            if (fs.statSync(candidate.path).isFile())
                return { provider: spec.provider, installed: true, binaryPath: candidate.path, detectedVia: candidate.via, Platform: platform, searchedPaths };
        }
        catch { /* absent or inaccessible */ }
    }
    return { provider: spec.provider, installed: false, Platform: platform, searchedPaths };
}
//# sourceMappingURL=binary-locator.js.map