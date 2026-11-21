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
exports.MOVE_IN_PROGRESS_FILE = exports.MOVE_MARKER_FILE = exports.LEGACY = void 0;
exports.oldVariableProblems = oldVariableProblems;
exports.refuseOldVariables = refuseOldVariables;
exports.assertNoOldVariables = assertNoOldVariables;
exports.withoutFormerVariables = withoutFormerVariables;
exports.stateConflictMessage = stateConflictMessage;
exports.migrateLegacyState = migrateLegacyState;
exports.convertLegacyRecord = convertLegacyRecord;
/**
 * MIGRATION MODULE: the only place in this repository that spells the engine's former name.
 *
 * The engine is called Callmesh. Nothing accepts the old command, the old variables, the old tool names or the old state folder
 * as another name for it. What lives here is what a machine that ran the engine under its former name needs, once:
 *
 *   1. a one-line notice, on stderr, for each environment variable still set under the old prefix (the engine does not read it);
 *   2. the one-time move of the saved state folder from the old default place to the new one, verified byte for byte, and a refusal
 *      to start when both folders exist and nothing says which is current;
 *   3. the conversion, on load, of saved records that stored the old name in a key or a path the engine reads back;
 *   4. the hash domains of room ledgers written before the rename: a ledger is chained from a hash whose input names the
 *      engine, so a ledger that was written under the old name can only be verified with that spelling.
 *
 * A test searches every tracked file for the old name and fails if it is found anywhere but in this file.
 */
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
/** The former spellings. */
exports.LEGACY = {
    envPrefix: 'CLI_ROUTE_',
    stateFolder: '.cli-route',
    /** The start of a room ledger's first hash, for a room written without a genesis record */
    roomHashDomain: 'cli-route-room:',
    /** The start of a room ledger's first hash, for a room written with a version 3 genesis record */
    roomHashDomainV3: 'cli-route-room-v3:',
};
const NEW_ENV_PREFIX = 'CALLMESH_';
const NEW_STATE_FOLDER = '.callmesh';
/** Written inside the new state folder after a move: where it came from, when and how. */
exports.MOVE_MARKER_FILE = 'moved-from-former-name.json';
// ---------------------------------------------------------------------------------------------------------------
// 1. old variables
/**
 * One line for every variable set under the old prefix whose new-prefix twin is not set: the old variable, and the exact new name
 * to set. The value is never read into the line. A variable whose twin is set is ignored without comment: the new one is used.
 */
function oldVariableProblems(env = process.env) {
    const lines = [];
    for (const key of Object.keys(env).sort()) {
        if (!key.toUpperCase().startsWith(exports.LEGACY.envPrefix))
            continue;
        const next = NEW_ENV_PREFIX + key.slice(exports.LEGACY.envPrefix.length).toUpperCase();
        if (env[next] !== undefined)
            continue;
        lines.push(`callmesh: refusing to start: ${key} is set but is no longer read; set ${next} instead.`);
    }
    return lines;
}
/**
 * A setting under the old name must never be dropped silently (an old API key or token dropped would leave a server open with
 * nobody having decided that). Before anything starts, a process with such a variable prints the lines and exits non-zero.
 */
function refuseOldVariables(env = process.env, write = (l) => process.stderr.write(l + '\n'), exit = (c) => process.exit(c)) {
    const lines = oldVariableProblems(env);
    if (!lines.length)
        return;
    for (const line of lines)
        write(line);
    exit(1);
}
/** The same check for a library caller that starts something: throws one error naming every variable, with no values. */
function assertNoOldVariables(env = process.env) {
    const lines = oldVariableProblems(env);
    if (lines.length)
        throw new Error(lines.join('\n'));
}
/** An environment without any variable of the old prefix: what an engine-started child is handed, so a leftover never reaches it. */
function withoutFormerVariables(env) {
    return Object.fromEntries(Object.entries(env).filter(([k]) => !k.toUpperCase().startsWith(exports.LEGACY.envPrefix)));
}
/** Written first in the destination of a copy: the move has begun and is not finished. A folder carrying only this is not trusted. */
exports.MOVE_IN_PROGRESS_FILE = 'move-in-progress.json';
/** What a source folder is renamed to before it is removed; removed last, after the final marker. */
const TOMBSTONE_PREFIX = `${exports.LEGACY.stateFolder}.moved-`;
function listFiles(dir, base = dir) {
    const out = [];
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory())
            out.push(...listFiles(full, base));
        else if (entry.isFile())
            out.push(path.relative(base, full).split(path.sep).join('/'));
    }
    return out.sort();
}
const digest = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
/**
 * Every file of the source is in the destination, byte for byte, and nothing else is: the keys, the auth-enforcement marker, the
 * room ledgers (which hold every grant and revocation) and the rest. Returns what did not match, empty when all arrived.
 */
function mismatches(from, to, ignore) {
    const bad = [];
    const src = listFiles(from);
    const dst = listFiles(to).filter((f) => !ignore.includes(f));
    for (const rel of src) {
        const a = path.join(from, ...rel.split('/'));
        const b = path.join(to, ...rel.split('/'));
        if (!fs.existsSync(b))
            bad.push(`${rel} is missing`);
        else if (digest(a) !== digest(b))
            bad.push(`${rel} differs`);
    }
    for (const rel of dst)
        if (!src.includes(rel))
            bad.push(`${rel} is not in the former folder`);
    return bad;
}
/** Every file of a folder with its size: what a copy records before it starts, so a redo can tell the source is still whole. */
function manifestOf(dir) {
    return listFiles(dir).map((rel) => ({ rel, size: fs.statSync(path.join(dir, ...rel.split('/'))).size }));
}
function writeJson(file, value) {
    const tmp = `${file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(value, null, 2), 'utf8');
    fs.renameSync(tmp, file);
}
/**
 * The text printed when both state folders exist and the new one carries no record of having been moved from the old one. The
 * engine never chooses between two folders and never merges them: which one holds the real keys and grants is the operator's call.
 */
function stateConflictMessage(to, from) {
    return (`callmesh: refusing to start: two state folders exist, ${to} and ${from} (the former default), and ${to} carries no record of having been moved from the other. ` +
        `Callmesh will not choose between them or merge them. Resolve it one of two ways: set CALLMESH_STATE_DIR to the folder you want to use, ` +
        `or remove or rename the folder you do not want.`);
}
/**
 * The saved state, on start, when no explicit state folder is set:
 *  - only the old folder exists: move it. Rename it when the system allows; otherwise write a "move in progress" marker in the
 *    destination first, copy, verify every file byte for byte (a lost or altered key or enforcement marker is a failed move: the
 *    destination is removed, the source kept and the process refuses to start), mark the copy verified, rename the source to a
 *    tombstone name, write the final marker, and remove the tombstone last;
 *  - both exist and the new one carries the final marker: the move finished; use the new folder, say the old one can be deleted;
 *  - both exist and the new one carries only the "in progress" marker: a copy marked verified is the trusted one and is never
 *    deleted (what is left of the source goes and the move is finished); an unverified one is redone, but only from a source whose
 *    files and sizes still match the list the marker recorded when the copy began, otherwise the process refuses and names what is missing;
 *  - both exist and the new one carries no marker: refuse (throws). Never chosen for the operator, never merged.
 * An explicit CALLMESH_STATE_DIR is used as given and none of this runs.
 */
function migrateLegacyState(opts = {}) {
    const env = opts.env ?? process.env;
    if (opts.home === undefined && (process.env.NODE_TEST_CONTEXT || process.env.CALLMESH_FORBID_DEFAULT_STATE === '1') && !env[NEW_ENV_PREFIX + 'STATE_DIR']) {
        throw new Error('The saved state of the user profile was reached under test: no state folder and no home folder were given.');
    }
    const home = opts.home ?? os.homedir();
    const write = opts.write ?? ((l) => process.stderr.write(l + '\n'));
    const stamp = () => (opts.now ? opts.now() : new Date()).toISOString();
    if (env[NEW_ENV_PREFIX + 'STATE_DIR'])
        return { action: 'explicit_state_dir' };
    const to = path.join(home, NEW_STATE_FOLDER);
    const from = path.join(home, exports.LEGACY.stateFolder);
    const hasOld = fs.existsSync(from);
    const hasNew = fs.existsSync(to);
    const finalMarker = path.join(to, exports.MOVE_MARKER_FILE);
    const progressMarker = path.join(to, exports.MOVE_IN_PROGRESS_FILE);
    const finish = (method) => {
        writeJson(finalMarker, { from, to, method, at: stamp() });
        try {
            fs.unlinkSync(progressMarker);
        }
        catch { /* none */ }
    };
    const leftovers = () => {
        try {
            return fs.readdirSync(home).filter((n) => n.startsWith(TOMBSTONE_PREFIX)).map((n) => path.join(home, n));
        }
        catch {
            return [];
        }
    };
    /** Last step of every move: the tombstones (what is left of the source) go only after the final marker is written. */
    const removeLeftovers = () => {
        for (const t of leftovers())
            fs.rmSync(t, { recursive: true, force: true });
    };
    /**
     * The destination is a verified copy. Whatever is left of the source is set aside by one rename to a tombstone name (so a
     * half-deleted source is never mistaken for an intact one), the final marker is written, and the tombstone is removed last.
     */
    const finishVerified = () => {
        if (fs.existsSync(from)) {
            let tomb = `${from}.moved-${stamp().replace(/[-:.]/g, '')}`;
            if (fs.existsSync(tomb))
                tomb += `-${process.pid}`;
            try {
                fs.renameSync(from, tomb);
            }
            catch {
                // the system refuses to rename it (the same refusal that sent the move to the copy path): remove it in place. This is
                // safe because the progress marker already says verified, so a stop midway leaves a destination that is trusted as it is.
                fs.rmSync(from, { recursive: true, force: true });
            }
        }
        finish('copied');
        removeLeftovers();
        return { action: 'copied', from, to };
    };
    const readProgress = () => {
        try {
            const m = JSON.parse(fs.readFileSync(progressMarker, 'utf8'));
            const source = Array.isArray(m.source) ? m.source.filter((e) => e && typeof e.rel === 'string' && typeof e.size === 'number') : undefined;
            return { verified: m.verified === true, source };
        }
        catch {
            return { verified: false };
        }
    };
    const copyMove = () => {
        const source = manifestOf(from);
        fs.mkdirSync(to, { recursive: true });
        writeJson(progressMarker, { from, to, at: stamp(), verified: false, source });
        try {
            fs.cpSync(from, to, { recursive: true, force: true });
            const bad = mismatches(from, to, [exports.MOVE_IN_PROGRESS_FILE]);
            if (bad.length)
                throw new Error(`the copy does not match the original: ${bad.slice(0, 8).join('; ')}`);
        }
        catch (err) {
            try {
                fs.rmSync(to, { recursive: true, force: true });
            }
            catch { /* the marker still says it is not to be trusted */ }
            throw new Error(`callmesh: refusing to start: the saved state could not be moved from ${from} to ${to}: ${err instanceof Error ? err.message : String(err)}. The former folder is untouched and the new one was not kept.`);
        }
        writeJson(progressMarker, { from, to, at: stamp(), verified: true, source });
        return finishVerified();
    };
    if (!hasOld && !hasNew)
        return { action: 'none' };
    if (!hasOld) {
        // the source is gone: a verified copy is finished; an unverified one cannot be checked
        if (fs.existsSync(progressMarker)) {
            if (!readProgress().verified)
                throw new Error(`callmesh: refusing to start: ${to} is the unfinished result of a move and the folder it was copied from is gone, so it cannot be checked. Restore the former folder, or remove ${to} if it holds nothing you need.`);
            return finishVerified();
        }
        if (fs.existsSync(finalMarker))
            removeLeftovers();
        return { action: 'none' };
    }
    if (!hasNew) {
        try {
            fs.renameSync(from, to);
        }
        catch {
            return copyMove(); // another volume, or the system refuses a rename
        }
        finish('renamed');
        return { action: 'moved', from, to };
    }
    // both exist
    if (fs.existsSync(finalMarker)) {
        removeLeftovers();
        const line = `callmesh: the former state folder ${from} was already moved to ${to}; it can be deleted.`;
        write(line);
        return { action: 'already_moved', from, to, line };
    }
    if (fs.existsSync(progressMarker)) {
        const progress = readProgress();
        // a verified copy is the trusted one and is never deleted: only what is left of the source goes
        if (progress.verified)
            return finishVerified();
        // not verified: redo the copy, but only from a source that is still what it was when the copy began
        if (!progress.source) {
            throw new Error(`callmesh: refusing to start: a move to ${to} was interrupted before it was verified and cannot be redone: the marker holds no record of what the former folder held, so ${from} cannot be checked. Nothing was deleted. Set CALLMESH_STATE_DIR to the folder you want to use, or remove or rename the one you do not want.`);
        }
        const current = new Map(manifestOf(from).map((e) => [e.rel, e.size]));
        const problems = [];
        for (const e of progress.source) {
            if (!current.has(e.rel))
                problems.push(`${e.rel} is missing`);
            else if (current.get(e.rel) !== e.size)
                problems.push(`${e.rel} has a different size`);
        }
        const known = new Set(progress.source.map((e) => e.rel));
        for (const rel of current.keys())
            if (!known.has(rel))
                problems.push(`${rel} was not there when the move began`);
        if (problems.length) {
            throw new Error(`callmesh: refusing to start: a move to ${to} was interrupted before it was verified and cannot be redone, because the former folder ${from} is no longer complete: ${problems.slice(0, 8).join('; ')}. Nothing was deleted. Restore the former folder, or set CALLMESH_STATE_DIR to the folder you want to use.`);
        }
        fs.rmSync(to, { recursive: true, force: true });
        return copyMove();
    }
    throw new Error(stateConflictMessage(to, from));
}
// ---------------------------------------------------------------------------------------------------------------
// 3. saved records
const OLD_STATE_SEGMENT = /([\\/])\.cli-route(?=[\\/]|$)/g;
/**
 * A saved record as the engine reads it back: a key under the old variable prefix becomes the new one, and a path that goes
 * through the old state folder goes through the new one. Everything else is left as it is. Run on load, it is safe to repeat.
 */
function convertLegacyRecord(value) {
    if (typeof value === 'string') {
        // a variable name stored as a value (the list of an environment's keys in a saved binding), or a path through the old folder
        if (/^CLI_ROUTE_[A-Z0-9_]+$/.test(value))
            return (NEW_ENV_PREFIX + value.slice(exports.LEGACY.envPrefix.length));
        return value.replace(OLD_STATE_SEGMENT, `$1${NEW_STATE_FOLDER}`);
    }
    if (Array.isArray(value))
        return value.map((v) => convertLegacyRecord(v));
    if (value && typeof value === 'object') {
        const out = {};
        for (const [k, v] of Object.entries(value)) {
            const key = k.startsWith(exports.LEGACY.envPrefix) ? NEW_ENV_PREFIX + k.slice(exports.LEGACY.envPrefix.length) : k;
            if (key !== k && Object.prototype.hasOwnProperty.call(value, key))
                continue; // the new key is already there: it wins
            out[key] = convertLegacyRecord(v);
        }
        return out;
    }
    return value;
}
//# sourceMappingURL=legacy-name.js.map