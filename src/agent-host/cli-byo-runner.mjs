import { spawn } from 'node:child_process';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { redactSecretString } from '../observability/trace-and-report.mjs';
import { withDecryptedConnectionSecret } from '../security/byo-vault.mjs';
import { assertSecretFreeRoomWorkPacket } from './port.mjs';

export const CLI_BYO_TOOLS = Object.freeze(['claude', 'codex', 'gemini', 'custom_cli']);

const DEFAULT_VENDOR_DIR = fileURLToPath(new URL('../../vendor/callmesh', import.meta.url));

const TOOL_TO_CALLMESH_PROVIDER = Object.freeze({
  claude: 'claude',
  codex: 'codex',
  gemini: 'agy',
  custom_cli: 'custom_cli',
});

const TOOL_INHERIT_ENV = Object.freeze({
  claude: ['CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_GIT_BASH_PATH'],
  codex: ['CODEX_HOME', 'CODEX_PERMISSION_PROFILE'],
  gemini: ['GEMINI_CLI_HOME', 'GOOGLE_CLOUD_PROJECT', 'GOOGLE_CLOUD_LOCATION'],
  custom_cli: [],
});

const TOOL_SECRET_ENV_VAR = Object.freeze({
  claude: 'ANTHROPIC_API_KEY',
  codex: 'OPENAI_API_KEY',
  gemini: 'GEMINI_API_KEY',
  custom_cli: 'BYO_CLI_TOKEN',
});

const FORBIDDEN_INHERITED_ENV_PATTERNS = [
  /^DATABASE_URL$/i,
  /^PG/i,
  /^POSTGRES/i,
  /^SUPABASE_/i,
  /^HIGGSFIELD_/i,
  /^MORPHEUS_MASTER_KEY$/i,
  /^REPLICATE_/i,
  /^WALLET_/i,
  /^CALLMESH_OWNER_.*PRIVATE/i,
];

function loadCallMeshProcessModules(vendorDir = DEFAULT_VENDOR_DIR) {
  const pkgPath = path.join(vendorDir, 'package.json');
  if (!fs.existsSync(pkgPath)) {
    throw Object.assign(new Error(`Pinned CallMesh vendor package missing at ${pkgPath}`), {
      code: 'ERR_CALLMESH_VENDOR_MISSING',
    });
  }
  const req = createRequire(pkgPath);
  const isolation = req('./dist/process/isolation.js');
  const childEnv = req('./dist/process/child-env.js');
  const stopContract = req('./dist/process/stop-contract.js');
  return { isolation, childEnv, stopContract };
}

function isForbiddenParentEnvKey(name) {
  return FORBIDDEN_INHERITED_ENV_PATTERNS.some((rx) => rx.test(name));
}

function scrubForbiddenEnvKeys(envObj) {
  const out = {};
  for (const [k, v] of Object.entries(envObj ?? {})) {
    if (v === undefined || v === null) continue;
    if (isForbiddenParentEnvKey(k)) continue;
    out[k] = String(v);
  }
  return out;
}

/**
 * Unwraps Windows .cmd / .ps1 shims to direct node.exe or .exe invocations so
 * child processes always spawn with `shell: false` and `windowsHide: true`.
 */
export function resolveSafeSpawnTarget(executable, args, platform = process.platform) {
  if (typeof executable !== 'string' || executable.trim().length === 0) {
    throw new TypeError('executable must be a non-empty string');
  }
  if (!Array.isArray(args) || args.some((a) => typeof a !== 'string')) {
    throw new TypeError('args must be an array of strings (argv array)');
  }

  if (platform !== 'win32') {
    return { command: executable, finalArgs: [...args], shell: false, windowsHide: true };
  }

  const ext = path.extname(executable).toLowerCase();
  if (ext === '.js' || ext === '.mjs' || ext === '.cjs') {
    return {
      command: process.execPath,
      finalArgs: [executable, ...args],
      shell: false,
      windowsHide: true,
    };
  }

  if ((ext === '.cmd' || ext === '.ps1') && fs.existsSync(executable)) {
    try {
      const content = fs.readFileSync(executable, 'utf8');
      const dir = path.dirname(executable);
      const nodeMatch = content.match(/(?:\$basedir|\$dp0|%dp0%|%~dp0)[\\/](node_modules[\\/][^\s"']+\.c?m?js)/i);
      if (nodeMatch) {
        const script = path.join(dir, nodeMatch[1].replace(/[\\/]/g, path.sep));
        if (fs.existsSync(script)) {
          return {
            command: process.execPath,
            finalArgs: [script, ...args],
            shell: false,
            windowsHide: true,
          };
        }
      }
      const exeMatch = content.match(/"([^"]+\.exe)"\s+%\*/i);
      if (exeMatch && fs.existsSync(exeMatch[1])) {
        return {
          command: exeMatch[1],
          finalArgs: [...args],
          shell: false,
          windowsHide: true,
        };
      }
    } catch {
      // Fall through to direct non-shell executable handling
    }
  }

  if (ext === '.ps1') {
    return {
      command: 'powershell.exe',
      finalArgs: [
        '-WindowStyle', 'Hidden',
        '-NoProfile',
        '-NonInteractive',
        '-ExecutionPolicy', 'Bypass',
        '-File', executable,
        ...args,
      ],
      shell: false,
      windowsHide: true,
    };
  }

  if (ext === '.cmd' || ext === '.bat') {
    return {
      command: process.env.ComSpec || 'cmd.exe',
      finalArgs: ['/d', '/s', '/c', executable, ...args],
      shell: false,
      windowsHide: true,
    };
  }

  return { command: executable, finalArgs: [...args], shell: false, windowsHide: true };
}

/**
 * Builds deterministic CallMesh-isolated argv flags for `claude`, `codex`, `gemini`, or `custom_cli`,
 * suppressing personal CLI hooks, user plugins/slash commands, and unapproved MCP configs.
 */
export function buildByoCliArgs({
  tool,
  prompt = null,
  prefixArgs = [],
  extraArgs = [],
  toolless = false,
  isolated = true,
  noHooks = true,
  mcpServers = {},
  model = null,
  effort = null,
  sessionId = null,
  resume = false,
  vendorDir = DEFAULT_VENDOR_DIR,
} = {}) {
  if (!CLI_BYO_TOOLS.includes(tool)) {
    throw new RangeError(`Unsupported CLI BYO tool "${tool}". Expected one of: ${CLI_BYO_TOOLS.join(', ')}`);
  }
  if (!Array.isArray(prefixArgs) || prefixArgs.some((a) => typeof a !== 'string')) {
    throw new TypeError('prefixArgs must be a string array');
  }
  if (!Array.isArray(extraArgs) || extraArgs.some((a) => typeof a !== 'string')) {
    throw new TypeError('extraArgs must be a string array');
  }

  const { isolation } = loadCallMeshProcessModules(vendorDir);
  const callmeshProvider = TOOL_TO_CALLMESH_PROVIDER[tool];
  const buildStub = {
    id: `byo-${tool}`,
    provider: callmeshProvider,
    isolated: isolated !== false,
    noHooks: noHooks !== false,
    toolless: Boolean(toolless),
    mcpServers: toolless ? {} : (mcpServers ?? {}),
    providerOptions: { noHooks: noHooks !== false },
  };

  let isoArgs = [];
  if (tool === 'claude' || tool === 'codex') {
    isoArgs = isolation.isolationArgs(callmeshProvider, buildStub);
  } else if (tool === 'gemini') {
    // Gemini CLI suppresses personal extensions/MCP when isolated; CallMesh 'agy' maps toolless -> '--mode plan'
    isoArgs = [
      ...isolation.isolationArgs('agy', buildStub),
      ...(noHooks !== false ? ['--extensions', 'none'] : []),
    ];
  } else {
    isoArgs = noHooks !== false ? ['--no-hooks'] : [];
  }

  const turnArgs = [];
  if (tool === 'claude') {
    turnArgs.push('--output-format', 'stream-json', '--verbose');
    if (resume && sessionId) turnArgs.push('--resume', String(sessionId));
    if (model) turnArgs.push('--model', String(model));
    if (effort) turnArgs.push('--effort', String(effort));
    if (prompt !== null && prompt !== undefined) turnArgs.push('-p', String(prompt));
  } else if (tool === 'codex') {
    turnArgs.push('exec');
    if (resume && sessionId) turnArgs.push('resume', String(sessionId));
    turnArgs.push('--json');
    if (model) turnArgs.push('--model', String(model));
    if (effort) turnArgs.push('-c', `model_reasoning_effort=${JSON.stringify(String(effort))}`);
    if (prompt !== null && prompt !== undefined) turnArgs.push(String(prompt));
  } else if (tool === 'gemini') {
    turnArgs.push('--output-format', 'stream-json');
    if (resume && sessionId) turnArgs.push('--resume', String(sessionId));
    if (model) turnArgs.push('--model', String(model));
    if (prompt !== null && prompt !== undefined) turnArgs.push('-p', String(prompt));
  } else {
    if (model) turnArgs.push('--model', String(model));
    if (prompt !== null && prompt !== undefined) turnArgs.push('--prompt', String(prompt));
  }

  return [...prefixArgs, ...isoArgs, ...turnArgs, ...extraArgs];
}

/**
 * Builds the scrubbed child process environment using CallMesh's `buildChildEnv` allowlist.
 * Never leaks DB credentials, Higgsfield keys, or other providers' secrets from parent env.
 */
export function buildByoChildEnv({
  tool,
  authMode = 'cli_subscription',
  decryptedSecret = null,
  secretEnvVar = null,
  extraEnv = {},
  inheritEnv = [],
  parentEnv = process.env,
  noHooks = true,
  isolated = true,
  vendorDir = DEFAULT_VENDOR_DIR,
} = {}) {
  if (!CLI_BYO_TOOLS.includes(tool)) {
    throw new RangeError(`Unsupported CLI BYO tool "${tool}"`);
  }
  const { childEnv, isolation } = loadCallMeshProcessModules(vendorDir);

  const safeExtra = scrubForbiddenEnvKeys(extraEnv);
  const toolInherit = [
    ...(TOOL_INHERIT_ENV[tool] ?? []),
    ...(Array.isArray(inheritEnv) ? inheritEnv : []),
  ].filter((k) => !isForbiddenParentEnvKey(k));

  const explicitEnv = {
    ...safeExtra,
    ...(noHooks !== false
      ? {
          CALLMESH_NO_HOOKS: '1',
          MORPHEUS_HOOKS_DISABLED: '1',
          GEMINI_CLI_HOOKS_DISABLED: '1',
        }
      : {}),
  };

  if (authMode !== 'cli_subscription' && typeof decryptedSecret === 'string' && decryptedSecret.length > 0) {
    const targetVar = secretEnvVar || TOOL_SECRET_ENV_VAR[tool];
    explicitEnv[targetVar] = decryptedSecret;
  }

  const callmeshProvider = TOOL_TO_CALLMESH_PROVIDER[tool];
  const isolatedOverrides = isolation.isolationEnv(callmeshProvider, {
    id: `byo-${tool}`,
    provider: callmeshProvider,
    isolated: isolated !== false,
    env: explicitEnv,
  });

  const merged = childEnv.buildChildEnv(isolatedOverrides, toolInherit, parentEnv);
  return scrubForbiddenEnvKeys(merged);
}

/**
 * Redacts all sensitive env values and secret patterns from a command spec for safe logging/return.
 */
export function redactCommandSpec(spec, secretValues = []) {
  const secrets = secretValues.filter((s) => typeof s === 'string' && s.length >= 4);
  const sanitizeStr = (text) => {
    let out = redactSecretString(String(text));
    for (const sec of secrets) {
      if (out.includes(sec)) {
        out = out.split(sec).join('[REDACTED_SECRET]');
      }
    }
    return out;
  };

  const redactedEnv = {};
  for (const [k, v] of Object.entries(spec.env ?? {})) {
    if (/(key|token|secret|password|auth|credential)/i.test(k) || secrets.includes(v)) {
      redactedEnv[k] = '[REDACTED]';
    } else {
      redactedEnv[k] = sanitizeStr(v);
    }
  }

  return {
    executable: spec.executable,
    command: spec.command,
    args: (spec.args ?? []).map(sanitizeStr),
    cwd: spec.cwd,
    shell: false,
    windowsHide: true,
    envKeys: Object.keys(spec.env ?? {}).sort(),
    env: redactedEnv,
  };
}

/**
 * Spawns a BYO external CLI tool (`claude`, `codex`, `gemini`, `custom_cli`) strictly via
 * safe `argv` arrays (`shell: false`, `windowsHide: true`) using either the user's signed-in
 * CLI subscription or a just-in-time decrypted BYO vault handle.
 *
 * Enforces `assertSecretFreeRoomWorkPacket(workPacket)` before launching.
 */
export async function runByoCliTurn({
  tool,
  executable,
  workPacket,
  prompt = null,
  prefixArgs = [],
  extraArgs = [],
  cwd = process.cwd(),
  stdinText = undefined,
  toolless = false,
  isolated = true,
  noHooks = true,
  mcpServers = {},
  model = null,
  effort = null,
  sessionId = null,
  resume = false,
  authMode = 'cli_subscription',
  byoVault = null,
  secretResolver = null,
  secretEnvVar = null,
  extraEnv = {},
  inheritEnv = [],
  parentEnv = process.env,
  timeoutMs = 60_000,
  stopGraceMs = 1_500,
  signal = undefined,
  onLine = undefined,
  onSpawn = undefined,
  maxOutputBytes = 4 * 1024 * 1024,
  vendorDir = DEFAULT_VENDOR_DIR,
} = {}) {
  // Mandatory zero-secret RoomWorkPacket gate before any execution
  assertSecretFreeRoomWorkPacket(workPacket);

  const defaultExecutables = {
    claude: 'claude',
    codex: 'codex',
    gemini: 'gemini',
  };
  const requestedExec = executable ?? workPacket?.byoConnectionHandle?.cliCommandRef ?? defaultExecutables[tool];
  if (!requestedExec || typeof requestedExec !== 'string') {
    throw Object.assign(
      new Error(`CLI executable is required for tool "${tool}"`),
      { code: 'missing_cli_executable' },
    );
  }

  const finalArgv = buildByoCliArgs({
    tool,
    prompt,
    prefixArgs,
    extraArgs,
    toolless,
    isolated,
    noHooks,
    mcpServers,
    model,
    effort,
    sessionId,
    resume,
    vendorDir,
  });

  const { command, finalArgs, shell, windowsHide } = resolveSafeSpawnTarget(requestedExec, finalArgv);
  if (shell !== false || windowsHide !== true) {
    throw new Error('Invariant violation: BYO CLI spawn must enforce shell:false and windowsHide:true');
  }

  const { stopContract } = loadCallMeshProcessModules(vendorDir);

  const executeWithSecret = async (decryptedSecret) => {
    const childEnvironment = buildByoChildEnv({
      tool,
      authMode,
      decryptedSecret,
      secretEnvVar,
      extraEnv,
      inheritEnv,
      parentEnv,
      noHooks,
      isolated,
      vendorDir,
    });

    const secretValues = decryptedSecret ? [decryptedSecret] : [];
    const safeSpec = redactCommandSpec(
      { executable: requestedExec, command, args: finalArgs, cwd, env: childEnvironment },
      secretValues,
    );

    const startMs = Date.now();

    return new Promise((resolve, reject) => {
      let child;
      try {
        child = spawn(command, finalArgs, {
          cwd,
          env: childEnvironment,
          shell: false,
          windowsHide: true,
          detached: process.platform !== 'win32',
          stdio: [stdinText !== undefined ? 'pipe' : 'ignore', 'pipe', 'pipe'],
        });
      } catch (err) {
        reject(new Error(redactSecretString(err?.message ?? 'Failed to spawn BYO CLI')));
        return;
      }

      const pid = child.pid;
      if (pid && typeof onSpawn === 'function') {
        onSpawn(pid, () => child.exitCode === null && child.signalCode === null);
      }

      const stopper = new stopContract.ChildStopper(child, { graceMs: stopGraceMs });
      let stdout = '';
      let stderr = '';
      let lineBuf = '';
      let settled = false;
      let timeoutHandle;
      let stoppedEvent = null;

      const sanitizeOut = (text) => {
        let s = redactSecretString(text);
        for (const sec of secretValues) {
          if (sec.length >= 4 && s.includes(sec)) s = s.split(sec).join('[REDACTED_SECRET]');
        }
        return s;
      };

      const finish = async (exitCode, err = null, stopCall = null) => {
        if (settled) return;
        settled = true;
        if (timeoutHandle) clearTimeout(timeoutHandle);
        if (signal) signal.removeEventListener('abort', onAbort);

        if (!err && lineBuf.trim() && typeof onLine === 'function') {
          try {
            onLine(sanitizeOut(lineBuf));
          } catch {
            // Line observer errors do not fail settlement
          }
          lineBuf = '';
        }

        if (stopCall) {
          stoppedEvent = await stopper.stop(stopCall);
        } else {
          stopContract.sweepProcessGroup(pid);
        }

        const durationMs = Date.now() - startMs;
        if (err) {
          const safeErr = Object.assign(new Error(sanitizeOut(err.message)), {
            code: err.code ?? 'cli_execution_failed',
            stoppedEvent,
            commandSpec: safeSpec,
            pid,
          });
          reject(safeErr);
          return;
        }

        resolve({
          ok: exitCode === 0,
          tool,
          authMode,
          exitCode,
          stdout: sanitizeOut(stdout),
          stderr: sanitizeOut(stderr),
          durationMs,
          pid,
          stoppedEvent,
          spawnOptions: { shell: false, windowsHide: true },
          commandSpec: safeSpec,
        });
      };

      const onAbort = () => {
        const reason = signal?.reason?.stopReason ?? signal?.reason?.message ?? 'aborted';
        void finish(
          null,
          Object.assign(new Error(`BYO CLI turn stopped: ${reason}`), { code: 'cli_aborted' }),
          stopContract.stopCallFor(signal, reason, stopGraceMs),
        );
      };

      if (signal) {
        if (signal.aborted) {
          onAbort();
          return;
        }
        signal.addEventListener('abort', onAbort, { once: true });
      }

      if (timeoutMs && timeoutMs > 0) {
        timeoutHandle = setTimeout(() => {
          void finish(
            null,
            Object.assign(new Error(`BYO CLI timed out after ${timeoutMs}ms`), { code: 'cli_timeout' }),
            { reason: 'timeout', graceMs: stopGraceMs },
          );
        }, timeoutMs);
      }

      child.stdout?.setEncoding('utf8');
      child.stdout?.on('data', (chunk) => {
        if (settled) return;
        if (Buffer.byteLength(stdout) + Buffer.byteLength(chunk) > maxOutputBytes) {
          void finish(null, new Error('BYO CLI output limit exceeded'), { reason: 'output_limit', graceMs: stopGraceMs });
          return;
        }
        stdout += chunk;
        if (typeof onLine === 'function') {
          lineBuf += chunk;
          const lines = lineBuf.split(/\r?\n/);
          lineBuf = lines.pop() ?? '';
          for (const line of lines) {
            if (line.trim()) onLine(sanitizeOut(line));
          }
        }
      });

      child.stderr?.setEncoding('utf8');
      child.stderr?.on('data', (chunk) => {
        if (settled) return;
        if (Buffer.byteLength(stderr) + Buffer.byteLength(chunk) <= maxOutputBytes) {
          stderr += chunk;
        }
      });

      child.on('error', (err) => {
        void finish(null, err);
      });

      child.on('close', (code) => {
        void finish(code);
      });

      if (stdinText !== undefined && child.stdin) {
        child.stdin.on('error', () => undefined);
        child.stdin.end(String(stdinText), 'utf8');
      }
    });
  };

  if (authMode === 'cli_subscription') {
    return executeWithSecret(null);
  }

  if (typeof secretResolver === 'function') {
    const resolved = await secretResolver({ tool, byoHandle: workPacket.byoConnectionHandle });
    const secret = typeof resolved === 'string' ? resolved : resolved?.secret ?? null;
    return executeWithSecret(secret);
  }

  if (byoVault && byoVault.sql && byoVault.ownerAuthId && byoVault.provider && byoVault.masterKey) {
    return withDecryptedConnectionSecret(
      byoVault.sql,
      {
        ownerAuthId: byoVault.ownerAuthId,
        provider: byoVault.provider,
        masterKey: byoVault.masterKey,
      },
      async ({ secret }) => executeWithSecret(secret),
    );
  }

  throw Object.assign(
    new Error(`authMode "${authMode}" requires a BYO vault binding or secretResolver`),
    { code: 'missing_byo_secret_resolver' },
  );
}
