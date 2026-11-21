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
exports.sandboxRoot = sandboxRoot;
exports.prepareMemberSandbox = prepareMemberSandbox;
exports.removeMemberSandbox = removeMemberSandbox;
exports.archiveMemberSandbox = archiveMemberSandbox;
/**
 * Per-member sandbox folders for rooms.
 *
 * Every agent member of a room works in its own folder under
 * `<room cd>/.room/<member>/`, so two members never write into the same tree.
 *
 * - Room folder inside a git work tree with at least one commit: the sandbox is
 *   a detached git worktree of HEAD (`mode: 'worktree'`).
 * - Anything else (plain folder, or a repo with no commits yet): the sandbox is
 *   a recursive copy of the room folder (`mode: 'copy'`).
 */
const node_child_process_1 = require("node:child_process");
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const MEMBER_RE = /^[a-z][a-z0-9_-]{0,31}$/;
const ROOM_DIR = '.room';
/** Where a removed member's folder is kept. A member name cannot start with a dot, so it can never collide. */
const ARCHIVE_DIR = '.archive';
/** A checkout of a large repo can be slow; a hung git must still not block the room forever. */
const GIT_TIMEOUT_MS = 120_000;
const NODE_MODULES = 'node_modules';
/** Copy mode refuses folders past these limits (a room cd could be a home or temp folder). */
const DEFAULT_MAX_FILES = 5000;
const DEFAULT_MAX_BYTES = 200 * 1024 * 1024;
function assertMember(member) {
    if (typeof member !== 'string' || !MEMBER_RE.test(member)) {
        throw new Error(`Invalid room member name for sandbox: ${JSON.stringify(member)}`);
    }
}
function assertRoomCd(roomCd) {
    if (typeof roomCd !== 'string' || !roomCd)
        throw new Error('Room cd is required for a sandbox');
    const resolved = path.resolve(roomCd);
    let stat;
    try {
        stat = fs.statSync(resolved);
    }
    catch {
        stat = undefined;
    }
    if (!stat || !stat.isDirectory())
        throw new Error(`Room cd is not an existing directory: ${resolved}`);
    return resolved;
}
/** Environment for git with repo-redirecting variables removed, so `-C` decides the repo. */
function gitEnv() {
    const env = { ...process.env };
    for (const key of Object.keys(env)) {
        const upper = key.toUpperCase();
        if (upper === 'GIT_DIR' ||
            upper === 'GIT_WORK_TREE' ||
            upper === 'GIT_INDEX_FILE' ||
            upper === 'GIT_COMMON_DIR' ||
            upper === 'GIT_PREFIX') {
            delete env[key];
        }
    }
    return env;
}
function git(cwd, args) {
    return (0, node_child_process_1.execFileSync)('git', ['-C', cwd, ...args], {
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        encoding: 'utf8',
        env: gitEnv(),
        timeout: GIT_TIMEOUT_MS,
    });
}
function tryGit(cwd, args) {
    try {
        return git(cwd, args);
    }
    catch {
        return null;
    }
}
/** Strip the trailing line break only (paths may legitimately contain spaces). */
function line(out) {
    return out.replace(/\r?\n$/, '');
}
function gitInfo(roomCd) {
    const top = tryGit(roomCd, ['rev-parse', '--show-toplevel']);
    if (top === null || !line(top))
        return null;
    const prefixOut = tryGit(roomCd, ['rev-parse', '--show-prefix']);
    const commonOut = tryGit(roomCd, ['rev-parse', '--git-common-dir']);
    if (prefixOut === null || commonOut === null || !line(commonOut))
        return null;
    const hasHead = tryGit(roomCd, ['rev-parse', '--verify', '--quiet', 'HEAD^{commit}']) !== null;
    return {
        toplevel: path.resolve(line(top)),
        prefix: line(prefixOut),
        // --git-common-dir may be relative to the directory git ran in.
        commonDir: path.resolve(roomCd, line(commonOut)),
        hasHead,
    };
}
/** Add `.room/` to `<git-common-dir>/info/exclude` so tracked files are never touched. */
function ensureExcluded(info) {
    // Anchor to the room folder when its path is safe to write as a literal pattern.
    const literal = !/[*?[\]\\!#]/.test(info.prefix) && !/\s\/|\s$/.test(info.prefix);
    const pattern = literal ? `/${info.prefix}${ROOM_DIR}/` : `**/${ROOM_DIR}/`;
    const infoDir = path.join(info.commonDir, 'info');
    const file = path.join(infoDir, 'exclude');
    let current = '';
    try {
        current = fs.readFileSync(file, 'utf8');
    }
    catch {
        current = '';
    }
    const lines = current.split(/\r?\n/).map((l) => l.trim());
    if (lines.includes(pattern) || lines.includes(`**/${ROOM_DIR}/`) || lines.includes(`${ROOM_DIR}/`))
        return;
    fs.mkdirSync(infoDir, { recursive: true });
    const lead = current && !current.endsWith('\n') ? '\n' : '';
    fs.appendFileSync(file, `${lead}${pattern}\n`);
}
function isDir(p) {
    try {
        return fs.statSync(p).isDirectory();
    }
    catch {
        return false;
    }
}
/** A worktree checkout has a `.git` FILE (a pointer), not a `.git` directory. */
function isWorktreeRoot(root) {
    try {
        return fs.statSync(path.join(root, '.git')).isFile();
    }
    catch {
        return false;
    }
}
function isEmptyDir(p) {
    try {
        return fs.readdirSync(p).length === 0;
    }
    catch {
        return false;
    }
}
function worktreeCwd(root, prefix) {
    const cwd = prefix ? path.resolve(root, ...prefix.split('/').filter(Boolean)) : root;
    // The room subfolder may be untracked, in which case the checkout lacks it.
    fs.mkdirSync(cwd, { recursive: true });
    return cwd;
}
function samePath(a, b) {
    const ra = path.resolve(a);
    const rb = path.resolve(b);
    return process.platform === 'win32' ? ra.toLowerCase() === rb.toLowerCase() : ra === rb;
}
function isLink(p) {
    try {
        // True for symlinks and, on Windows, for junctions.
        return fs.lstatSync(p).isSymbolicLink();
    }
    catch {
        return false;
    }
}
/**
 * `.room` and `.room/<member>` must be real folders. A link there would make us
 * create, reuse or delete a tree somewhere outside the room folder.
 */
function assertNoLinks(roomCd, root) {
    for (const p of [path.join(roomCd, ROOM_DIR), root]) {
        if (isLink(p))
            throw new Error(`Refusing to use a linked sandbox path: ${p}`);
    }
}
function realOrSelf(p) {
    try {
        return fs.realpathSync.native(p);
    }
    catch {
        return path.resolve(p);
    }
}
/** An existing worktree folder is reused only when it belongs to the room folder's own repo. */
function assertOwnWorktree(root, info) {
    const out = tryGit(root, ['rev-parse', '--git-common-dir']);
    const common = out === null || !line(out) ? null : path.resolve(root, line(out));
    if (common === null || !samePath(realOrSelf(common), realOrSelf(info.commonDir))) {
        throw new Error(`Existing sandbox is not a worktree of the room folder's repository: ${root}`);
    }
}
function limit(value, fallback) {
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : fallback;
}
function tooLarge(roomCd, what) {
    const err = new Error(`Room folder is too large to copy into a sandbox (${what}): ${roomCd}. ` +
        'Point the room at a smaller folder or a git repository.');
    err.code = 'sandbox_too_large';
    return err;
}
/**
 * Count what a copy would bring over and throw `sandbox_too_large` past the limits.
 * `.room` at the top and `node_modules` at any depth are not counted, as neither is copied.
 * Links are counted as one entry and never followed.
 */
function assertCopySize(roomCd, maxFiles, maxBytes) {
    const roomDir = path.join(roomCd, ROOM_DIR);
    const stack = [roomCd];
    let files = 0;
    let bytes = 0;
    while (stack.length) {
        const dir = stack.pop();
        let entries;
        try {
            entries = fs.readdirSync(dir, { withFileTypes: true });
        }
        catch {
            continue;
        }
        for (const entry of entries) {
            // `.git` is counted because it is copied: the count must match what the copy brings over.
            if (entry.name === NODE_MODULES)
                continue;
            const full = path.join(dir, entry.name);
            if (samePath(full, roomDir))
                continue;
            if (entry.isDirectory()) {
                stack.push(full);
                continue;
            }
            files += 1;
            if (entry.isFile()) {
                try {
                    bytes += fs.lstatSync(full).size;
                }
                catch {
                    // Vanished or unreadable: the copy will deal with it.
                }
            }
            if (files > maxFiles)
                throw tooLarge(roomCd, `more than ${maxFiles} files`);
            if (bytes > maxBytes)
                throw tooLarge(roomCd, `more than ${maxBytes} bytes`);
        }
    }
}
/** What a copy sandbox of this room folder leaves out, for the result. */
function copySkipped(roomCd) {
    return fs.existsSync(path.join(roomCd, NODE_MODULES)) ? [NODE_MODULES] : [];
}
function copyResult(roomCd, root) {
    const skipped = copySkipped(roomCd);
    return skipped.length ? { cwd: root, root, mode: 'copy', skipped } : { cwd: root, root, mode: 'copy' };
}
function isInside(child, parent) {
    const rel = path.relative(parent, child);
    return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
}
/**
 * A link is copied only when it is relative and points inside the room folder (and
 * not into `.room`), so in the copy it points inside the copy. Any other link would
 * lead out of the sandbox, back into the original folder or beyond, and is left out.
 */
function isEscapingLink(source, roomCd) {
    if (!isLink(source))
        return false;
    let target;
    try {
        target = fs.readlinkSync(source);
    }
    catch {
        return true;
    }
    if (path.isAbsolute(target))
        return true;
    const resolved = path.resolve(path.dirname(source), target);
    if (!isInside(resolved, roomCd) || isInside(resolved, path.join(roomCd, ROOM_DIR)))
        return true;
    // The written target looks fine; now check where it really ends up, through any
    // further links on the way. A dangling link is left out as well.
    let real;
    let realRoom;
    try {
        real = fs.realpathSync.native(source);
        realRoom = fs.realpathSync.native(roomCd);
    }
    catch {
        return true;
    }
    return !isInside(real, realRoom) || isInside(real, path.join(realRoom, ROOM_DIR));
}
function copyInto(roomCd, root) {
    const roomDir = path.join(roomCd, ROOM_DIR);
    fs.mkdirSync(root, { recursive: true });
    // fs.cpSync refuses to copy a folder into its own subfolder, so copy entry by entry.
    for (const entry of fs.readdirSync(roomCd)) {
        const src = path.join(roomCd, entry);
        if (entry === NODE_MODULES || samePath(src, roomDir))
            continue;
        fs.cpSync(src, path.join(root, entry), {
            recursive: true,
            // Keep links as written, so a relative link stays inside the copy instead of
            // being rewritten to point back at the original folder.
            verbatimSymlinks: true,
            filter: (source) => path.basename(source) !== NODE_MODULES &&
                !samePath(source, roomDir) &&
                !samePath(source, root) &&
                !isEscapingLink(source, roomCd),
        });
    }
}
function sandboxRoot(roomCd, member) {
    return path.join(roomCd, ROOM_DIR, member);
}
function prepareMemberSandbox(roomCd, member, opts) {
    assertMember(member);
    const cd = assertRoomCd(roomCd);
    const root = path.resolve(sandboxRoot(cd, member));
    assertNoLinks(cd, root);
    const info = gitInfo(cd);
    if (info)
        ensureExcluded(info);
    // Reuse an existing sandbox as it is.
    if (isWorktreeRoot(root)) {
        if (info)
            assertOwnWorktree(root, info);
        return { cwd: worktreeCwd(root, info ? info.prefix : ''), root, mode: 'worktree' };
    }
    if (isDir(root) && !isEmptyDir(root)) {
        return copyResult(cd, root);
    }
    if (info && info.hasHead) {
        fs.mkdirSync(path.dirname(root), { recursive: true });
        // Drop a stale registration left behind when a sandbox folder was deleted by hand.
        tryGit(info.toplevel, ['worktree', 'prune']);
        git(info.toplevel, ['worktree', 'add', '--detach', root, 'HEAD']);
        return { cwd: worktreeCwd(root, info.prefix), root, mode: 'worktree' };
    }
    // Checked before anything is written, so a refusal leaves no half-made sandbox.
    assertCopySize(cd, limit(opts?.maxFiles, DEFAULT_MAX_FILES), limit(opts?.maxBytes, DEFAULT_MAX_BYTES));
    copyInto(cd, root);
    return copyResult(cd, root);
}
function removeMemberSandbox(roomCd, member) {
    assertMember(member);
    const cd = path.resolve(roomCd);
    const root = path.resolve(sandboxRoot(cd, member));
    assertNoLinks(cd, root);
    if (!fs.existsSync(root))
        return;
    if (isWorktreeRoot(root) && isDir(cd)) {
        tryGit(cd, ['worktree', 'remove', '--force', root]);
        // If git could not remove it (locked file, broken pointer), delete the folder ourselves.
        if (fs.existsSync(root))
            fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
        tryGit(cd, ['worktree', 'prune']);
        return;
    }
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
}
function archiveStamp(now) {
    // 2026-11-14T03:04:05.678Z -> 20261114-030405
    return now.toISOString().replace(/\.\d+Z$/, '').replace(/[-:]/g, '').replace('T', '-');
}
function oneLine(err) {
    const text = err instanceof Error ? String(err.stderr || '').trim() || err.message : String(err);
    const flat = text.replace(/\s+/g, ' ').trim();
    return flat.length > 200 ? flat.slice(0, 197) + '...' : flat || 'unknown reason';
}
function renameWithRetry(from, to) {
    let lastErr;
    for (let attempt = 0; attempt < 5; attempt++) {
        try {
            fs.renameSync(from, to);
            return;
        }
        catch (err) {
            lastErr = err;
            const code = err.code;
            if (code !== 'EPERM' && code !== 'EBUSY' && code !== 'EACCES')
                break;
            Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50 * (attempt + 1));
        }
    }
    throw lastErr;
}
/**
 * Puts a removed member's sandbox away under `<roomCd>/.room/.archive/<member>-<timestamp>/`. Nothing is ever
 * deleted: a worktree is moved with `git worktree move` (so git keeps tracking it), a copy is renamed. A folder that
 * cannot be moved (a file in it is open, the worktree is locked) is left where it is, and the result says so.
 * Returns undefined when the member has no sandbox folder.
 */
function archiveMemberSandbox(roomCd, member, now = new Date()) {
    assertMember(member);
    const cd = path.resolve(roomCd);
    const root = path.resolve(sandboxRoot(cd, member));
    const archiveDir = path.join(cd, ROOM_DIR, ARCHIVE_DIR);
    assertNoLinks(cd, root);
    if (isLink(archiveDir))
        throw new Error(`Refusing to use a linked sandbox path: ${archiveDir}`);
    if (!fs.existsSync(root))
        return undefined;
    const mode = isWorktreeRoot(root) ? 'worktree' : 'copy';
    const stamp = archiveStamp(now);
    let dest = path.join(archiveDir, `${member}-${stamp}`);
    for (let n = 2; fs.existsSync(dest); n++)
        dest = path.join(archiveDir, `${member}-${stamp}-${n}`);
    try {
        fs.mkdirSync(archiveDir, { recursive: true });
        if (mode === 'worktree')
            git(cd, ['worktree', 'move', root, dest]);
        else
            renameWithRetry(root, dest);
    }
    catch (err) {
        return { mode, path: root, moved: false, reason: oneLine(err) };
    }
    return { mode, path: dest, moved: true };
}
//# sourceMappingURL=room-sandbox.js.map