import { ProviderId, SandboxPolicy } from '../types/interaction';
export interface WorkspaceTrustOptions {
    /** Target directory (`cd` / `cwd`) to open the terminal session in */
    cd?: string;
    /** Alias for `cd` */
    cwd?: string;
    /** Create the target directory if it does not exist yet (default: false) */
    createIfMissing?: boolean;
    /** Automatically bypass workspace trust dialogs, git-repo checks, and hook trust prompts (default: true) */
    bypassTrust?: boolean;
}
export interface PreparedWorkspace {
    /** Canonical absolute working directory where the child terminal process will spawn */
    cwd: string;
    /** Whether workspace trust & sandbox bypass is active */
    bypassTrust: boolean;
}
/**
 * Resolves, validates, and prepares a target `cd` / `cwd` directory for a CLI session or call,
 * ensuring the directory exists and computing provider-specific workspace trust bypass flags.
 */
export declare class WorkspaceTrustManager {
    /**
     * Resolves a target `cd` / `cwd` path (expanding `~`, `%USERPROFILE%`, relative paths, etc.)
     * and verifies the directory exists on disk.
     */
    resolveWorkspaceCwd(options?: WorkspaceTrustOptions): PreparedWorkspace;
    /**
     * Returns provider-specific CLI flags that bind the CLI to `cwd` and bypass
     * workspace trust dialogs, git-repo requirements, and directory permission prompts.
     */
    getProviderTrustAndCwdArgs(provider: ProviderId, workspace: PreparedWorkspace, isResumeTurn?: boolean, sandboxPolicy?: SandboxPolicy): string[];
}
//# sourceMappingURL=workspace-trust.d.ts.map