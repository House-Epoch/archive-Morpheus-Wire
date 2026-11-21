#!/usr/bin/env node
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
exports.CHECKPOINTS = void 0;
exports.fakeCliArgs = fakeCliArgs;
exports.parseFakeCliArgs = parseFakeCliArgs;
/**
 * FakeCliBinary: a stand-in agent CLI for the keyless eval suite. No model, no key, no network.
 *
 * It reads its prompt (stdin, or --prompt-file), waits, and prints a reply. Every behaviour a case needs is a flag:
 *
 *   --reply <text>          what to print (default: "fake-ok")
 *   --echo                  append "prompt-bytes=<n> prompt-chars=<n>" to the reply
 *   --delay-ms <n>          wait n ms before replying
 *   --crash <code>          after the delay, print a partial line on stderr and exit with <code> (no reply)
 *   --hang                  never reply and never exit (until killed)
 *   --oversize-bytes <n>    print n bytes of 'x' instead of the reply (one line, then a newline)
 *   --children <n>          start n child processes that hang (a writer tree; they die with the tree only)
 *   --control-dir <dir>     where checkpoints are signalled (required by --pause-at)
 *   --pause-at <name>       on reaching checkpoint <name>, write <dir>/<name>.reached and wait for <dir>/<name>.release
 *   --pid-dir <dir>         write <dir>/<pid>.json = {pid, startMs, role} at start (the suite's orphan check reads it)
 *   --role <name>           a label written into the pid file
 *   --prompt-file <path>    read the prompt from a file instead of stdin
 *   --write-file <path>     after the reply checkpoint, append <reply> to <path> (a target write a case can count)
 *
 * Checkpoints, in order: start, prompt-read, before-reply, before-write, done.
 * Exit code 0 after a reply. Flags may also come as JSON in the env var FAKE_CLI_CONTROL.
 */
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
exports.CHECKPOINTS = ['start', 'prompt-read', 'before-reply', 'before-write', 'done'];
/** Turns controls into argv for the fake binary. */
function fakeCliArgs(c) {
    const a = [];
    if (c.reply !== undefined)
        a.push('--reply', c.reply);
    if (c.echo)
        a.push('--echo');
    if (c.delayMs !== undefined)
        a.push('--delay-ms', String(c.delayMs));
    if (c.crash !== undefined)
        a.push('--crash', String(c.crash));
    if (c.hang)
        a.push('--hang');
    if (c.oversizeBytes !== undefined)
        a.push('--oversize-bytes', String(c.oversizeBytes));
    if (c.children !== undefined)
        a.push('--children', String(c.children));
    if (c.controlDir)
        a.push('--control-dir', c.controlDir);
    if (c.pauseAt)
        a.push('--pause-at', c.pauseAt);
    if (c.pidDir)
        a.push('--pid-dir', c.pidDir);
    if (c.role)
        a.push('--role', c.role);
    if (c.promptFile)
        a.push('--prompt-file', c.promptFile);
    if (c.writeFile)
        a.push('--write-file', c.writeFile);
    return a;
}
function parseFakeCliArgs(argv, envJson) {
    const c = envJson ? JSON.parse(envJson) : {};
    for (let i = 0; i < argv.length; i++) {
        const k = argv[i];
        const v = () => {
            const next = argv[++i];
            if (next === undefined)
                throw new Error(`fake-cli: ${k} needs a value`);
            return next;
        };
        switch (k) {
            case '--reply':
                c.reply = v();
                break;
            case '--echo':
                c.echo = true;
                break;
            case '--delay-ms':
                c.delayMs = Number(v());
                break;
            case '--crash':
                c.crash = Number(v());
                break;
            case '--hang':
                c.hang = true;
                break;
            case '--oversize-bytes':
                c.oversizeBytes = Number(v());
                break;
            case '--children':
                c.children = Number(v());
                break;
            case '--control-dir':
                c.controlDir = v();
                break;
            case '--pause-at':
                c.pauseAt = v();
                break;
            case '--pid-dir':
                c.pidDir = v();
                break;
            case '--role':
                c.role = v();
                break;
            case '--prompt-file':
                c.promptFile = v();
                break;
            case '--write-file':
                c.writeFile = v();
                break;
            default:
                // unknown flags are ignored: a driver may pass its own (model, session, ...)
                break;
        }
    }
    return c;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function readStdin() {
    if (process.stdin.isTTY)
        return '';
    const chunks = [];
    return new Promise((resolve) => {
        process.stdin.on('data', (d) => chunks.push(d));
        process.stdin.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
        process.stdin.on('error', () => resolve(Buffer.concat(chunks).toString('utf8')));
    });
}
async function checkpoint(c, name) {
    if (!c.pauseAt || c.pauseAt !== name || !c.controlDir)
        return;
    const reached = path.join(c.controlDir, `${name}.reached`);
    const release = path.join(c.controlDir, `${name}.release`);
    fs.writeFileSync(reached, JSON.stringify({ pid: process.pid, at: Date.now() }));
    while (!fs.existsSync(release))
        await sleep(5);
}
async function main() {
    const c = parseFakeCliArgs(process.argv.slice(2), process.env.FAKE_CLI_CONTROL);
    const startMs = Date.now();
    if (c.pidDir) {
        fs.mkdirSync(c.pidDir, { recursive: true });
        fs.writeFileSync(path.join(c.pidDir, `${process.pid}.json`), JSON.stringify({ pid: process.pid, startMs, role: c.role ?? 'agent' }));
    }
    for (let i = 0; i < (c.children ?? 0); i++) {
        const child = (0, child_process_1.spawn)(process.execPath, [__filename, '--hang', '--role', `${c.role ?? 'agent'}-child`, ...(c.pidDir ? ['--pid-dir', c.pidDir] : [])], {
            stdio: 'ignore',
            windowsHide: true,
        });
        child.unref();
    }
    await checkpoint(c, 'start');
    const prompt = c.promptFile ? fs.readFileSync(c.promptFile, 'utf8') : await readStdin();
    await checkpoint(c, 'prompt-read');
    if (c.delayMs)
        await sleep(c.delayMs);
    if (c.hang) {
        // stay alive until killed; the interval keeps the event loop busy
        setInterval(() => { }, 1 << 30);
        return;
    }
    if (c.crash !== undefined) {
        process.stderr.write('fake-cli: crashing as asked\n');
        process.exit(c.crash);
    }
    await checkpoint(c, 'before-reply');
    let reply = c.reply ?? 'fake-ok';
    if (c.echo)
        reply += ` prompt-bytes=${Buffer.byteLength(prompt, 'utf8')} prompt-chars=${prompt.length}`;
    if (c.oversizeBytes !== undefined)
        reply = 'x'.repeat(c.oversizeBytes);
    await new Promise((r) => process.stdout.write(reply + '\n', () => r()));
    if (c.writeFile) {
        await checkpoint(c, 'before-write');
        fs.appendFileSync(c.writeFile, reply);
    }
    await checkpoint(c, 'done');
    if ((c.children ?? 0) === 0)
        process.exit(0);
    // with children the process stays: it is a writer tree that only a tree kill ends
    setInterval(() => { }, 1 << 30);
}
if (require.main === module) {
    main().catch((err) => {
        process.stderr.write(`fake-cli: ${err instanceof Error ? err.message : String(err)}\n`);
        process.exit(70);
    });
}
//# sourceMappingURL=fake-cli.js.map