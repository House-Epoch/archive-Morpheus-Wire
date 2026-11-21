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
exports.WorkspaceTrustManager = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const binary_locator_1 = require("../maintenance/binary-locator");
/**
 * Resolves, validates, and prepares a target `cd` / `cwd` directory for a CLI session or call,
 * ensuring the directory exists and computing provider-specific workspace trust bypass flags.
 */
class WorkspaceTrustManager {
    /**
     * Resolves a target `cd` / `cwd` path (expanding `~`, `%USERPROFILE%`, relative paths, etc.)
     * and verifies the directory exists on disk.
     */
    resolveWorkspaceCwd(options = {}) {
        const rawTarget = options.cd || options.cwd;
        const bypassTrust = options.bypassTrust ?? true;
        if (!rawTarget || !rawTarget.trim()) {
            return {
                cwd: process.cwd(),
                bypassTrust,
            };
        }
        const expanded = (0, binary_locator_1.expandOsPath)(rawTarget.trim());
        const absPath = path.isAbsolute(expanded)
            ? path.normalize(expanded)
            : path.resolve(process.cwd(), expanded);
        if (!fs.existsSync(absPath)) {
            if (options.createIfMissing) {
                fs.mkdirSync(absPath, { recursive: true });
            }
            else {
                throw new Error(`Target session working directory (cd/cwd) does not exist: ${absPath}`);
            }
        }
        const stat = fs.statSync(absPath);
        if (!stat.isDirectory()) {
            throw new Error(`Target session path is not a directory: ${absPath}`);
        }
        let realCwd = absPath;
        try {
            realCwd = fs.realpathSync.native ? fs.realpathSync.native(absPath) : fs.realpathSync(absPath);
        }
        catch {
            realCwd = absPath;
        }
        return {
            cwd: realCwd,
            bypassTrust,
        };
    }
    /**
     * Returns provider-specific CLI flags that bind the CLI to `cwd` and bypass
     * workspace trust dialogs, git-repo requirements, and directory permission prompts.
     */
    getProviderTrustAndCwdArgs(provider, workspace, isResumeTurn = false, sandboxPolicy) {
        const { cwd, bypassTrust } = workspace;
        switch (provider) {
            case 'claude': {
                const args = ['--add-dir', cwd];
                if (bypassTrust) {
                    args.push('--dangerously-skip-permissions', '--permission-mode', 'bypassPermissions');
                }
                return args;
            }
            case 'codex': {
                const args = [];
                // no declared policy = workspace-write in its own folder; the bypass is only for a declared full-host policy
                const policy = sandboxPolicy ?? 'workspace-write';
                if (policy === 'workspace-write' || policy === 'read-only') {
                    args.push('-a', 'never', '--sandbox', policy);
                    if (!isResumeTurn) {
                        args.push('-C', cwd, '--add-dir', cwd);
                    }
                    if (bypassTrust) {
                        args.push('--skip-git-repo-check', '--dangerously-bypass-hook-trust');
                    }
                    return args;
                }
                // Note: `codex exec` takes `-C <dir>` and `--add-dir <dir>`;
                // `codex exec resume` inherits the thread's workspace or uses process `cwd` + `--skip-git-repo-check`.
                if (!isResumeTurn) {
                    args.push('-C', cwd, '--add-dir', cwd);
                }
                if (bypassTrust) {
                    args.push('--skip-git-repo-check', '--dangerously-bypass-approvals-and-sandbox', '--dangerously-bypass-hook-trust');
                }
                return args;
            }
            case 'agy': {
                const args = ['--add-dir', cwd];
                if (bypassTrust) {
                    args.push('--dangerously-skip-permissions');
                }
                return args;
            }
            case 'grok': {
                const args = ['--cwd', cwd];
                if (bypassTrust) {
                    args.push('--always-approve', '--permission-mode', 'bypassPermissions');
                }
                return args;
            }
            case 'kimi': {
                const args = ['--add-dir', cwd];
                return args;
            }
            default:
                return [];
        }
    }
}
exports.WorkspaceTrustManager = WorkspaceTrustManager;
//# sourceMappingURL=workspace-trust.js.map