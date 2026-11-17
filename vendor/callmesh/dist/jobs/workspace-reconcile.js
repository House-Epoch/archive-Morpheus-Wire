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
exports.observeWorkspace = observeWorkspace;
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const node_crypto_1 = require("node:crypto");
const node_child_process_1 = require("node:child_process");
const node_util_1 = require("node:util");
const provenance_1 = require("../ops/provenance");
const exec = (0, node_util_1.promisify)(node_child_process_1.execFile);
const hash = (value) => (0, node_crypto_1.createHash)('sha256').update(value).digest('hex');
/** Inspect the declared Git worktree without resetting, deleting, or editing it. */
async function observeWorkspace(cwd) {
    const owned = fs.realpathSync.native(cwd);
    const git = async (args) => (await exec('git', ['--no-optional-locks', '-C', owned, '-c', 'core.fsmonitor=false', ...args], { encoding: 'buffer', maxBuffer: 16 * 1024 * 1024, timeout: 15000, windowsHide: true })).stdout;
    const root = fs.realpathSync.native((await git(['rev-parse', '--show-toplevel'])).toString('utf8').trim());
    if (root !== owned)
        throw Object.assign(new Error('Declared workspace must be the worktree root'), { code: 'capability_unavailable' });
    const inside = (target) => {
        const relative = path.relative(root, target);
        return relative !== '..' && !relative.startsWith('..' + path.sep) && !path.isAbsolute(relative);
    };
    const names = (raw) => raw.toString('utf8').split('\0').filter(Boolean);
    const snapshot = async () => {
        let head = 'unborn';
        try {
            head = (await git(['rev-parse', '--verify', 'HEAD'])).toString('utf8').trim();
        }
        catch { }
        const status = (await git(['status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=all', '--', '.'])).toString('base64');
        const diff = await git(['diff', '--binary', '--no-ext-diff', '--no-textconv', '--ignore-submodules=all', '--', '.']);
        const staged = await git(['diff', '--cached', '--binary', '--no-ext-diff', '--no-textconv', '--ignore-submodules=all', '--', '.']);
        const untracked = names(await git(['ls-files', '--others', '--exclude-standard', '-z', '--', '.']));
        const tracked = [...names(await git(['diff', '--name-only', '-z', '--ignore-submodules=all', '--', '.'])),
            ...names(await git(['diff', '--cached', '--name-only', '-z', '--ignore-submodules=all', '--', '.']))];
        const changed = [...new Set([...tracked, ...untracked])].sort();
        if (changed.length > 128)
            throw new Error('Workspace inspection exceeds changed-file limit');
        let total = 0;
        const artifacts = changed.map(name => {
            const absolutePath = path.resolve(root, name);
            if (!inside(absolutePath))
                throw new Error('Workspace path escaped root');
            // Resolve existing parents as well: a lexical path can cross a Windows junction.
            let ancestor = path.dirname(absolutePath);
            while (!fs.existsSync(ancestor) && ancestor !== root)
                ancestor = path.dirname(ancestor);
            if (!inside(fs.realpathSync.native(ancestor)))
                throw new Error('Workspace path traverses outside its root');
            const base = { path: name, absolutePath, tracked: !untracked.includes(name) };
            let stat;
            try {
                stat = fs.lstatSync(absolutePath);
            }
            catch (error) {
                if (error.code === 'ENOENT')
                    return { ...base, state: 'deleted', kind: 'file', digest: null, size: 0 };
                throw error;
            }
            if (stat.isSymbolicLink()) {
                const link = fs.readlinkSync(absolutePath);
                return { ...base, state: 'present', kind: 'symlink', digest: hash(link), size: Buffer.byteLength(link) };
            }
            if (!stat.isFile() || !inside(fs.realpathSync.native(absolutePath)))
                throw new Error('Unsupported workspace artifact type or root');
            total += stat.size;
            if (stat.size > 8 * 1024 * 1024 || total > 32 * 1024 * 1024)
                throw new Error('Workspace inspection exceeds byte limit');
            return { ...base, state: 'present', kind: 'file', digest: hash(fs.readFileSync(absolutePath)), size: stat.size };
        });
        return { workspace: root, head, status, diffDigest: hash(diff), stagedDigest: hash(staged), artifacts };
    };
    const first = await snapshot(), second = await snapshot();
    if ((0, provenance_1.canonicalOwnerJson)(first) !== (0, provenance_1.canonicalOwnerJson)(second))
        throw Object.assign(new Error('Workspace changed during inspection'), { code: 'stale_workspace' });
    const revision = hash((0, provenance_1.canonicalOwnerJson)(first));
    return { workspace: root, revision, observedAt: new Date().toISOString(), head: first.head, status: first.status,
        artifactRefs: first.artifacts.map(artifact => ({ ...artifact, workspaceRevision: revision })),
        coverage: 'git-worktree-status-and-diffs', excludedCoverage: ['ignored files', 'submodule contents', 'outside-workspace effects'],
        limits: { changedFiles: 128, fileBytes: 8 * 1024 * 1024, totalFileBytes: 32 * 1024 * 1024 }, ownership: 'unverified' };
}
//# sourceMappingURL=workspace-reconcile.js.map