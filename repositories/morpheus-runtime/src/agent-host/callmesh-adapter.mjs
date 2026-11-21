import crypto from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { canonicalizeJcs, validateContract } from '@morpheus/contracts';
import { checkReleaseLock, loadReleaseLock } from '../ci/boundary-lint.mjs';
import { evaluateEffectPolicy, DEFAULT_POLICY_FLAGS } from '../policy/flags-engine.mjs';
import { redactSecretString } from '../observability/trace-and-report.mjs';
import {
  AgentSessionPort,
  RoomEventLedger,
  assertSecretFreeRoomWorkPacket,
  buildRoomWorkPacket,
} from './port.mjs';
import { CLI_BYO_TOOLS, runByoCliTurn } from './cli-byo-runner.mjs';

const DEFAULT_VENDOR_DIR = fileURLToPath(new URL('../../vendor/callmesh', import.meta.url));
const DEFAULT_LOCK_PATH = fileURLToPath(new URL('../../releases/lock.json', import.meta.url));

const REQUIRED_VENDOR_FILES = Object.freeze([
  'package.json',
  'package-lock.json',
  'dist/index.js',
  'dist/core/tracked-session-driver.js',
  'dist/core/turn-runner.js',
  'dist/process/isolation.js',
  'dist/process/child-env.js',
  'dist/process/stop-contract.js',
  'dist/process/outcome.js',
]);

function sha256Buffer(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

function isSymlinkOrJunction(targetPath) {
  const st = fs.lstatSync(targetPath);
  return st.isSymbolicLink();
}

function collectVendorFileHashes(rootDir) {
  const hashes = {};
  function walk(dir) {
    const entries = fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      if (isSymlinkOrJunction(full)) {
        throw Object.assign(new Error(`Symlink not allowed in pinned CallMesh artifact: ${full}`), {
          code: 'ERR_CALLMESH_ARTIFACT_MISMATCH',
        });
      }
      if (entry.isDirectory()) {
        walk(full);
      } else if (entry.isFile()) {
        const rel = path.relative(rootDir, full).replace(/\\/g, '/');
        if (rel !== 'vendor-manifest.json') {
          hashes[rel] = sha256Buffer(fs.readFileSync(full));
        }
      }
    }
  }
  walk(rootDir);
  return hashes;
}

/**
 * Verifies the pinned, content-addressed CallMesh vendor artifact (`vendor/callmesh`)
 * against its `vendor-manifest.json` SHA-256 map and `releases/lock.json` (`engines.callmesh.pinnedSha`).
 * Refuses launch fail-closed on any missing file, symlink, or digest mismatch.
 */
export function verifyPinnedCallMeshVendor({
  vendorDir = DEFAULT_VENDOR_DIR,
  lockPath = DEFAULT_LOCK_PATH,
  expectedArtifactSha256 = null,
} = {}) {
  const resolvedVendor = path.resolve(vendorDir);
  if (!fs.existsSync(resolvedVendor) || isSymlinkOrJunction(resolvedVendor) || !fs.statSync(resolvedVendor).isDirectory()) {
    throw Object.assign(new Error(`Pinned CallMesh vendor directory unavailable: ${resolvedVendor}`), {
      code: 'ERR_CALLMESH_ARTIFACT_MISMATCH',
    });
  }

  const manifestPath = path.join(resolvedVendor, 'vendor-manifest.json');
  if (!fs.existsSync(manifestPath) || isSymlinkOrJunction(manifestPath)) {
    throw Object.assign(new Error(`Missing CallMesh vendor-manifest.json at ${manifestPath}`), {
      code: 'ERR_CALLMESH_ARTIFACT_MISMATCH',
    });
  }

  let manifest;
  try {
    manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  } catch (err) {
    throw Object.assign(new Error(`Invalid CallMesh vendor-manifest.json: ${err.message}`), {
      code: 'ERR_CALLMESH_ARTIFACT_MISMATCH',
    });
  }

  if (manifest?.schema !== 1 || typeof manifest.artifact_sha256 !== 'string') {
    throw Object.assign(new Error('Unsupported CallMesh vendor-manifest schema'), {
      code: 'ERR_CALLMESH_ARTIFACT_MISMATCH',
    });
  }

  const { artifact_sha256: declaredArtifactSha, ...payload } = manifest;
  const computedArtifactSha = sha256Buffer(Buffer.from(canonicalizeJcs(payload), 'utf8'));
  if (computedArtifactSha !== declaredArtifactSha) {
    throw Object.assign(
      new Error(`CallMesh manifest digest mismatch: expected ${declaredArtifactSha}, computed ${computedArtifactSha}`),
      { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH' },
    );
  }

  if (expectedArtifactSha256 && declaredArtifactSha !== expectedArtifactSha256) {
    throw Object.assign(
      new Error(`CallMesh artifact digest mismatch: expected ${expectedArtifactSha256}, got ${declaredArtifactSha}`),
      { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH' },
    );
  }

  const lock = loadReleaseLock(lockPath);
  const lockCheck = checkReleaseLock({ lock, callmeshSha: payload.source_revision });
  if (!lockCheck.valid) {
    throw Object.assign(
      new Error(`CallMesh source revision mismatch against releases/lock.json: ${JSON.stringify(lockCheck.mismatches)}`),
      { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH', mismatches: lockCheck.mismatches },
    );
  }

  const actualFiles = collectVendorFileHashes(resolvedVendor);
  if (canonicalizeJcs(actualFiles) !== canonicalizeJcs(payload.files)) {
    throw Object.assign(
      new Error('CallMesh vendor files differ from verified vendor-manifest.json SHA-256 hashes'),
      { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH' },
    );
  }

  for (const reqFile of REQUIRED_VENDOR_FILES) {
    if (!actualFiles[reqFile]) {
      throw Object.assign(
        new Error(`Required CallMesh vendor artifact file missing: ${reqFile}`),
        { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH' },
      );
    }
  }

  if (actualFiles['package-lock.json'] !== payload.lock_sha256) {
    throw Object.assign(
      new Error('CallMesh vendor package-lock.json provenance mismatch'),
      { code: 'ERR_CALLMESH_ARTIFACT_MISMATCH' },
    );
  }

  return Object.freeze({
    verified: true,
    vendorDir: resolvedVendor,
    packageName: payload.package_name,
    packageVersion: payload.package_version,
    sourceRevision: payload.source_revision,
    artifactSha256: declaredArtifactSha,
    fileCount: Object.keys(actualFiles).length,
  });
}

function loadTrackedSessionDriverClass(vendorDir) {
  const pkgPath = path.join(vendorDir, 'package.json');
  const req = createRequire(pkgPath);
  const mod = req('./dist/core/tracked-session-driver.js');
  return mod.TrackedSessionDriver;
}

function atomicWriteJson(filePath, data) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmpPath = `${filePath}.${process.pid}.${crypto.randomUUID()}.tmp`;
  fs.writeFileSync(tmpPath, JSON.stringify(data, null, 2) + '\n', 'utf8');
  fs.renameSync(tmpPath, filePath);
}

function readJsonIfExists(filePath, fallback) {
  if (!filePath || !fs.existsSync(filePath)) return fallback;
  return JSON.parse(fs.readFileSync(filePath, 'utf8'));
}

function createByoProviderSessionDriver({
  sessionId,
  tool,
  build,
  executeTurn,
  midRunInjector = null,
}) {
  let providerSessionId;
  let turnCount = 0;
  let closed = false;

  return {
    sessionId,
    provider: tool === 'gemini' ? 'agy' : tool,
    build,
    supportsMidRunInput: Boolean(midRunInjector),
    midRunInputReason: midRunInjector
      ? 'Live BYO stdio pipe accepts mid-run steering'
      : `One-shot '${tool}' BYO CLI turn does not accept mid-run stdin injection`,
    getProviderSessionId() {
      return providerSessionId;
    },
    getTurnCount() {
      return turnCount;
    },
    hydrateState(nextProviderSessionId, nextTurnCount) {
      providerSessionId = nextProviderSessionId;
      turnCount = Number.isInteger(nextTurnCount) ? nextTurnCount : 0;
    },
    isClosed() {
      return closed;
    },
    async close() {
      closed = true;
    },
    async writeMidRunInput(text) {
      if (!midRunInjector) {
        throw new Error('This session driver cannot take input mid-run');
      }
      await midRunInjector(text);
    },
    async sendTurn(preparedTurn, input) {
      if (closed) {
        throw new Error(`Session "${sessionId}" is closed`);
      }
      const res = await executeTurn({
        preparedTurn,
        input,
        providerSessionId,
        turnCount,
      });
      if (res?.providerSessionId) {
        providerSessionId = res.providerSessionId;
      }
      if (res?.status === 'ok' || res?.ok === true) {
        turnCount += 1;
      }
      return {
        provider: tool === 'gemini' ? 'agy' : tool,
        mode: 'conversational',
        text: res?.text ?? res?.stdout ?? '',
        sessionId: res?.providerSessionId ?? providerSessionId ?? sessionId,
        exitCode: res?.exitCode ?? (res?.ok ? 0 : 1),
        durationMs: res?.durationMs ?? 0,
        status: res?.status ?? (res?.ok ? 'ok' : 'error'),
        error: res?.error,
        commandSpec: res?.commandSpec,
        events: res?.events ?? [],
      };
    },
  };
}

function evaluateSessionExecutionPolicy({
  policyFlags = null,
  pinnedSnapshot = null,
  liveSnapshot = null,
  policyContext = null,
  effectKind = 'pureCompute',
  nowMs = Date.now(),
}) {
  if (pinnedSnapshot && liveSnapshot && policyContext) {
    return evaluateEffectPolicy({
      pinnedSnapshot,
      liveSnapshot,
      context: policyContext,
      effectKind,
      requiredCapabilities: ['callmeshEngine', 'agentSessionExecution'],
      nowMs,
    });
  }

  const flags = {
    ...DEFAULT_POLICY_FLAGS,
    ...(policyFlags ?? {}),
  };

  const reasons = [];
  if (flags.CANDIDATE_EMERGENCY_STOP === true) reasons.push('emergency_stop');
  if (flags.CALLMESH_ENGINE_ENABLED !== true) reasons.push('callmesh_engine_disabled');
  if (flags.AGENT_SESSION_EXECUTION_ENABLED !== true) reasons.push('agent_session_execution_disabled');

  const mode = policyContext?.mode ?? 'offline';
  if (mode === 'authoritative' && flags.DARK_LAUNCH !== false) {
    reasons.push('dark_launch');
  }

  const allowed = reasons.length === 0;
  return {
    allowed,
    denialCode: allowed ? null : reasons[0],
    reasons,
    flags,
  };
}

/**
 * Consumer-owned CallMesh adapter implementing `AgentSessionPort`.
 * Consumes ONLY the pinned `vendor/callmesh` artifact (verified by SHA-256 manifest + `releases/lock.json`),
 * wraps execution in CallMesh's `TrackedSessionDriver`, delegates local CLI execution to `cli-byo-runner.mjs`,
 * enforces secret-free `RoomWorkPacket`s, deduplicates/orders events, supports crash-restart reconciliation,
 * and degrades gracefully when the CallMesh daemon is offline (`T41`).
 */
export class CallMeshAgentHostAdapter extends AgentSessionPort {
  constructor({
    vendorDir = DEFAULT_VENDOR_DIR,
    lockPath = DEFAULT_LOCK_PATH,
    expectedArtifactSha256 = null,
    stateDir = null,
    hostId = 'morpheus-callmesh-host',
    daemonAvailable = true,
    probeDaemon = null,
    defaultPolicyFlags = null,
    cliExecutor = null,
  } = {}) {
    super();
    this.vendorDir = vendorDir;
    this.lockPath = lockPath;
    this.expectedArtifactSha256 = expectedArtifactSha256;
    this.stateDir = stateDir ? path.resolve(stateDir) : null;
    this.hostId = hostId;
    this.daemonAvailable = daemonAvailable;
    this.probeDaemon = probeDaemon;
    this.defaultPolicyFlags = defaultPolicyFlags;
    this.cliExecutor = cliExecutor;

    this.sessions = new Map();
    this.trackedDrivers = new Map();
    this.operations = new Map();
    this.ledgers = new Map();
    this._verifiedVendor = null;

    this._loadPersistedState();
  }

  _stateFilePath() {
    return this.stateDir ? path.join(this.stateDir, 'callmesh-adapter-state.json') : null;
  }

  _loadPersistedState() {
    const file = this._stateFilePath();
    if (!file) return;
    const saved = readJsonIfExists(file, null);
    if (!saved) return;
    for (const sess of saved.sessions ?? []) {
      this.sessions.set(sess.sessionId, sess);
    }
    for (const op of saved.operations ?? []) {
      this.operations.set(op.operationKey, op);
    }
  }

  _persistState() {
    const file = this._stateFilePath();
    if (!file) return;
    atomicWriteJson(file, {
      schema: 1,
      updatedAt: new Date().toISOString(),
      sessions: Array.from(this.sessions.values()),
      operations: Array.from(this.operations.values()),
    });
  }

  verifyVendor() {
    this._verifiedVendor = verifyPinnedCallMeshVendor({
      vendorDir: this.vendorDir,
      lockPath: this.lockPath,
      expectedArtifactSha256: this.expectedArtifactSha256,
    });
    return this._verifiedVendor;
  }

  async _checkEngineAvailability() {
    if (typeof this.probeDaemon === 'function') {
      try {
        const res = await this.probeDaemon();
        if (typeof res === 'boolean') {
          return { available: res, reason: res ? null : 'callmesh_daemon_unavailable' };
        }
        return {
          available: Boolean(res?.available),
          reason: res?.available ? null : (res?.reason ?? 'callmesh_daemon_unavailable'),
        };
      } catch (err) {
        return {
          available: false,
          reason: redactSecretString(err?.message ?? 'callmesh_daemon_unreachable'),
        };
      }
    }
    if (this.daemonAvailable === false) {
      return { available: false, reason: 'callmesh_daemon_unavailable' };
    }
    return { available: true, reason: null };
  }

  _getLedger(key) {
    if (!this.ledgers.has(key)) {
      this.ledgers.set(key, new RoomEventLedger());
    }
    return this.ledgers.get(key);
  }

  _ensureTrackedDriver(sessionRecord, { midRunInjector = null } = {}) {
    if (this.trackedDrivers.has(sessionRecord.sessionId)) {
      return this.trackedDrivers.get(sessionRecord.sessionId);
    }
    const vendor = this._verifiedVendor ?? this.verifyVendor();
    const TrackedSessionDriver = loadTrackedSessionDriverClass(vendor.vendorDir);
    const tool = sessionRecord.tool ?? 'claude';
    const build = {
      id: sessionRecord.sessionId,
      provider: tool === 'gemini' ? 'agy' : tool,
      mode: 'conversational',
      isolated: true,
      noHooks: true,
      cd: sessionRecord.cwd ?? process.cwd(),
      cwd: sessionRecord.cwd ?? process.cwd(),
      stopGraceMs: sessionRecord.stopGraceMs ?? 1500,
    };

    const inner = createByoProviderSessionDriver({
      sessionId: sessionRecord.sessionId,
      tool,
      build,
      midRunInjector,
      executeTurn: async ({ preparedTurn, input }) => {
        const execArgs = input._execSpec ?? {};
        if (typeof this.cliExecutor === 'function') {
          return this.cliExecutor({
            sessionRecord,
            preparedTurn,
            input,
            workPacket: execArgs.workPacket,
          });
        }
        return runByoCliTurn({
          tool,
          executable: execArgs.executable,
          workPacket: execArgs.workPacket,
          prompt: execArgs.prompt ?? preparedTurn.userInput,
          prefixArgs: execArgs.prefixArgs ?? [],
          extraArgs: execArgs.extraArgs ?? [],
          cwd: execArgs.cwd ?? sessionRecord.cwd ?? process.cwd(),
          stdinText: execArgs.stdinText,
          toolless: execArgs.toolless ?? false,
          isolated: execArgs.isolated ?? true,
          noHooks: execArgs.noHooks ?? true,
          mcpServers: execArgs.mcpServers ?? {},
          model: execArgs.model ?? null,
          effort: execArgs.effort ?? null,
          sessionId: sessionRecord.providerSessionId ?? null,
          resume: Boolean(sessionRecord.providerSessionId && sessionRecord.turnCount > 0),
          authMode: execArgs.authMode ?? 'cli_subscription',
          byoVault: execArgs.byoVault ?? null,
          secretResolver: execArgs.secretResolver ?? null,
          secretEnvVar: execArgs.secretEnvVar ?? null,
          extraEnv: execArgs.extraEnv ?? {},
          inheritEnv: execArgs.inheritEnv ?? [],
          parentEnv: execArgs.parentEnv ?? process.env,
          timeoutMs: execArgs.timeoutMs ?? 60_000,
          stopGraceMs: sessionRecord.stopGraceMs ?? 1500,
          signal: input.signal,
          vendorDir: vendor.vendorDir,
        });
      },
    });

    if (sessionRecord.providerSessionId) {
      inner.hydrateState(sessionRecord.providerSessionId, sessionRecord.turnCount ?? 0);
    }

    const tracked = new TrackedSessionDriver(inner);
    this.trackedDrivers.set(sessionRecord.sessionId, tracked);
    return tracked;
  }

  async capabilities() {
    const vendor = this.verifyVendor();
    const daemon = await this._checkEngineAvailability();

    const wireCapabilities = {
      contract: 'runtime.agent_host_capabilities/1',
      hostId: this.hostId,
      adapterVersion: `${vendor.packageName}@${vendor.packageVersion}#${vendor.sourceRevision.slice(0, 8)}`,
      supportsNativeHooks: false,
      supportsResume: true,
      supportsSteer: true,
      maxContextTokens: 200_000,
    };
    const check = validateContract('runtime.agent_host_capabilities/1', wireCapabilities);
    if (!check.valid) {
      throw new Error(`Invalid runtime.agent_host_capabilities/1: ${JSON.stringify(check.errors)}`);
    }

    return {
      ...wireCapabilities,
      supportedTools: CLI_BYO_TOOLS,
      pinnedVendor: vendor,
      engineAvailable: daemon.available,
      unavailableReason: daemon.reason,
      offlineFallbackAllowed: !daemon.available,
      localAuthoringSupported: true,
      policyFlags: this.defaultPolicyFlags ?? DEFAULT_POLICY_FLAGS,
    };
  }

  async prepare({
    sessionId = `sess_${crypto.randomUUID()}`,
    projectId,
    runId,
    roomId = `room_${projectId}`,
    tool = 'claude',
    generation = 1,
    cwd = process.cwd(),
    workPacket,
    stopGraceMs = 1500,
    midRunInjector = null,
  } = {}) {
    if (!CLI_BYO_TOOLS.includes(tool)) {
      throw new RangeError(`Unsupported CLI tool "${tool}"`);
    }
    const vendor = this.verifyVendor();
    const packet = workPacket?.wirePacket
      ? assertSecretFreeRoomWorkPacket(workPacket)
      : buildRoomWorkPacket({ ...workPacket, projectId, runId, roomId });

    const existing = this.sessions.get(sessionId);
    if (existing && generation < existing.generation) {
      throw Object.assign(
        new Error(`Stale attachment generation ${generation} < current ${existing.generation}`),
        { code: 'stale_generation' },
      );
    }

    const sessionRecord = {
      sessionId,
      projectId: String(projectId ?? packet.projectId),
      runId: String(runId ?? packet.runId ?? `run_${crypto.randomUUID()}`),
      roomId: packet.roomId,
      tool,
      generation,
      state: 'attached',
      cwd,
      stopGraceMs,
      providerSessionId: existing?.providerSessionId ?? null,
      turnCount: existing?.turnCount ?? 0,
      packetId: packet.packetId,
      pinnedVendorSha: vendor.sourceRevision,
      pinnedArtifactSha: vendor.artifactSha256,
    };

    const wireSession = {
      contract: 'runtime.agent_session/1',
      sessionId: sessionRecord.sessionId,
      projectId: sessionRecord.projectId,
      runId: sessionRecord.runId,
      generation: sessionRecord.generation,
      state: sessionRecord.state,
    };
    const check = validateContract('runtime.agent_session/1', wireSession);
    if (!check.valid) {
      throw new Error(`Invalid runtime.agent_session/1: ${JSON.stringify(check.errors)}`);
    }

    this.sessions.set(sessionId, sessionRecord);
    this._ensureTrackedDriver(sessionRecord, { midRunInjector });
    this._persistState();

    return {
      prepared: true,
      session: wireSession,
      workPacket: packet,
      vendor,
    };
  }

  async startTurn({
    sessionId,
    operationKey = `op_${crypto.randomUUID()}`,
    expectedGeneration = null,
    workPacket,
    prompt,
    executable = undefined,
    prefixArgs = [],
    extraArgs = [],
    cwd = undefined,
    stdinText = undefined,
    toolless = false,
    isolated = true,
    noHooks = true,
    mcpServers = {},
    model = null,
    effort = null,
    authMode = 'cli_subscription',
    byoVault = null,
    secretResolver = null,
    secretEnvVar = null,
    extraEnv = {},
    inheritEnv = [],
    parentEnv = process.env,
    timeoutMs = 60_000,
    policyFlags = null,
    pinnedSnapshot = null,
    liveSnapshot = null,
    policyContext = null,
    effectKind = 'pureCompute',
    nowMs = Date.now(),
  } = {}) {
    // 1. Verify pinned vendor artifact digest before any launch
    this.verifyVendor();

    // 2. Enforce secret-free RoomWorkPacket before policy or launch
    const safePacket = assertSecretFreeRoomWorkPacket(workPacket);

    // 3. Idempotent deduplication by operationKey (prevents duplicate launch on retry/restart)
    const priorOp = this.operations.get(operationKey);
    if (priorOp) {
      return {
        ok: priorOp.status === 'completed',
        deduplicated: true,
        duplicateLaunchPrevented: true,
        operationKey,
        status: priorOp.status,
        reconcileRequired: priorOp.status === 'in_flight' || priorOp.status === 'dispatch_uncertain',
        result: priorOp.result ?? null,
      };
    }

    const sessionRecord = this.sessions.get(sessionId);
    if (!sessionRecord) {
      throw Object.assign(new Error(`Unknown agent session "${sessionId}"`), {
        code: 'session_not_found',
      });
    }
    if (sessionRecord.state === 'ended' || sessionRecord.state === 'lost') {
      throw Object.assign(new Error(`Session "${sessionId}" is ${sessionRecord.state}`), {
        code: 'session_closed',
      });
    }
    if (expectedGeneration !== null && expectedGeneration !== sessionRecord.generation) {
      throw Object.assign(
        new Error(`Stale session generation ${expectedGeneration}; current is ${sessionRecord.generation}`),
        { code: 'stale_generation' },
      );
    }

    // 4. Fail-closed policy & rollout gate (CALLMESH_ENGINE_ENABLED & AGENT_SESSION_EXECUTION_ENABLED)
    const policyDecision = evaluateSessionExecutionPolicy({
      policyFlags: policyFlags ?? this.defaultPolicyFlags,
      pinnedSnapshot,
      liveSnapshot,
      policyContext,
      effectKind,
      nowMs,
    });
    if (!policyDecision.allowed) {
      return {
        ok: false,
        allowed: false,
        status: 'denied',
        denialCode: policyDecision.denialCode,
        reasons: policyDecision.reasons,
        operationKey,
        sessionId,
      };
    }

    // 5. Offline resilience: if CallMesh daemon is unavailable, return explicit degraded status
    // without crashing local Story Atom / Studio authoring
    const daemon = await this._checkEngineAvailability();
    if (!daemon.available) {
      return {
        ok: false,
        allowed: false,
        outcome: 'engine_unavailable',
        status: 'engine_unavailable',
        reason: daemon.reason,
        offlineFallbackAllowed: true,
        localAuthoringUninterrupted: true,
        reconcileRequired: false,
        operationKey,
        sessionId,
      };
    }

    const tracked = this._ensureTrackedDriver(sessionRecord);
    const opRecord = {
      operationKey,
      sessionId,
      generation: sessionRecord.generation,
      status: 'in_flight',
      startedAt: new Date().toISOString(),
      completedAt: null,
      turnNumber: sessionRecord.turnCount + 1,
      result: null,
    };
    this.operations.set(operationKey, opRecord);
    sessionRecord.state = 'active';
    sessionRecord.activeOperationKey = operationKey;
    this._persistState();

    const preparedTurn = {
      turnNumber: opRecord.turnNumber,
      userInput: String(prompt ?? ''),
      userPromptWithMedia: String(prompt ?? ''),
      fullPromptEnvelope: String(prompt ?? ''),
      cwd: cwd ?? sessionRecord.cwd,
      mediaFiles: [],
    };

    try {
      const execResult = await tracked.runManagedTurn({
        preparedTurn,
        input: {
          userInput: String(prompt ?? ''),
          _execSpec: {
            workPacket: safePacket,
            prompt,
            executable,
            prefixArgs,
            extraArgs,
            cwd: cwd ?? sessionRecord.cwd,
            stdinText,
            toolless,
            isolated,
            noHooks,
            mcpServers,
            model,
            effort,
            authMode,
            byoVault,
            secretResolver,
            secretEnvVar,
            extraEnv,
            inheritEnv,
            parentEnv,
            timeoutMs,
          },
        },
        memberName: sessionRecord.sessionId,
      });

      sessionRecord.providerSessionId = tracked.getProviderSessionId() ?? execResult.sessionId ?? sessionRecord.providerSessionId;
      sessionRecord.turnCount = tracked.getTurnCount();
      sessionRecord.state = 'attached';
      sessionRecord.activeOperationKey = null;

      opRecord.status = execResult.status === 'ok' ? 'completed' : 'failed';
      opRecord.completedAt = new Date().toISOString();
      opRecord.result = {
        status: execResult.status,
        text: execResult.text,
        exitCode: execResult.exitCode,
        sessionId: execResult.sessionId,
        durationMs: execResult.durationMs,
        commandSpec: execResult.commandSpec,
      };
      this._persistState();

      return {
        ok: execResult.status === 'ok',
        deduplicated: false,
        operationKey,
        sessionId,
        generation: sessionRecord.generation,
        turnCount: sessionRecord.turnCount,
        providerSessionId: sessionRecord.providerSessionId,
        status: opRecord.status,
        result: opRecord.result,
      };
    } catch (err) {
      const wasStopped = err?.code === 'cli_aborted' || err?.name === 'StopRequested';
      sessionRecord.state = wasStopped ? 'attached' : 'lost';
      sessionRecord.activeOperationKey = null;
      opRecord.status = wasStopped ? 'stopped' : 'dispatch_uncertain';
      opRecord.completedAt = new Date().toISOString();
      opRecord.error = redactSecretString(err?.message ?? 'Turn failed');
      this._persistState();

      return {
        ok: false,
        operationKey,
        sessionId,
        status: opRecord.status,
        reconcileRequired: !wasStopped,
        error: opRecord.error,
        stoppedEvent: err?.stoppedEvent ?? null,
      };
    }
  }

  async observe({ sessionId, roomId = null, afterSeq = 0, events = [] } = {}) {
    const ledgerKey = roomId || sessionId || 'default';
    const ledger = this._getLedger(ledgerKey);
    const ingestion = events && (Array.isArray(events) ? events.length > 0 : true)
      ? ledger.ingest(events)
      : {
          accepted: [],
          duplicates: [],
          conflicts: [],
          orderedEvents: ledger.snapshot(),
          missingSequences: ledger.missingSequences(),
          duplicateCount: ledger.duplicateCount,
          reorderedCount: ledger.reorderedCount,
        };

    const filtered = ledger.snapshot({ afterSeq });
    const highestSeq = filtered.length > 0
      ? filtered[filtered.length - 1].sequence
      : afterSeq;

    return {
      sessionId: sessionId ?? null,
      roomId: roomId ?? null,
      events: filtered,
      acceptedCount: ingestion.accepted.length,
      deduplicatedCount: ingestion.duplicateCount,
      outOfOrderReorderedCount: ingestion.reorderedCount,
      missingSequences: ingestion.missingSequences,
      quarantinedConflicts: ledger.quarantinedConflicts,
      cursor: highestSeq,
    };
  }

  async steer({ sessionId, text, allowRestart = false } = {}) {
    const tracked = this.trackedDrivers.get(sessionId);
    if (!tracked) {
      return { mode: 'idle', reason: `No live tracked driver for session "${sessionId}"` };
    }
    return tracked.steer(String(text ?? ''), { allowRestart: Boolean(allowRestart) });
  }

  async requestStop({ sessionId, operationKey = null, reason = 'cancel', graceMs = 1500 } = {}) {
    const sessionRecord = this.sessions.get(sessionId);
    const tracked = this.trackedDrivers.get(sessionId);
    const requestedAt = new Date().toISOString();

    if (!sessionRecord && !tracked) {
      return {
        sessionId,
        operationKey,
        requestedStop: {
          acknowledged: false,
          requestedState: 'unknown',
          requestedAt,
          reason,
        },
        observedExit: {
          exited: false,
          state: 'unknown',
          exitCode: null,
          signal: null,
          outcome: 'unreported',
        },
      };
    }

    if (sessionRecord) {
      sessionRecord.state = 'detaching';
      this._persistState();
    }

    if (!tracked || !tracked.isTurnRunning()) {
      return {
        sessionId,
        operationKey,
        requestedStop: {
          acknowledged: true,
          requestedState: 'stopping',
          requestedAt,
          reason,
        },
        observedExit: {
          exited: false,
          state: sessionRecord?.state ?? 'idle',
          exitCode: null,
          signal: null,
          outcome: 'idle',
        },
      };
    }

    const stopRes = await tracked.cancelTurn({ reason, graceMs });
    const stoppedEvent = stopRes.stopped?.[0] ?? null;
    const exited = Boolean(stoppedEvent?.exited);

    if (sessionRecord) {
      sessionRecord.state = exited ? 'attached' : 'detaching';
      this._persistState();
    }

    return {
      sessionId,
      operationKey,
      requestedStop: {
        acknowledged: true,
        requestedState: 'stopping',
        requestedAt,
        reason,
      },
      observedExit: {
        exited,
        state: exited ? 'stopped' : 'stop_pending',
        exitCode: stoppedEvent?.exitCode ?? null,
        signal: stoppedEvent?.signal ?? null,
        outcome: stoppedEvent?.outcome ?? 'unreported',
        stoppedEvent,
      },
    };
  }

  async reconcile({ sessionId, operationKey = null } = {}) {
    this._loadPersistedState();
    const sessionRecord = this.sessions.get(sessionId) ?? null;
    const opRecord = operationKey ? (this.operations.get(operationKey) ?? null) : null;

    if (!sessionRecord && !opRecord) {
      return {
        found: false,
        sessionId,
        operationKey,
        reconciled: false,
        duplicateLaunchPrevented: false,
      };
    }

    if (sessionRecord) {
      const tracked = this._ensureTrackedDriver(sessionRecord);
      if (sessionRecord.providerSessionId) {
        tracked.hydrateState(sessionRecord.providerSessionId, sessionRecord.turnCount ?? 0);
      }
      if (sessionRecord.state === 'active' && !tracked.isTurnRunning()) {
        sessionRecord.state = 'lost';
      }
    }

    let duplicateLaunchPrevented = false;
    if (opRecord && (opRecord.status === 'in_flight' || opRecord.status === 'dispatch_uncertain' || opRecord.status === 'completed')) {
      duplicateLaunchPrevented = true;
      if (opRecord.status === 'in_flight') {
        opRecord.status = 'dispatch_uncertain';
        opRecord.reconciledAt = new Date().toISOString();
      }
    }

    this._persistState();

    const trackedAfter = sessionRecord ? this.trackedDrivers.get(sessionRecord.sessionId) : null;
    return {
      found: true,
      reconciled: true,
      duplicateLaunchPrevented,
      sessionId: sessionRecord?.sessionId ?? opRecord?.sessionId ?? sessionId,
      generation: sessionRecord?.generation ?? null,
      state: sessionRecord?.state ?? null,
      providerSessionId: trackedAfter?.getProviderSessionId() ?? sessionRecord?.providerSessionId ?? null,
      turnCount: trackedAfter?.getTurnCount() ?? sessionRecord?.turnCount ?? 0,
      hydratedDriver: Boolean(trackedAfter && sessionRecord?.providerSessionId),
      operation: opRecord ? { ...opRecord } : null,
    };
  }

  async detach({ sessionId, reason = 'detach' } = {}) {
    const tracked = this.trackedDrivers.get(sessionId);
    const sessionRecord = this.sessions.get(sessionId);

    if (tracked) {
      await tracked.close();
      this.trackedDrivers.delete(sessionId);
    }

    if (sessionRecord) {
      sessionRecord.state = 'ended';
      sessionRecord.detachedAt = new Date().toISOString();
      sessionRecord.detachReason = reason;
      this._persistState();
    }

    return {
      detached: true,
      sessionId,
      state: sessionRecord?.state ?? 'ended',
      reason,
    };
  }
}
