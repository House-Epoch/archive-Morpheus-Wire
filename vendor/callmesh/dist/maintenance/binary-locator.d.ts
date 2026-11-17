import { ProviderDiscoveryResult, ProviderId } from '../types/interaction';
export interface CandidatePathsSpec {
    provider: ProviderId;
    binaryNames: {
        win32: string[];
        posix: string[];
    };
    knownPaths: {
        win32: string[];
        darwin: string[];
        linux: string[];
    };
    versionArgs?: string[];
}
/**
 * Expands environment placeholders (%USERPROFILE%, %APPDATA%, %LOCALAPPDATA%, ~)
 * into real absolute paths for the current OS user.
 */
export declare function expandOsPath(templatePath: string): string;
/**
 * Resolves a command name on the system PATH using `where.exe` (Windows) or `which` (macOS/Linux).
 */
export declare function findInSystemPath(binaryNames: string[]): Promise<string | undefined>;
/**
 * Asks installed package managers where they put global binaries (npm, pnpm, bun, yarn,
 * volta, scoop, brew), plus their conventional env vars. Nothing user-specific is hardcoded.
 */
export declare function packageManagerBinDirs(): Promise<string[]>;
/**
 * Probes `--version` on a located binary to confirm it executes properly.
 */
export declare function probeBinaryVersion(binaryPath: string, versionArgs?: string[]): Promise<string | undefined>;
/**
 * Cross-platform binary auto-detector that checks:
 * 1. Explicit custom binary path (if provided)
 * 2. Known common OS installation directories (Windows, macOS, Linux)
 * 3. System PATH (`where.exe` / `which`)
 */
export declare function locateProviderBinary(spec: CandidatePathsSpec, customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
/** Metadata-only discovery: no CLI, locator or package manager is started. */
export declare function locateProviderBinaryReadOnly(spec: CandidatePathsSpec, customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
//# sourceMappingURL=binary-locator.d.ts.map