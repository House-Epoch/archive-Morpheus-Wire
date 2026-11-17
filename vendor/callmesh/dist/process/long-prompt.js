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
exports.LONG_PROMPT_LIMIT_OTHER = exports.LONG_PROMPT_LIMIT_WIN32 = void 0;
exports.setLongPromptLimit = setLongPromptLimit;
exports.longPromptLimit = longPromptLimit;
exports.isLongPrompt = isLongPrompt;
exports.isCmdLauncher = isCmdLauncher;
exports.cutByLauncher = cutByLauncher;
exports.promptTooLongError = promptTooLongError;
exports.stagePromptFile = stagePromptFile;
exports.argumentOrPointer = argumentOrPointer;
exports.stageLongPrompt = stageLongPrompt;
const crypto = __importStar(require("node:crypto"));
const fs = __importStar(require("node:fs"));
const os = __importStar(require("node:os"));
const path = __importStar(require("node:path"));
/**
 * Windows refuses a command-line argument over about 32,000 characters (CreateProcess limit), so a long prompt is
 * never handed to a tool as an argument there. Other systems allow far more.
 */
exports.LONG_PROMPT_LIMIT_WIN32 = 24000;
exports.LONG_PROMPT_LIMIT_OTHER = 120000;
let limitOverride;
/** Tests only: pass a number to force the limit, or undefined to go back to the platform default. */
function setLongPromptLimit(limit) {
    limitOverride = limit;
}
/** The longest prompt, in characters, that may be passed as a command-line argument. */
function longPromptLimit() {
    if (limitOverride !== undefined)
        return limitOverride;
    const fromEnv = Number(process.env.CALLMESH_LONG_PROMPT_LIMIT);
    if (Number.isFinite(fromEnv) && fromEnv > 0)
        return Math.floor(fromEnv);
    return process.platform === 'win32' ? exports.LONG_PROMPT_LIMIT_WIN32 : exports.LONG_PROMPT_LIMIT_OTHER;
}
function isLongPrompt(text) {
    return text.length > longPromptLimit();
}
/** True when the tool is started through a Windows .cmd/.bat launcher, where cmd.exe cuts an argument at its first line break. */
function isCmdLauncher(launcherPath) {
    return process.platform === 'win32' && /\.(cmd|bat)$/i.test(launcherPath || '');
}
/** True when this text must not travel as an argument through this launcher (it has a line break and cmd.exe would cut it). */
function cutByLauncher(text, launcherPath) {
    return isCmdLauncher(launcherPath) && /[\r\n]/.test(text);
}
function promptTooLongError(provider, length) {
    return new Error(`${provider} cannot receive a prompt this long (${length} characters, limit ${longPromptLimit()}): ` +
        'pass the material as a file path for the agent to read instead');
}
/**
 * Where a long prompt is written: a fresh folder created for this one prompt, with a name nobody can predict
 * (`mkdtemp`), owner-only where the platform supports it. A shared, predictable folder could be prepared by
 * another local user before the prompt is written.
 */
function promptDir() {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'callmesh-prompt-'));
    try {
        fs.chmodSync(dir, 0o700);
    }
    catch {
        /* not supported on this platform */
    }
    return dir;
}
/** Writes a prompt to a temp file (owner-only where the platform supports it). */
function stagePromptFile(text) {
    const dir = promptDir();
    const file = path.join(dir, `prompt-${crypto.randomUUID()}.txt`);
    fs.writeFileSync(file, text, { encoding: 'utf8', mode: 0o600, flag: 'wx' });
    return {
        path: file,
        cleanup: () => {
            try {
                fs.rmSync(dir, { recursive: true, force: true });
            }
            catch {
                /* a leftover temp file never fails the call */
            }
        },
    };
}
/**
 * For a tool that takes its prompt only as a command-line argument and has no file or standard-input route.
 * A prompt within the limit is returned as it is. A longer one is written to a file inside the agent's own
 * working folder, and the argument becomes one short line telling the agent to read that file and act on it.
 * That needs an agent that can read files: for a tools-off agent the prompt is refused before anything is spawned.
 * The file stays in the working folder as the record of what the agent was told.
 */
function argumentOrPointer(provider, text, opts) {
    // A prompt with a line break never travels as an argument through a .cmd/.bat launcher (cmd.exe would cut it at
    // the first line break), so it takes the pointer route whatever its length.
    if (!isLongPrompt(text) && !cutByLauncher(text, opts.launcherPath))
        return text;
    if (!opts.canReadFiles)
        throw promptTooLongError(provider, text.length);
    const dir = path.join(opts.cwd, '.callmesh-prompts');
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, `prompt-${crypto.randomUUID()}.md`);
    fs.writeFileSync(file, text, { encoding: 'utf8', mode: 0o600, flag: 'wx' });
    return (`Your full instructions for this turn are in the file "${file}". ` +
        'Read that whole file now, then do exactly what it says. Your reply is your answer to those instructions.');
}
/**
 * Decides how a prompt reaches a tool whose prompt is normally a command-line argument.
 * Short prompt: nothing to do (returns undefined). Long prompt and the tool can read a file: the file is written and
 * returned (the driver adds the tool's own file option and cleans up after the process ends). Long prompt and the
 * tool has no file or stdin route: throws before anything is spawned.
 */
function stageLongPrompt(provider, text, toolCanReadFile, opts = {}) {
    // A Windows .cmd/.bat launcher hands its arguments to cmd.exe, which cuts an argument at its first line break:
    // the tool then receives only the first line of the prompt (measured with muse.cmd: a prompt that started with
    // a system line arrived as that one line). A prompt with a line break therefore never travels as an argument
    // through such a launcher, whatever its length.
    const cut = cutByLauncher(text, opts.launcherPath);
    if (!isLongPrompt(text) && !cut)
        return undefined;
    if (!toolCanReadFile)
        throw promptTooLongError(provider, text.length);
    return stagePromptFile(text);
}
//# sourceMappingURL=long-prompt.js.map