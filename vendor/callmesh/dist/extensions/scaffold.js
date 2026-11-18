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
exports.scaffoldExtension = scaffoldExtension;
const state_root_1 = require("../process/state-root");
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const conformance_1 = require("./conformance");
const extension_loader_1 = require("./extension-loader");
const extension_manifest_1 = require("./extension-manifest");
function pascal(id) {
    return id
        .split('-')
        .filter(Boolean)
        .map((p) => p[0].toUpperCase() + p.slice(1))
        .join('');
}
function titleCase(id) {
    return id
        .split('-')
        .filter(Boolean)
        .map((p) => p[0].toUpperCase() + p.slice(1))
        .join(' ');
}
function fill(template, values) {
    // One pass over the template only: a value is never scanned again, so a value that itself contains a
    // placeholder cannot pull another value (or code) into the generated file.
    return template.replace(/__([A-Z_]+)__/g, (whole, key) => (Object.prototype.hasOwnProperty.call(values, key) ? values[key] : whole));
}
// The generated files use no backslashes and no template literals, so these templates need no escaping.
const RUNTIME_TEMPLATE = String.raw `'use strict';
/**
 * callmesh extension: __DISPLAY_COMMENT__ (id: __ID__)
 *
 * One driver for one command-line tool. Follow the playbook: run  callmesh extension playbook
 * Fill in SURVEY.md first, then adapt each "PLAYBOOK STEP n" comment below, then run:
 *   callmesh extension check __ID__          (static checks, starts nothing)
 *   callmesh extension check __ID__ --live   (real calls; every line must be PASS)
 *
 * This file is plain CommonJS with no build step. callmesh passes its whole export object in as 'api'.
 * Never edit the tool's own configuration files from this driver; use command-line flags only.
 */
const crypto = require('crypto');

const PROVIDER_ID = __ID_JSON__;
const DISPLAY_NAME = __DISPLAY_JSON__;
const BINARY = __BINARY_JSON__;

function createDriver(api) {
  // PLAYBOOK STEP 3: Find the binary. List the file names and the install locations per OS from SURVEY.md.
  // Slashes are fine on every OS. The version command must print one line starting with the version.
  const PATHS_SPEC = {
    provider: PROVIDER_ID,
    binaryNames: { win32: [BINARY + '.exe', BINARY + '.cmd', BINARY], posix: [BINARY] },
    knownPaths: {
      win32: [
        '%USERPROFILE%/.' + BINARY + '/bin/' + BINARY + '.exe',
        '%USERPROFILE%/.local/bin/' + BINARY + '.exe',
        '%APPDATA%/npm/' + BINARY + '.cmd',
      ],
      darwin: [
        '~/.' + BINARY + '/bin/' + BINARY,
        '~/.local/bin/' + BINARY,
        '/opt/homebrew/bin/' + BINARY,
        '/usr/local/bin/' + BINARY,
      ],
      linux: [
        '~/.' + BINARY + '/bin/' + BINARY,
        '~/.local/bin/' + BINARY,
        '/usr/local/bin/' + BINARY,
        '/usr/bin/' + BINARY,
      ],
    },
    versionArgs: ['--version'],
  };

  // PLAYBOOK STEP 9: Install and update commands per OS (from SURVEY.md). Leave a command null until it is verified.
  const INSTALL = { win32: null, posix: null }; // for example { executable: 'powershell.exe', args: ['-NoProfile', '-Command', 'irm https://example.com/install.ps1 | iex'] }
  const UPDATE_ARGS = ['update'];

  // PLAYBOOK STEP 7: The sign-in check. Use the tool's own status command, and make the signed-out test match
  // what the tool really prints when signed out. The check is only trusted when a live call agrees (check auth-truth).
  const AUTH_STATUS_ARGS = ['auth', 'status'];
  const SIGNED_OUT = /not (logged|signed) in|unauthenticated|not authenticated|please (log ?in|sign ?in)/i;

  // PLAYBOOK STEP 9: The sign-in command that opens the browser.
  const LOGIN_ARGS = ['login'];

  // PLAYBOOK STEP 6: How the tool reports the session id it issued. Most tools print it; a few do not.
  // Replace this pattern with the real one from the captured output in SURVEY.md.
  const SESSION_ID_PATTERN = /session[ _-]?id[:= "]+([A-Za-z0-9_-]{8,})/i;

  // PLAYBOOK STEP 5: Read the answer. Plain text on stdout is the answer here. If the tool has a machine-readable
  // format (JSON lines), parse it instead: join answer pieces, and never include reasoning or bookkeeping lines.
  function extractAnswer(stdout, stderr) {
    const text = String(stdout || '').trim();
    return text || String(stderr || '').trim();
  }

  function findSessionId(stdout, stderr) {
    const match = SESSION_ID_PATTERN.exec(String(stdout || '') + '\n' + String(stderr || ''));
    return match ? match[1] : undefined;
  }

  function resolveCwd(build, turn) {
    return turn.cwd || build.cd || build.cwd || process.cwd();
  }

  // PLAYBOOK STEP 4: The one-off command. Adapt the flags to SURVEY.md: headless/print flag, model flag, prompt
  // delivery (argument or stdin), output format flag.
  // PLAYBOOK STEP 8: Permission, extra-directory, tools-off and MCP flags go in here too (see the lines marked STEP 8).
  function commonArgs(build, turn) {
    const args = [];
    if (build.model) args.push('--model', build.model); // PLAYBOOK STEP 4: the model flag
    // PLAYBOOK STEP 8: for example, for each turn.allowedDirs entry: args.push('--add-dir', dir)
    // PLAYBOOK STEP 8: for example, if build.toolless: args.push('--no-tools')
    // PLAYBOOK STEP 8: for example, if bypassAllowed(build) (src/process/access.ts): args.push('--yes')
    if (build.extraArgs && build.extraArgs.length) args.push.apply(args, build.extraArgs);
    return args;
  }

  // PLAYBOOK STEP 4: declare how a prompt reaches the tool (contract R9). promptRoute is 'argv' (the prompt is a command-line
  // argument), 'file' (a long prompt goes in a file the tool reads) or 'stdin'. maxArgvChars is the longest argument
  // you allow (24000 on Windows); systemOnArgv is true when the system instruction is itself an argument.
  function deliveryLimit(launcherPath) {
    return { promptRoute: 'argv', maxArgvChars: process.platform === 'win32' ? 24000 : 120000, systemOnArgv: false, launcherPath: launcherPath };
  }

  function buildSingleCallCommand(binaryPath, build, turn) {
    const args = commonArgs(build, turn);
    // The one-off call sends the system instruction and the prompt together (fullPromptEnvelope).
    // PLAYBOOK STEP 4: use a real system-prompt flag instead when the tool has one.
    args.push('-p', turn.fullPromptEnvelope); // PLAYBOOK STEP 4: the print flag; pass the prompt on stdin instead if the tool reads it there
    return { executable: binaryPath, args: args, cwd: resolveCwd(build, turn), env: build.env };
  }

  function buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId) {
    const args = [];
    // PLAYBOOK STEP 6: turn 2 and later resume the session the tool issued. Check this flag against the
    // tool's help for its resume command, and never reuse a flag the resume command rejects.
    if (turn.turnNumber > 1 && providerSessionId) args.push('--resume', providerSessionId);
    args.push.apply(args, commonArgs(build, turn));
    // Turn 1 carries the system instruction once. Turn 2 and later carry only the new input; the session holds the rest.
    args.push('-p', turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia);
    return { executable: binaryPath, args: args, cwd: resolveCwd(build, turn), env: build.env };
  }

  function run(cmd, build, input) {
    return api.runSupervisedSingleProcess({
      executable: cmd.executable,
      args: cmd.args,
      cwd: cmd.cwd,
      env: cmd.env,
      stdinText: cmd.stdinText,
      timeoutMs: build.timeoutMs,
      signal: input.signal,
      onStdout: input.onStdoutChunk,
      onStderr: input.onStderrChunk,
    });
  }

  function toResult(build, mode, turn, cmd, proc, providerSessionId, processKilled) {
    return {
      provider: PROVIDER_ID,
      buildId: build.id,
      mode: mode,
      turnNumber: turn.turnNumber,
      text: extractAnswer(proc.stdout, proc.stderr),
      rawStdout: proc.stdout,
      rawStderr: proc.stderr,
      events: [],
      providerSessionId: providerSessionId,
      exitCode: proc.exitCode,
      durationMs: proc.durationMs,
      processKilled: processKilled,
      mediaFiles: turn.mediaFiles,
      grantedDirs: turn.allowedDirs,
      commandSpec: { executable: cmd.executable, args: cmd.args, cwd: cmd.cwd },
    };
  }

  async function discover(customBinaryPath) {
    return api.locateProviderBinary(PATHS_SPEC, customBinaryPath);
  }

  async function binaryOrName(binaryPath) {
    return binaryPath || (await discover()).binaryPath || BINARY;
  }

  const driver = {
    provider: PROVIDER_ID,
    displayName: DISPLAY_NAME,
    confinement: 'folder-only',
    mcpCapable: false, // PLAYBOOK STEP 8: true only when the tool can load MCP servers per call without touching its own config

    discover: discover,

    async install(onProgress) {
      const cmd = process.platform === 'win32' ? INSTALL.win32 : INSTALL.posix;
      if (!cmd) {
        return { success: false, output: 'No install command is set for ' + DISPLAY_NAME + ' on this OS (PLAYBOOK STEP 9). Install it by hand.' };
      }
      if (onProgress) onProgress('[' + PROVIDER_ID + '] Installing ' + DISPLAY_NAME + '...');
      const res = await api.runSupervisedSingleProcess({ executable: cmd.executable, args: cmd.args, timeoutMs: 180000 });
      return { success: res.exitCode === 0, output: (res.stdout + '\n' + res.stderr).trim() };
    },

    async update(binaryPath, onProgress) {
      const bin = await binaryOrName(binaryPath);
      if (onProgress) onProgress('[' + PROVIDER_ID + '] Running ' + UPDATE_ARGS.join(' ') + '...');
      const res = await api.runSupervisedSingleProcess({ executable: bin, args: UPDATE_ARGS, timeoutMs: 120000 });
      const output = (res.stdout + '\n' + res.stderr).trim();
      const lower = output.toLowerCase();
      const alreadyUpToDate = lower.includes('already') || lower.includes('up to date') || lower.includes('up-to-date') || lower.includes('latest');
      return { success: res.exitCode === 0 || alreadyUpToDate, alreadyUpToDate: alreadyUpToDate, output: output };
    },

    async checkAuth(binaryPath) {
      const bin = await binaryOrName(binaryPath);
      const res = await api.runSupervisedSingleProcess({ executable: bin, args: AUTH_STATUS_ARGS, timeoutMs: 15000 });
      const output = (res.stdout + '\n' + res.stderr).trim();
      return { authenticated: res.exitCode === 0 && !SIGNED_OUT.test(output), detail: output };
    },

    async loginWithBrowser(binaryPath, options) {
      const bin = await binaryOrName(binaryPath);
      const o = options || {};
      return api.runScriptedBrowserLogin({
        provider: PROVIDER_ID,
        executable: bin,
        args: LOGIN_ARGS,
        openBrowser: o.openBrowser,
        onAuthPrompt: o.onAuthPrompt,
        onProgress: o.onProgress,
      });
    },

    deliveryLimit: deliveryLimit,
    buildSingleCallCommand: buildSingleCallCommand,
    buildConversationalTurnCommand: buildConversationalTurnCommand,

    async executeSingleCall(build, turn, input) {
      const discovery = await discover(build.binaryPath);
      const binaryPath = discovery.binaryPath || build.binaryPath || BINARY;
      const cmd = buildSingleCallCommand(binaryPath, build, turn);
      const proc = await run(cmd, build, input);
      return toResult(build, 'single-call', Object.assign({}, turn, { turnNumber: 1 }), cmd, proc, findSessionId(proc.stdout, proc.stderr), proc.killedCleanly);
    },

    createSession(build) {
      let providerSessionId = ''; // the tool issues it on turn 1 (PLAYBOOK STEP 6)
      let turnCount = 0;
      let closed = false;
      const sessionId = PROVIDER_ID + '-session-' + crypto.randomUUID();
      return {
        sessionId: sessionId,
        provider: PROVIDER_ID,
        build: build,
        getProviderSessionId() {
          return providerSessionId || undefined;
        },
        getTurnCount() {
          return turnCount;
        },
        hydrateState(id, count) {
          providerSessionId = id;
          turnCount = count;
        },
        isClosed() {
          return closed;
        },
        async sendTurn(turn, input) {
          if (closed) throw new Error('Conversational session ' + sessionId + ' is already closed.');
          const discovery = await discover(build.binaryPath);
          const binaryPath = discovery.binaryPath || build.binaryPath || BINARY;
          const cmd = buildConversationalTurnCommand(binaryPath, build, turn, providerSessionId);
          const proc = await run(cmd, build, input);
          const issued = findSessionId(proc.stdout, proc.stderr);
          if (issued) providerSessionId = issued;
          turnCount++;
          return toResult(build, 'conversational', turn, cmd, proc, providerSessionId || undefined, false);
        },
        async close() {
          closed = true;
        },
      };
    },
  };
  return driver;
}

module.exports = { createDriver };
`;
const SURVEY_TEMPLATE = `# Survey: __DISPLAY_NAME__ (id: __ID__, binary: __BINARY__)

Fill this in by running the tool itself (\`__BINARY__ --help\` and each subcommand's \`--help\`). Record facts you saw, not guesses.
Playbook: run \`callmesh extension playbook\`. Leave nothing blank: write "none" or "not possible" when that is the true answer.

## Headless run (Step 4)
- [ ] Headless / print flag:
- [ ] How the prompt goes in (argument or stdin):
- [ ] Output formats, and which one is machine-readable:
- [ ] Real captured output for the prompt "Reply with exactly: ROUTE-OK" (paste it; it becomes a test fixture in Step 5):

\`\`\`
\`\`\`

## Conversations (Step 6)
- [ ] How a session is resumed (flag or subcommand, and its own help text):
- [ ] Who issues the session id (the tool, or you pass one in):
- [ ] Flags that the resume command rejects (check the resume command's own help):

## Flags (Steps 4 and 8)
- [ ] Model flag:
- [ ] Working-directory flag (or: it uses the process working directory):
- [ ] Extra-directory flag:
- [ ] Permission / auto-approve flags:
- [ ] How to switch tools off (if possible):
- [ ] How to load MCP servers per call (if possible):

## Sign-in (Steps 7 and 9)
- [ ] Command that reports sign-in:
- [ ] What it prints when signed out (paste it):
- [ ] What it prints when signed in (paste it):
- [ ] Sign-in command:
- [ ] Where sign-in is stored (never edit this from the driver):

## Install and update (Steps 3 and 9)
- [ ] Install command, Windows:
- [ ] Install command, macOS:
- [ ] Install command, Linux:
- [ ] Update command:
- [ ] Install locations, Windows:
- [ ] Install locations, macOS:
- [ ] Install locations, Linux:
- [ ] Version command and what it prints:
`;
const BUILTIN_DRIVER_TEMPLATE = String.raw `import { isolationArgs, isolationEnv } from '../../process/isolation.js';
import * as crypto from 'crypto';
import {
  CallingBuild,
  ExecutionResult,
  MaintenanceOptions,
  PreparedTurn,
  ProviderDiscoveryResult,
  TurnInput,
} from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, ProviderSessionDriver } from '../provider-contract';
import { longPromptLimit } from '../../process/long-prompt.js';
import { CandidatePathsSpec, locateProviderBinary } from '../../maintenance/binary-locator';
import { runScriptedBrowserLogin } from '../../maintenance/browser-launcher';
import { runSupervisedSingleProcess } from '../../process/process-supervisor';

/*
 * __DISPLAY_COMMENT__ driver (id: __ID__). Follow docs/EXTENSION-PLAYBOOK.md (callmesh extension playbook).
 * Every "PLAYBOOK STEP n" comment marks a place to adapt to the survey of the real tool.
 * Never edit the tool's own configuration files from this driver; use command-line flags only.
 */

const BINARY = __BINARY_JSON__;

// PLAYBOOK STEP 3: Find the binary. File names and install locations per OS come from the survey.
const __CONST___PATHS_SPEC: CandidatePathsSpec = {
  provider: __ID_JSON__,
  binaryNames: { win32: [BINARY + '.exe', BINARY + '.cmd', BINARY], posix: [BINARY] },
  knownPaths: {
    win32: [
      '%USERPROFILE%/.' + BINARY + '/bin/' + BINARY + '.exe',
      '%USERPROFILE%/.local/bin/' + BINARY + '.exe',
      '%APPDATA%/npm/' + BINARY + '.cmd',
    ],
    darwin: ['~/.' + BINARY + '/bin/' + BINARY, '~/.local/bin/' + BINARY, '/opt/homebrew/bin/' + BINARY, '/usr/local/bin/' + BINARY],
    linux: ['~/.' + BINARY + '/bin/' + BINARY, '~/.local/bin/' + BINARY, '/usr/local/bin/' + BINARY, '/usr/bin/' + BINARY],
  },
  versionArgs: ['--version'],
};

// PLAYBOOK STEP 9: Install and update commands per OS. Leave a command null until it is verified.
const INSTALL: { win32: { executable: string; args: string[] } | null; posix: { executable: string; args: string[] } | null } = {
  win32: null,
  posix: null,
};
const UPDATE_ARGS = ['update'];

// PLAYBOOK STEP 7: The sign-in check. Use the tool's own status command; make the signed-out test match what the
// tool really prints when signed out. It is only trusted when a live call agrees (check auth-truth).
const AUTH_STATUS_ARGS = ['auth', 'status'];
const SIGNED_OUT = /not (logged|signed) in|unauthenticated|not authenticated|please (log ?in|sign ?in)/i;

// PLAYBOOK STEP 9: The sign-in command that opens the browser.
const LOGIN_ARGS = ['login'];

// PLAYBOOK STEP 6: How the tool reports the session id it issued. Replace with the real pattern from the survey.
const SESSION_ID_PATTERN = /session[ _-]?id[:= "]+([A-Za-z0-9_-]{8,})/i;

// PLAYBOOK STEP 5: Read the answer. Plain stdout is the answer here. For a machine-readable format, parse it instead:
// join answer pieces, and never include reasoning or bookkeeping lines.
export function extract__PASCAL__ResponseText(stdout: string, stderr = ''): string {
  const text = stdout.trim();
  return text || stderr.trim();
}

export function find__PASCAL__SessionId(text: string): string | undefined {
  const match = SESSION_ID_PATTERN.exec(text);
  return match ? match[1] : undefined;
}

type Cmd = { executable: string; args: string[]; stdinText?: string; cwd: string; env?: Record<string, string> };

export class __PASCAL__ProviderDriver implements CliProviderDriver {
  public readonly provider = __ID_JSON__ as const;
  public readonly displayName = __DISPLAY_JSON__;
  public readonly confinement = 'folder-only' as const;
  // PLAYBOOK STEP 8: true only when the tool can load MCP servers per call without touching its own config.
  public readonly mcpCapable = false;

  public async discover(customBinaryPath?: string): Promise<ProviderDiscoveryResult> {
    return locateProviderBinary(__CONST___PATHS_SPEC, customBinaryPath);
  }

  public async install(onProgress?: (msg: string) => void): Promise<{ success: boolean; output: string }> {
    const cmd = process.platform === 'win32' ? INSTALL.win32 : INSTALL.posix;
    if (!cmd) {
      return { success: false, output: 'No install command is set for ' + this.displayName + ' on this OS (PLAYBOOK STEP 9). Install it by hand.' };
    }
    onProgress?.('[' + this.provider + '] Installing ' + this.displayName + '...');
    const res = await runSupervisedSingleProcess({ executable: cmd.executable, args: cmd.args, timeoutMs: 180_000 });
    return { success: res.exitCode === 0, output: (res.stdout + '\n' + res.stderr).trim() };
  }

  public async update(
    binaryPath?: string,
    onProgress?: (msg: string) => void
  ): Promise<{ success: boolean; alreadyUpToDate: boolean; output: string }> {
    const bin = binaryPath || (await this.discover()).binaryPath || BINARY;
    onProgress?.('[' + this.provider + '] Running ' + UPDATE_ARGS.join(' ') + '...');
    const res = await runSupervisedSingleProcess({ executable: bin, args: UPDATE_ARGS, timeoutMs: 120_000 });
    const output = (res.stdout + '\n' + res.stderr).trim();
    const lower = output.toLowerCase();
    const alreadyUpToDate =
      lower.includes('already') || lower.includes('up to date') || lower.includes('up-to-date') || lower.includes('latest');
    return { success: res.exitCode === 0 || alreadyUpToDate, alreadyUpToDate, output };
  }

  public async checkAuth(binaryPath?: string): Promise<{ authenticated: boolean; detail: string }> {
    const bin = binaryPath || (await this.discover()).binaryPath || BINARY;
    const res = await runSupervisedSingleProcess({ executable: bin, args: AUTH_STATUS_ARGS, timeoutMs: 15_000 });
    const output = (res.stdout + '\n' + res.stderr).trim();
    return { authenticated: res.exitCode === 0 && !SIGNED_OUT.test(output), detail: output };
  }

  public async loginWithBrowser(
    binaryPath?: string,
    options?: Pick<MaintenanceOptions, 'openBrowser' | 'onAuthPrompt' | 'onProgress'>
  ): Promise<{ success: boolean; authUrl?: string; deviceCode?: string; output: string }> {
    const bin = binaryPath || (await this.discover()).binaryPath || BINARY;
    return runScriptedBrowserLogin({
      provider: this.provider,
      executable: bin,
      args: LOGIN_ARGS,
      openBrowser: options?.openBrowser,
      onAuthPrompt: options?.onAuthPrompt,
      onProgress: options?.onProgress,
    });
  }

  // PLAYBOOK STEP 4: Flags shared by the one-off call and every conversation turn.
  // PLAYBOOK STEP 8: Permission, extra-directory, tools-off and MCP flags belong here.
  private commonArgs(build: CallingBuild, turn: PreparedTurn): string[] {
    const args: string[] = [];
    if (build.model) args.push('--model', build.model); // PLAYBOOK STEP 4: the model flag
    // PLAYBOOK STEP 8: for example, for each turn.allowedDirs entry: args.push('--add-dir', dir)
    args.push(...isolationArgs(this.provider, build)); // PLAYBOOK STEP 8: add this tool's cases in src/process/isolation.ts
    if (build.extraArgs?.length) args.push(...build.extraArgs);
    return args;
  }

  // PLAYBOOK STEP 4: declare how a prompt reaches the tool. 'argv' = the prompt is a command-line argument, 'file' = a long prompt
  // goes in a file the tool reads, 'stdin' = it goes over standard input. Set systemOnArgv true when the system instruction is itself an argument.
  public deliveryLimit(launcherPath?: string): DeliveryLimit {
    return { promptRoute: 'argv', maxArgvChars: longPromptLimit(), systemOnArgv: false, launcherPath };
  }

  public buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): Cmd {
    const args = this.commonArgs(build, turn);
    // The one-off call sends the system instruction and the prompt together (fullPromptEnvelope).
    // PLAYBOOK STEP 4: use a real system-prompt flag instead when the tool has one.
    args.push('-p', turn.fullPromptEnvelope); // PLAYBOOK STEP 4: the print flag; use stdinText when the tool reads the prompt there
    return {
      executable: binaryPath,
      args,
      cwd: turn.cwd || build.cd || build.cwd || process.cwd(),
      env: isolationEnv(this.provider, build),
    };
  }

  public buildConversationalTurnCommand(
    binaryPath: string,
    build: CallingBuild,
    turn: PreparedTurn,
    providerSessionId: string
  ): Cmd {
    const args: string[] = [];
    // PLAYBOOK STEP 6: turn 2 and later resume the session the tool issued. Check this flag against the help of the
    // tool's resume command; never reuse a flag the resume command rejects.
    if (turn.turnNumber > 1 && providerSessionId) args.push('--resume', providerSessionId);
    args.push(...this.commonArgs(build, turn));
    // Turn 1 carries the system instruction once; turn 2 and later carry only the new input.
    args.push('-p', turn.turnNumber === 1 ? turn.fullPromptEnvelope : turn.userPromptWithMedia);
    return {
      executable: binaryPath,
      args,
      cwd: turn.cwd || build.cd || build.cwd || process.cwd(),
      env: isolationEnv(this.provider, build),
    };
  }

  public async executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult> {
    const discovery = await this.discover(build.binaryPath);
    const binaryPath = discovery.binaryPath || build.binaryPath || BINARY;
    const cmd = this.buildSingleCallCommand(binaryPath, build, turn);
    const proc = await runSupervisedSingleProcess({
      executable: cmd.executable,
      args: cmd.args,
      cwd: cmd.cwd,
      env: cmd.env,
      stdinText: cmd.stdinText,
      timeoutMs: build.timeoutMs,
      signal: input.signal,
      onStdout: input.onStdoutChunk,
      onStderr: input.onStderrChunk,
    });
    return {
      provider: this.provider,
      buildId: build.id,
      mode: 'single-call',
      turnNumber: 1,
      text: extract__PASCAL__ResponseText(proc.stdout, proc.stderr),
      rawStdout: proc.stdout,
      rawStderr: proc.stderr,
      events: [],
      providerSessionId: find__PASCAL__SessionId(proc.stdout + '\n' + proc.stderr),
      exitCode: proc.exitCode,
      durationMs: proc.durationMs,
      processKilled: proc.killedCleanly,
      mediaFiles: turn.mediaFiles,
      grantedDirs: turn.allowedDirs,
      commandSpec: { executable: cmd.executable, args: cmd.args, cwd: cmd.cwd },
    };
  }

  public createSession(build: CallingBuild): ProviderSessionDriver {
    return new __PASCAL__SessionDriver(this, build);
  }
}

class __PASCAL__SessionDriver implements ProviderSessionDriver {
  public readonly sessionId: string;
  public readonly provider = __ID_JSON__ as const;
  private providerSessionId = ''; // the tool issues it on turn 1 (PLAYBOOK STEP 6)
  private turnCount = 0;
  private closed = false;

  constructor(
    private readonly driver: __PASCAL__ProviderDriver,
    public readonly build: CallingBuild
  ) {
    this.sessionId = __ID_JSON__ + '-session-' + crypto.randomUUID();
  }

  public getProviderSessionId(): string | undefined {
    return this.providerSessionId || undefined;
  }

  public getTurnCount(): number {
    return this.turnCount;
  }

  public hydrateState(providerSessionId: string, turnCount: number): void {
    this.providerSessionId = providerSessionId;
    this.turnCount = turnCount;
  }

  public isClosed(): boolean {
    return this.closed;
  }

  public async sendTurn(turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult> {
    if (this.closed) throw new Error('Conversational session ' + this.sessionId + ' is already closed.');
    const discovery = await this.driver.discover(this.build.binaryPath);
    const binaryPath = discovery.binaryPath || this.build.binaryPath || BINARY;
    const cmd = this.driver.buildConversationalTurnCommand(binaryPath, this.build, turn, this.providerSessionId);
    const proc = await runSupervisedSingleProcess({
      executable: cmd.executable,
      args: cmd.args,
      cwd: cmd.cwd,
      env: cmd.env,
      stdinText: cmd.stdinText,
      timeoutMs: this.build.timeoutMs,
      signal: input.signal,
      onStdout: input.onStdoutChunk,
      onStderr: input.onStderrChunk,
    });
    const issued = find__PASCAL__SessionId(proc.stdout + '\n' + proc.stderr);
    if (issued) this.providerSessionId = issued;
    this.turnCount++;
    return {
      provider: this.provider,
      buildId: this.build.id,
      mode: 'conversational',
      turnNumber: turn.turnNumber,
      text: extract__PASCAL__ResponseText(proc.stdout, proc.stderr),
      rawStdout: proc.stdout,
      rawStderr: proc.stderr,
      events: [],
      providerSessionId: this.providerSessionId || undefined,
      exitCode: proc.exitCode,
      durationMs: proc.durationMs,
      processKilled: false,
      mediaFiles: turn.mediaFiles,
      grantedDirs: turn.allowedDirs,
      commandSpec: { executable: cmd.executable, args: cmd.args, cwd: cmd.cwd },
    };
  }

  public async close(): Promise<void> {
    this.closed = true;
  }
}
`;
const BUILTIN_TEST_TEMPLATE = String.raw `import { describe, it } from 'node:test';
import * as assert from 'node:assert/strict';
import { MediaPathManager } from '../media/media-manager';
import { InteractionComposer } from '../core/interaction-composer';
import { CallingBuild } from '../types/interaction';
import { __PASCAL__ProviderDriver, extract__PASCAL__ResponseText, find__PASCAL__SessionId } from '../providers/__ID__';

// PLAYBOOK STEP 5: replace SAMPLE_STDOUT with the real output captured from the tool for the prompt
// "Reply with exactly: ROUTE-OK" (kept in SURVEY.md), and the expected text with what extraction must return.
const SAMPLE_STDOUT = 'ROUTE-OK\n';

describe('__DISPLAY_COMMENT__ provider (__ID__)', () => {
  it('reads the answer from a captured sample and nothing else (PLAYBOOK STEP 5)', () => {
    assert.equal(extract__PASCAL__ResponseText(SAMPLE_STDOUT), 'ROUTE-OK');
  });

  it('finds the session id the tool issued (PLAYBOOK STEP 6)', () => {
    // Replace the sample with a real captured line.
    assert.equal(find__PASCAL__SessionId('session id: abc12345-def'), 'abc12345-def');
  });

  it('builds the one-off and conversation commands (PLAYBOOK STEPS 4 and 6)', () => {
    const driver = new __PASCAL__ProviderDriver();
    const composer = new InteractionComposer(new MediaPathManager());
    const build: CallingBuild = { id: 't1', provider: __ID_JSON__, mode: 'conversational', systemInstruction: 'SYSTEM-MARKER' };
    const turn1 = composer.prepareTurn(build, { userInput: 'FIRST-MARKER' }, 1, 's1');
    const turn2 = composer.prepareTurn(build, { userInput: 'SECOND-MARKER' }, 2, 's1');

    const single = driver.buildSingleCallCommand('tool', { ...build, mode: 'single-call' }, turn1);
    assert.ok(single.args.join('\n').includes('FIRST-MARKER'));
    assert.ok(single.args.join('\n').includes('SYSTEM-MARKER'));

    const t1 = driver.buildConversationalTurnCommand('tool', build, turn1, 'sess-1');
    assert.ok(t1.args.join('\n').includes('SYSTEM-MARKER'));

    const t2 = driver.buildConversationalTurnCommand('tool', build, turn2, 'sess-1');
    assert.ok(t2.args.includes('sess-1'), 'turn 2 resumes the session');
    assert.ok(t2.args.join('\n').includes('SECOND-MARKER'));
    assert.ok(!t2.args.join('\n').includes('SYSTEM-MARKER'), 'turn 2 must not resend the system instruction');
  });
});
`;
function validate(input) {
    const id = input?.id;
    if (typeof id !== 'string' || !conformance_1.PROVIDER_ID_PATTERN.test(id)) {
        throw new Error(`Invalid extension id '${String(id)}': use 2 to 32 characters, lower-case letters, digits and dashes, starting with a letter (${conformance_1.PROVIDER_ID_PATTERN}).`);
    }
    const kind = input.kind ?? 'runtime';
    if (kind !== 'runtime' && kind !== 'builtin')
        throw new Error(`Invalid kind '${String(kind)}': use 'runtime' or 'builtin'.`);
    const binary = input.binary ?? id;
    if (typeof binary !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(binary)) {
        throw new Error(`Invalid binary name '${String(binary)}': use the command name only (letters, digits, dot, dash, underscore).`);
    }
    const display = (input.displayName ?? `${titleCase(id)} CLI`).replace(/[\r\n]+/g, ' ').trim();
    if (!display)
        throw new Error('displayName must not be empty.');
    // The name is written into generated source that callmesh later loads, so it is limited to plain label characters.
    if (!/^[A-Za-z0-9][A-Za-z0-9 ._()-]{0,59}$/.test(display) || display.includes('__')) {
        throw new Error(`Invalid display name '${display}': use letters, digits, spaces, dot, dash, underscore and brackets (60 characters at most).`);
    }
    return { id, display, binary, kind };
}
function values(id, display, binary) {
    return {
        ID_JSON: JSON.stringify(id),
        DISPLAY_JSON: JSON.stringify(display),
        BINARY_JSON: JSON.stringify(binary),
        DISPLAY_COMMENT: display.split('*/').join('* /'),
        PASCAL: pascal(id),
        CONST: id.toUpperCase().replace(/-/g, '_'),
        DISPLAY_NAME: display,
        BINARY: binary,
        ID: id,
    };
}
function defaultRuntimeRoot() {
    return (0, extension_loader_1.defaultExtensionDirs)()[0] ?? path.join((0, state_root_1.defaultStateRoot)(), 'extensions');
}
/**
 * Writes the starting files for a new driver. `runtime` (default) writes a plain JavaScript extension folder that
 * `loadExtensions` picks up (index.js plus its callmesh-extension.json manifest); `builtin` writes TypeScript into the callmesh repository. The generated runtime
 * skeleton loads and passes every static conformance check as generated.
 */
function scaffoldExtension(input) {
    const { id, display, binary, kind } = validate(input);
    const v = values(id, display, binary);
    if (kind === 'runtime') {
        const root = path.resolve(input.targetDir ?? defaultRuntimeRoot());
        const dir = path.join(root, id);
        const indexFile = path.join(dir, 'index.js');
        const surveyFile = path.join(dir, 'SURVEY.md');
        const manifestFile = path.join(dir, extension_manifest_1.MANIFEST_FILE);
        const manifestText = JSON.stringify((0, extension_manifest_1.defaultManifest)(id, display), null, 2) + String.fromCharCode(10);
        if (input.manifestOnly) {
            if (!fs.existsSync(indexFile))
                throw new Error(`Cannot write a manifest: ${indexFile} does not exist. Create the extension with: callmesh extension new ${id}`);
            if (fs.existsSync(manifestFile) && !input.overwrite)
                throw new Error(`${manifestFile} already exists; pass overwrite to replace it.`);
            fs.writeFileSync(manifestFile, manifestText, 'utf8');
            return {
                id,
                kind,
                dir,
                files: [manifestFile],
                nextSteps: [
                    `Open ${manifestFile} and set displayName, capabilities and delivery to exactly what ${indexFile} exports (the scaffold's defaults are written).`,
                    `Run: callmesh extension check ${id}   (the extension loads only when the module matches the manifest field by field).`,
                ],
            };
        }
        const existing = [indexFile, surveyFile, manifestFile].filter((f) => fs.existsSync(f));
        if (existing.length && !input.overwrite) {
            throw new Error(`Extension '${id}' already exists at ${dir}; pass overwrite to replace it.`);
        }
        fs.mkdirSync(dir, { recursive: true });
        fs.writeFileSync(indexFile, fill(RUNTIME_TEMPLATE, v), 'utf8');
        fs.writeFileSync(surveyFile, fill(SURVEY_TEMPLATE, v), 'utf8');
        fs.writeFileSync(manifestFile, manifestText, 'utf8');
        return {
            id,
            kind,
            dir,
            files: [indexFile, surveyFile, manifestFile],
            nextSteps: [
                `Fill in ${surveyFile} by running the tool's own --help (playbook step 1).`,
                `Edit ${indexFile} at every "PLAYBOOK STEP n" comment (playbook steps 3 to 9). When you change displayName, confinement, mcpCapable, a capability or the prompt route, change ${manifestFile} to match: the extension loads only when the module equals its manifest.`,
                `Run: callmesh extension check ${id}   (static checks; every line must be PASS).`,
                `Run: callmesh extension check ${id} --live   (starts the real tool; every line must be PASS).`,
                'Nothing to register: callmesh reads the manifest, then loads the module and registers it at start.',
            ],
        };
    }
    const root = path.resolve(input.targetDir ?? path.resolve(__dirname, '..', '..'));
    const driverFile = path.join(root, 'src', 'providers', id, 'index.ts');
    const testFile = path.join(root, 'src', 'tests', `${id}-provider.test.ts`);
    const surveyFile = path.join(root, 'src', 'providers', id, 'SURVEY.md');
    const existing = [driverFile, testFile].filter((f) => fs.existsSync(f));
    if (existing.length && !input.overwrite) {
        throw new Error(`Built-in driver '${id}' already exists (${existing.join(', ')}); pass overwrite to replace it.`);
    }
    fs.mkdirSync(path.dirname(driverFile), { recursive: true });
    fs.mkdirSync(path.dirname(testFile), { recursive: true });
    fs.writeFileSync(driverFile, fill(BUILTIN_DRIVER_TEMPLATE, v), 'utf8');
    fs.writeFileSync(testFile, fill(BUILTIN_TEST_TEMPLATE, v), 'utf8');
    fs.writeFileSync(surveyFile, fill(SURVEY_TEMPLATE, v), 'utf8');
    return {
        id,
        kind,
        dir: path.dirname(driverFile),
        files: [driverFile, testFile, surveyFile],
        nextSteps: [
            `Fill in ${surveyFile} by running the tool's own --help (playbook step 1).`,
            `Edit ${driverFile} at every "PLAYBOOK STEP n" comment, and the fixture in ${testFile}.`,
            `Register it in src/router.ts: add  this.registerProvider(new ${pascal(id)}ProviderDriver(), builtIn);  next to the other drivers (builtIn is the options object defined there; it marks the id as one no extension can replace), and import the class.`,
            `Export it in src/index.ts: add  export * from './providers/${id}';`,
            `List it everywhere the built-ins are listed: BuiltInProviderId in src/types/interaction.ts, ACTIVE_PROVIDERS in src/router.ts, the default builds (${id}:single, ${id}:chat) in src/builds/registry.ts, BUILT_IN_IDS in src/extensions/extension-surface.ts, and its error prefix in src/process/outcome.ts if the driver emits one. Add tools-off/MCP cases in src/process/isolation.ts only when the survey proves them.`,
            'Run npm test, then: callmesh extension check ' + id + '  and  callmesh extension check ' + id + ' --live',
        ],
    };
}
//# sourceMappingURL=scaffold.js.map