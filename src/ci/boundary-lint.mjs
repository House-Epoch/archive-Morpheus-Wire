import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const DEFAULT_LOCK_PATH = fileURLToPath(new URL('../../releases/lock.json', import.meta.url));

const SKIP_DIRS = new Set([
  'node_modules',
  '.git',
  'dist',
  'build',
  '.next',
  'coverage',
  '.turbo',
]);

const CODE_EXTENSIONS = new Set(['.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx']);
const SQL_EXTENSIONS = new Set(['.sql']);

const SIBLING_REPO_NAMES = new Set([
  'story-atom',
  'morpheus-media',
  'spatiallang',
  'cloud-studio',
  'morpheus-contracts',
  'morpheus-skills',
  'morpheus-runtime',
  'morpheus-media-sdk',
  'mw1',
]);

// Construct legacy pattern matchers dynamically so this linter never self-matches.
const TOK_STAGE2 = ['STAGE2', 'SA_ROOT'].join('_');
const TOK_SYNC_SCRIPT = ['sync', 'sdk', 'core'].join('-');
const TOK_SYNC_FILE = ['sync', 'core.mjs'].join('-');
const TOK_WALLET = ['morpheus', 'wallet'].join('_');
const TOK_STUDIO_PREFS = ['studio', 'prefs'].join('_');
const TOK_STUDIO_WALLETS = ['studio', 'wallets'].join('_');
const TOK_WALLET_SUBTABLES = [
  ['studio_wallet', 'entries'].join('_'),
  ['studio_wallet', 'holds'].join('_'),
  ['studio_wallet', 'requests'].join('_'),
];
const TOK_STUDIO_LEGACY_TABLES = [
  ...TOK_WALLET_SUBTABLES,
  ['studio', 'costs'].join('_'),
  ['studio', 'answers'].join('_'),
  ['studio_explore', 'usage'].join('_'),
  ['studio_explore', 'images'].join('_'),
];
const TOK_REPLICATE_HOST = ['api', 'replicate', 'com'].join('.');
const TOK_REPLICATE_DELIVERY = ['replicate', 'delivery'].join('.');
const TOK_REPLICATE_ENV = ['REPLICATE', 'API', 'TOKEN'].join('_');
const TOK_REPLICATE_FN = ['replicate', 'Images'].join('');
const TOK_REPLICATE_CONST = ['REPLICATE', 'NANO_MODEL'].join('_');
const TOK_REPLICATE_ZIMAGE = ['REPLICATE', 'ZIMAGE_MODEL'].join('_');
const TOK_PUBLIC_SA = ['public', 'sa_'].join('.');

const TOK_SYNC_JSON = ['SYNC', 'json'].join('.');
const RX_STAGE2_SA_ROOT = new RegExp(`\\b${TOK_STAGE2}\\b`);
const RX_SYNC_SDK_CORE = new RegExp(`\\b(?:${TOK_SYNC_SCRIPT}|${TOK_SYNC_FILE.replace('.', '\\.')}|${TOK_SYNC_JSON.replace('.', '\\.')})\\b`);
const RX_PRIVATE_SCHEMA_REF = /\b(story_private|media_private|spatial_private|studio_private|runtime_private)\s*\.\s*([a-zA-Z_][a-zA-Z0-9_]*)/g;
const RX_PUBLIC_SA = new RegExp(`\\b${TOK_PUBLIC_SA.replace('.', '\\s*\\.\\s*')}[a-zA-Z0-9_]*`, 'g');
const RX_STUDIO_PREFS = new RegExp(`\\b(?:public\\s*\\.\\s*)?${TOK_STUDIO_PREFS}\\b`, 'g');
const RX_PUBLIC_STUDIO_LEGACY = new RegExp(
  `\\bpublic\\s*\\.\\s*(?:${TOK_STUDIO_WALLETS}|${TOK_STUDIO_LEGACY_TABLES.join('|')})\\b`,
  'g'
);
const RX_PUBLIC_BUSINESS_DDL = /\b(?:CREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|VIEW|MATERIALIZED\s+VIEW|FUNCTION|PROCEDURE|TRIGGER|INDEX|TYPE)\s+(?:IF\s+NOT\s+EXISTS\s+)?|ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?|ON\s+)public\s*\.\s*(?:%I|[a-zA-Z_][a-zA-Z0-9_]*)/gi;
const RX_LEGACY_WALLET = new RegExp(
  `\\b(?:${TOK_WALLET}|${TOK_STUDIO_WALLETS}|${TOK_WALLET_SUBTABLES.join('|')})\\b`,
  'g'
);
const RX_LEGACY_REPLICATE_CODE = new RegExp(
  `(?:${TOK_REPLICATE_HOST.replace(/\./g, '\\.')}|${TOK_REPLICATE_DELIVERY.replace(/\./g, '\\.')}|\\b${TOK_REPLICATE_ENV}\\b|\\b${TOK_REPLICATE_FN}\\b|\\b${TOK_REPLICATE_CONST}\\b|\\b${TOK_REPLICATE_ZIMAGE}\\b|dispatch\\s*===\\s*['"]rep` + `licate['"]|provider\\s*:\\s*['"]rep` + `licate['"])`,
  'g'
);

/**
 * Error thrown when startup release-lock verification fails closed.
 */
export class ReleaseLockMismatchError extends Error {
  /**
   * @param {string} message
   * @param {Array<{ field: string, expected: unknown, actual: unknown, detail: string }>} mismatches
   */
  constructor(message, mismatches) {
    super(message);
    this.name = 'ReleaseLockMismatchError';
    this.code = 'ERR_RELEASE_LOCK_MISMATCH';
    this.mismatches = mismatches;
  }
}

/**
 * Canonicalizes a JSON-compatible value per RFC 8785 (JCS).
 * @param {unknown} value
 * @returns {string}
 */
export function canonicalizeJcs(value) {
  if (value === null) return 'null';
  const type = typeof value;
  if (type === 'boolean') return value ? 'true' : 'false';
  if (type === 'string') return JSON.stringify(value);
  if (type === 'number') {
    if (!Number.isFinite(value)) {
      throw new TypeError(`RFC 8785 JCS rejects non-finite number: ${value}`);
    }
    return Object.is(value, -0) ? '0' : JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalizeJcs(item)).join(',')}]`;
  }
  if (type === 'object') {
    const keys = Object.keys(value)
      .filter((k) => value[k] !== undefined)
      .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalizeJcs(value[k])}`).join(',')}}`;
  }
  throw new TypeError(`RFC 8785 JCS unsupported value type: ${type}`);
}

/**
 * Computes an RFC 8785 JCS SHA-256 hex digest.
 * @param {unknown} value
 * @returns {string}
 */
export function computeJcsDigest(value) {
  return crypto.createHash('sha256').update(canonicalizeJcs(value), 'utf8').digest('hex');
}

/**
 * Loads and parses the composition release lock JSON.
 * @param {string} [lockPath]
 */
export function loadReleaseLock(lockPath = DEFAULT_LOCK_PATH) {
  const raw = fs.readFileSync(lockPath, 'utf8');
  return JSON.parse(raw);
}

/**
 * Checks pinned contract, ModelRegistry digest, engine SHA, and package versions against releases/lock.json.
 * Returns structured mismatches without throwing.
 * @param {object} [options]
 */
export function checkReleaseLock(options = {}) {
  const lockPath = options.lockPath ?? DEFAULT_LOCK_PATH;
  let lock;
  try {
    lock = options.lock ?? loadReleaseLock(lockPath);
  } catch (err) {
    return {
      valid: false,
      code: 'release_lock_unreadable',
      mismatches: [
        {
          field: 'lockFile',
          expected: 'valid JSON release lock',
          actual: err.message,
          detail: `Failed to read release lock at ${lockPath}`,
        },
      ],
    };
  }

  const mismatches = [];
  const expectedContractBaseline = options.expectedContractVersion ?? '1.0.0';

  if (lock?.contracts?.version !== expectedContractBaseline) {
    mismatches.push({
      field: 'contracts.version',
      expected: expectedContractBaseline,
      actual: lock?.contracts?.version ?? null,
      detail: `Pinned contract baseline must be ${expectedContractBaseline}`,
    });
  }

  const contractsDir = options.contractsDir
    ?? (fs.existsSync(path.resolve(path.dirname(lockPath), '../../morpheus-contracts/package.json'))
      ? path.resolve(path.dirname(lockPath), '../../morpheus-contracts')
      : null);

  if (options.contractsPackage || contractsDir) {
    const cPkg = options.contractsPackage
      ?? JSON.parse(fs.readFileSync(path.join(contractsDir, 'package.json'), 'utf8'));
    if (cPkg.name !== lock?.contracts?.packageName) {
      mismatches.push({
        field: 'contractsPackage.name',
        expected: lock?.contracts?.packageName,
        actual: cPkg.name,
        detail: 'Contract package name mismatch',
      });
    }
    if (cPkg.version !== lock?.contracts?.version) {
      mismatches.push({
        field: 'contractsPackage.version',
        expected: lock?.contracts?.version,
        actual: cPkg.version,
        detail: `Runtime lock pins @morpheus/contracts@${lock?.contracts?.version}, found ${cPkg.version}`,
      });
    }
  }

  if (options.contractsModule) {
    const { ModelRegistry, CONTRACT_DEFINITIONS } = options.contractsModule;
    if (!ModelRegistry || ModelRegistry.provider !== 'higgsfield') {
      mismatches.push({
        field: 'contractsModule.ModelRegistry.provider',
        expected: 'higgsfield',
        actual: ModelRegistry?.provider ?? null,
        detail: 'ModelRegistry must enforce Higgsfield-only provider',
      });
    } else {
      const actualDigest = computeJcsDigest(ModelRegistry);
      if (actualDigest !== lock?.contracts?.modelRegistry?.jcsSha256) {
        mismatches.push({
          field: 'contractsModule.ModelRegistry.jcsSha256',
          expected: lock?.contracts?.modelRegistry?.jcsSha256,
          actual: actualDigest,
          detail: 'Higgsfield ModelRegistry JCS digest does not match release lock',
        });
      }
    }
    if (Array.isArray(CONTRACT_DEFINITIONS) && CONTRACT_DEFINITIONS.length !== lock?.contracts?.namespaceCount) {
      mismatches.push({
        field: 'contractsModule.namespaceCount',
        expected: lock?.contracts?.namespaceCount,
        actual: CONTRACT_DEFINITIONS.length,
        detail: 'Contract namespace count does not match release lock',
      });
    }
  } else if (contractsDir && fs.existsSync(path.join(contractsDir, 'generated/catalog.json'))) {
    const catalog = JSON.parse(fs.readFileSync(path.join(contractsDir, 'generated/catalog.json'), 'utf8'));
    if (catalog.version !== lock?.contracts?.version) {
      mismatches.push({
        field: 'contractsCatalog.version',
        expected: lock?.contracts?.version,
        actual: catalog.version,
        detail: 'Generated contract catalog version does not match release lock',
      });
    }
    if (catalog.modelRegistry) {
      const actualDigest = computeJcsDigest(catalog.modelRegistry);
      if (actualDigest !== lock?.contracts?.modelRegistry?.jcsSha256) {
        mismatches.push({
          field: 'contractsCatalog.modelRegistry.jcsSha256',
          expected: lock?.contracts?.modelRegistry?.jcsSha256,
          actual: actualDigest,
          detail: 'Catalog ModelRegistry JCS digest does not match release lock',
        });
      }
    }
  }

  if (options.expectedModelRegistryDigest && options.expectedModelRegistryDigest !== lock?.contracts?.modelRegistry?.jcsSha256) {
    mismatches.push({
      field: 'expectedModelRegistryDigest',
      expected: lock?.contracts?.modelRegistry?.jcsSha256,
      actual: options.expectedModelRegistryDigest,
      detail: 'Caller-supplied ModelRegistry digest does not match release lock',
    });
  }

  const runtimeSpec = lock?.repositories?.['morpheus-runtime'];
  const runtimeDir = options.runtimeDir
    ?? (fs.existsSync(path.resolve(path.dirname(lockPath), '../package.json'))
      ? path.resolve(path.dirname(lockPath), '..')
      : null);

  if (options.runtimePackage || options.expectedEngineVersion || runtimeDir) {
    const rPkg = options.runtimePackage
      ?? (runtimeDir ? JSON.parse(fs.readFileSync(path.join(runtimeDir, 'package.json'), 'utf8')) : null);
    const expectedRuntimeVersion = options.expectedEngineVersion ?? runtimeSpec?.targetVersion;
    if (rPkg && expectedRuntimeVersion && rPkg.version !== expectedRuntimeVersion) {
      mismatches.push({
        field: 'runtimePackage.version',
        expected: expectedRuntimeVersion,
        actual: rPkg.version,
        detail: `Runtime engine version ${rPkg.version} mismatches locked ${expectedRuntimeVersion}`,
      });
    }
    if (options.expectedEngineVersion && runtimeSpec?.targetVersion && options.expectedEngineVersion !== runtimeSpec.targetVersion) {
      mismatches.push({
        field: 'expectedEngineVersion',
        expected: runtimeSpec.targetVersion,
        actual: options.expectedEngineVersion,
        detail: `Requested engine version ${options.expectedEngineVersion} mismatches locked ${runtimeSpec.targetVersion}`,
      });
    }
  }

  if (options.callmeshSha && options.callmeshSha !== lock?.engines?.callmesh?.pinnedSha) {
    mismatches.push({
      field: 'engines.callmesh.pinnedSha',
      expected: lock?.engines?.callmesh?.pinnedSha,
      actual: options.callmeshSha,
      detail: 'CallMesh engine SHA mismatch',
    });
  }

  if (Array.isArray(options.repoVersions)) {
    for (const entry of options.repoVersions) {
      const spec = lock?.repositories?.[entry.repoId];
      if (!spec) {
        mismatches.push({
          field: `repositories.${entry.repoId}`,
          expected: 'known Morpheus repository in release lock',
          actual: entry.repoId,
          detail: `Unknown repository "${entry.repoId}"`,
        });
        continue;
      }
      if (entry.version && entry.version !== spec.targetVersion) {
        mismatches.push({
          field: `repositories.${entry.repoId}.version`,
          expected: spec.targetVersion,
          actual: entry.version,
          detail: `${entry.repoId} version ${entry.version} mismatches locked ${spec.targetVersion}`,
        });
      }
      if (entry.sha && spec.shaPolicy === 'exact' && entry.sha !== spec.pinnedSha) {
        mismatches.push({
          field: `repositories.${entry.repoId}.pinnedSha`,
          expected: spec.pinnedSha,
          actual: entry.sha,
          detail: `${entry.repoId} SHA ${entry.sha} mismatches exact pin ${spec.pinnedSha}`,
        });
      }
    }
  }

  return {
    valid: mismatches.length === 0,
    code: mismatches.length === 0 ? 'ok' : 'release_lock_mismatch',
    lockVersion: lock?.lockVersion ?? null,
    contractVersion: lock?.contracts?.version ?? null,
    modelRegistryDigest: lock?.contracts?.modelRegistry?.jcsSha256 ?? null,
    mismatches,
  };
}

/**
 * Startup fail-closed release-lock guard. Throws ReleaseLockMismatchError on any mismatch.
 * @param {object} [options]
 */
export function verifyReleaseLock(options = {}) {
  const result = checkReleaseLock(options);
  if (!result.valid) {
    const summary = result.mismatches.map((m) => `${m.field}: ${m.detail}`).join('; ');
    throw new ReleaseLockMismatchError(`Release lock mismatch (fail-closed): ${summary}`, result.mismatches);
  }
  return result;
}

/**
 * Strips JS/TS comments while preserving newline line numbers and string/template literals.
 * @param {string} source
 * @returns {string}
 */
export function stripCommentsPreservingLines(source) {
  let out = '';
  const n = source.length;
  let i = 0;
  let mode = 'code'; // code | line_comment | block_comment | single | double | template

  while (i < n) {
    const ch = source[i];
    const next = source[i + 1];

    if (mode === 'line_comment') {
      if (ch === '\n') {
        out += '\n';
        mode = 'code';
      } else {
        out += ' ';
      }
      i += 1;
      continue;
    }

    if (mode === 'block_comment') {
      if (ch === '*' && next === '/') {
        out += '  ';
        mode = 'code';
        i += 2;
      } else {
        out += ch === '\n' ? '\n' : ' ';
        i += 1;
      }
      continue;
    }

    if (mode === 'single' || mode === 'double') {
      const quote = mode === 'single' ? "'" : '"';
      out += ch;
      if (ch === '\\' && i + 1 < n) {
        out += next;
        i += 2;
        continue;
      }
      if (ch === quote) {
        mode = 'code';
      }
      i += 1;
      continue;
    }

    if (mode === 'template') {
      out += ch;
      if (ch === '\\' && i + 1 < n) {
        out += next;
        i += 2;
        continue;
      }
      if (ch === '`') {
        mode = 'code';
      }
      i += 1;
      continue;
    }

    // mode === 'code'
    if (ch === '/' && next === '/') {
      out += '  ';
      mode = 'line_comment';
      i += 2;
      continue;
    }
    if (ch === '/' && next === '*') {
      out += '  ';
      mode = 'block_comment';
      i += 2;
      continue;
    }
    if (ch === "'") {
      out += ch;
      mode = 'single';
      i += 1;
      continue;
    }
    if (ch === '"') {
      out += ch;
      mode = 'double';
      i += 1;
      continue;
    }
    if (ch === '`') {
      out += ch;
      mode = 'template';
      i += 1;
      continue;
    }

    out += ch;
    i += 1;
  }

  return out;
}

function lineNumberAt(text, index) {
  let line = 1;
  for (let i = 0; i < index; i += 1) {
    if (text.charCodeAt(i) === 10) line += 1;
  }
  return line;
}

/**
 * Extracts static/dynamic imports, require() calls, and sibling URL/path resolutions with 1-based line numbers.
 * @param {string} cleanSource comment-stripped source preserving newlines
 */
export function extractModuleSpecifiers(cleanSource) {
  const refs = [];
  const patterns = [
    { kind: 'import', rx: /(?:^|(?<=[;\s{}()]))import\s*(['"])([^'"\n]+)\1/g },
    { kind: 'import', rx: /(?:^|(?<=[;\s{}()]))import\s+[^;]*?\s+from\s+(['"])([^'"\n]+)\1/g },
    { kind: 'export_from', rx: /(?:^|(?<=[;\s{}()]))export\s+[^;]*?\s+from\s+(['"])([^'"\n]+)\1/g },
    { kind: 'dynamic_import', rx: /\bimport\s*\(\s*(['"`])([^'"`\n]+)\1/g },
    { kind: 'require', rx: /\brequire\s*\(\s*(['"])([^'"\n]+)\1\s*\)/g },
    { kind: 'url_sibling', rx: /new\s+URL\s*\(\s*(['"])(\.\.\/[^'"\n]+)\1\s*,\s*import\.meta\.url\s*\)/g },
    { kind: 'path_sibling', rx: /\b(?:path\.)?(?:resolve|join)\s*\([^)]*?(['"])(\.\.\/[^'"\n]+)\1/g },
  ];

  for (const { kind, rx } of patterns) {
    rx.lastIndex = 0;
    let m;
    while ((m = rx.exec(cleanSource)) !== null) {
      const specifier = m[2];
      const line = lineNumberAt(cleanSource, m.index);
      refs.push({ kind, specifier, line });
    }
  }
  return refs;
}

function resolveInternalTarget(fromFile, specifier, existingFilesSet) {
  if (!specifier.startsWith('.')) return null;
  const base = path.resolve(path.dirname(fromFile), specifier);
  const candidates = [
    base,
    `${base}.mjs`,
    `${base}.js`,
    `${base}.ts`,
    `${base}.tsx`,
    `${base}.jsx`,
    path.join(base, 'index.mjs'),
    path.join(base, 'index.js'),
    path.join(base, 'index.ts'),
    path.join(base, 'index.tsx'),
  ];
  for (const cand of candidates) {
    if (existingFilesSet.has(cand)) return cand;
  }
  return null;
}

function detectImportCycles(adjacency, repoRoot) {
  const cycles = [];
  const seenKeys = new Set();
  const state = new Map(); // 0=unvisited, 1=visiting, 2=done
  const stack = [];

  const nodes = [...adjacency.keys()].sort();

  function dfs(node) {
    state.set(node, 1);
    stack.push(node);

    const edges = adjacency.get(node) ?? [];
    for (const edge of edges) {
      const st = state.get(edge.target) ?? 0;
      if (st === 1) {
        const idx = stack.indexOf(edge.target);
        const cycleNodes = stack.slice(idx).concat(edge.target);
        const relNodes = cycleNodes.map((p) => path.relative(repoRoot, p).replace(/\\/g, '/'));
        const minNode = [...relNodes.slice(0, -1)].sort()[0];
        const key = `${minNode}|${relNodes.length}`;
        if (!seenKeys.has(key)) {
          seenKeys.add(key);
          cycles.push({
            file: relNodes[0],
            line: edge.line,
            cycle: relNodes,
          });
        }
      } else if (st === 0) {
        dfs(edge.target);
      }
    }

    stack.pop();
    state.set(node, 2);
  }

  for (const node of nodes) {
    if ((state.get(node) ?? 0) === 0) {
      dfs(node);
    }
  }
  return cycles;
}

function collectFiles(rootDir) {
  const out = [];
  function walk(dir) {
    const entries = fs.readdirSync(dir, { withFileTypes: true })
      .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    for (const entry of entries) {
      if (SKIP_DIRS.has(entry.name)) continue;
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        walk(full);
      } else if (entry.isFile()) {
        out.push(full);
      }
    }
  }
  walk(rootDir);
  return out;
}

function resolveRepoIdentity(repoRoot, pkg, lock, explicitRepoId) {
  if (explicitRepoId && lock.repositories[explicitRepoId]) {
    return { repoId: explicitRepoId, spec: lock.repositories[explicitRepoId] };
  }
  const pkgName = pkg?.name;
  if (pkgName) {
    for (const [repoId, spec] of Object.entries(lock.repositories)) {
      if (spec.packageName === pkgName || (spec.legacyPackageNames ?? []).includes(pkgName)) {
        return { repoId, spec };
      }
    }
  }
  const dirBase = path.basename(repoRoot).toLowerCase();
  for (const [repoId, spec] of Object.entries(lock.repositories)) {
    if (dirBase === repoId.toLowerCase() || dirBase === `morpheus-v2-${repoId.toLowerCase()}`) {
      return { repoId, spec };
    }
  }
  return { repoId: pkgName ?? path.basename(repoRoot), spec: null };
}

function isTestFilePath(relPath) {
  const norm = relPath.toLowerCase();
  return norm.startsWith('tests/')
    || norm.startsWith('test/')
    || norm.includes('/tests/')
    || norm.includes('/test/')
    || /\.(?:test|spec)\.[cm]?[jt]sx?$/.test(norm);
}

function getAllowedSchemasForFile(relPath, spec) {
  if (!spec) return null;
  if (spec.migrationOwnedSchemas && relPath.startsWith('migrations/')) {
    return new Set(spec.migrationOwnedSchemas);
  }
  // Integration fixtures may exercise ownership/RLS against a disposable DB.
  // Require the exact admitted test path; never exempt tests/ or prefix matches.
  if (isTestFilePath(relPath) && Object.hasOwn(spec.scopedTestSchemas ?? {}, relPath)) {
    return new Set([...(spec.allowedSchemas ?? []), ...spec.scopedTestSchemas[relPath]]);
  }
  if (spec.scopedAdapterSchemas) {
    for (const [prefix, schemas] of Object.entries(spec.scopedAdapterSchemas)) {
      if (relPath === prefix || relPath.startsWith(prefix)) {
        return new Set([...(spec.allowedSchemas ?? []), ...schemas]);
      }
    }
  }
  return new Set(spec.allowedSchemas ?? []);
}

function findJsonKeyLine(rawJson, key) {
  const lines = rawJson.split(/\r?\n/);
  const rx = new RegExp(`"${key}"\\s*:`);
  for (let i = 0; i < lines.length; i += 1) {
    if (rx.test(lines[i])) return i + 1;
  }
  return 1;
}

function extractLineSnippet(lines, line) {
  const text = lines[line - 1] ?? '';
  return text.trim().slice(0, 180);
}

function referencesSiblingRepo(specifier) {
  const normalized = specifier.replace(/\\/g, '/').toLowerCase();
  const segments = normalized.split('/');
  if (!segments.some((s) => s === '..')) return false;
  return segments.some((seg) => SIBLING_REPO_NAMES.has(seg));
}

function packageNameFromSpecifier(specifier) {
  if (!specifier.startsWith('@morpheus/') && !specifier.startsWith('@spatiallang/')) {
    return null;
  }
  const parts = specifier.split('/');
  return parts.length >= 2 ? `${parts[0]}/${parts[1]}` : specifier;
}

/**
 * Lints a Morpheus repository or worktree deterministically against PLAN-022 v2 boundaries.
 * @param {string} targetDir
 * @param {object} [options]
 */
export function lintRepository(targetDir, options = {}) {
  const repoRoot = path.resolve(targetDir);
  const lock = options.lock ?? loadReleaseLock(options.lockPath ?? DEFAULT_LOCK_PATH);
  const pkgPath = path.join(repoRoot, 'package.json');
  const violations = [];

  function pushViolation({ rule, file, line, message, snippet = '' }) {
    const normFile = file.replace(/\\/g, '/');
    violations.push({
      rule,
      severity: 'error',
      file: normFile,
      line,
      fileLine: `${normFile}:${line}`,
      message,
      snippet,
    });
  }

  let pkg = null;
  let rawPkg = '';
  if (!fs.existsSync(pkgPath)) {
    pushViolation({
      rule: 'missing_package_exports',
      file: 'package.json',
      line: 1,
      message: 'Missing package.json; cannot verify package#exports boundary',
    });
  } else {
    rawPkg = fs.readFileSync(pkgPath, 'utf8');
    pkg = JSON.parse(rawPkg);
  }

  const { repoId, spec } = resolveRepoIdentity(repoRoot, pkg, lock, options.repoId);

  if (pkg) {
    if (!pkg.exports || (typeof pkg.exports === 'object' && Object.keys(pkg.exports).length === 0)) {
      pushViolation({
        rule: 'missing_package_exports',
        file: 'package.json',
        line: 1,
        message: `Package "${pkg.name ?? repoId}" is missing package.json#exports public facade`,
        snippet: `"name": "${pkg.name ?? ''}"`,
      });
    } else if (options.strictExports && spec?.requiredExports && typeof pkg.exports === 'object') {
      const exportsLine = findJsonKeyLine(rawPkg, 'exports');
      for (const reqExp of spec.requiredExports) {
        if (!(reqExp in pkg.exports)) {
          pushViolation({
            rule: 'missing_package_exports',
            file: 'package.json',
            line: exportsLine,
            message: `Package "${pkg.name ?? repoId}" is missing required export "${reqExp}"`,
          });
        }
      }
    }

    if (pkg.scripts && typeof pkg.scripts === 'object') {
      for (const [scriptName, scriptCmd] of Object.entries(pkg.scripts)) {
        if (scriptName === TOK_SYNC_SCRIPT || String(scriptCmd).includes(TOK_SYNC_SCRIPT) || String(scriptCmd).includes(TOK_SYNC_FILE)) {
          const line = findJsonKeyLine(rawPkg, scriptName);
          pushViolation({
            rule: 'sync_sdk_core',
            file: 'package.json',
            line,
            message: `Legacy "${TOK_SYNC_SCRIPT}" copy script must be eliminated in favor of pinned @morpheus/* packages`,
            snippet: `"${scriptName}": "${scriptCmd}"`,
          });
        }
      }
    }

    if (spec) {
      const allowedDeps = new Set([spec.packageName, ...(spec.allowedWorkspaceDependencies ?? [])]);
      for (const depField of ['dependencies', 'devDependencies', 'peerDependencies']) {
        const deps = pkg[depField];
        if (!deps || typeof deps !== 'object') continue;
        for (const [depName, depVer] of Object.entries(deps)) {
          if ((depName.startsWith('@morpheus/') || depName.startsWith('@spatiallang/')) && !allowedDeps.has(depName)) {
            const line = findJsonKeyLine(rawPkg, depName);
            pushViolation({
              rule: 'disallowed_dependency',
              file: 'package.json',
              line,
              message: `${repoId} (${spec.packageName}) may not depend on "${depName}" (dependency direction / cycle violation)`,
              snippet: `"${depName}": "${depVer}"`,
            });
          }
        }
      }
    }
  }

  const allFiles = collectFiles(repoRoot);
  const allCodeFiles = allFiles.filter((f) => CODE_EXTENSIONS.has(path.extname(f).toLowerCase()));
  const codeFileSet = new Set(allCodeFiles);
  const adjacency = new Map();

  for (const absFile of allFiles) {
    const relPath = path.relative(repoRoot, absFile).replace(/\\/g, '/');
    const ext = path.extname(absFile).toLowerCase();
    const baseName = path.basename(absFile);

    if (baseName === TOK_SYNC_FILE || baseName === TOK_SYNC_JSON) {
      pushViolation({
        rule: 'sync_sdk_core',
        file: relPath,
        line: 1,
        message: `Legacy sibling core-sync artifact "${baseName}" must be removed`,
      });
    }

    if (!CODE_EXTENSIONS.has(ext) && !SQL_EXTENSIONS.has(ext)) {
      continue;
    }

    const raw = fs.readFileSync(absFile, 'utf8');
    const rawLines = raw.split(/\r?\n/);
    const isTest = isTestFilePath(relPath);
    const isGeneratedDts = relPath.startsWith('generated/');
    const isMigrationManifest = relPath === 'migrations/R0-hosted-baseline-manifest.json';
    const isRuntimeIntegrationTest = repoId === 'morpheus-runtime' && isTest;

    if (CODE_EXTENSIONS.has(ext) && !isGeneratedDts) {
      const clean = stripCommentsPreservingLines(raw);
      const specs = extractModuleSpecifiers(clean);

      for (const ref of specs) {
        const resolved = ref.specifier.startsWith('.')
          ? path.resolve(path.dirname(absFile), ref.specifier)
          : null;
        const escapesRepo = resolved !== null
          && path.relative(repoRoot, resolved).startsWith('..');

        if (escapesRepo || referencesSiblingRepo(ref.specifier)) {
          pushViolation({
            rule: 'sibling_import',
            file: relPath,
            line: ref.line,
            message: `Sibling relative source reference "${ref.specifier}" escapes repository boundary`,
            snippet: extractLineSnippet(rawLines, ref.line),
          });
          continue;
        }

        const morpheusPkg = packageNameFromSpecifier(ref.specifier);
        if (morpheusPkg && spec) {
          const allowed = new Set([spec.packageName, ...(spec.allowedWorkspaceDependencies ?? [])]);
          if (!allowed.has(morpheusPkg)) {
            pushViolation({
              rule: 'disallowed_dependency',
              file: relPath,
              line: ref.line,
              message: `Disallowed package import "${ref.specifier}" violates Morpheus dependency direction`,
              snippet: extractLineSnippet(rawLines, ref.line),
            });
          }
          const subPath = ref.specifier.slice(morpheusPkg.length);
          if (subPath.startsWith('/src/')) {
            pushViolation({
              rule: 'sibling_import',
              file: relPath,
              line: ref.line,
              message: `Deep import into package internals "${ref.specifier}" bypasses package.json#exports`,
              snippet: extractLineSnippet(rawLines, ref.line),
            });
          }
        }

        if (ref.specifier.startsWith('.') && (ref.kind === 'import' || ref.kind === 'export_from' || ref.kind === 'dynamic_import' || ref.kind === 'require')) {
          const target = resolveInternalTarget(absFile, ref.specifier, codeFileSet);
          if (target) {
            if (!adjacency.has(absFile)) adjacency.set(absFile, []);
            adjacency.get(absFile).push({ target, line: ref.line });
          }
        }
      }

      // Check legacy patterns line-by-line on comment-stripped JS/TS code
      const cleanLines = clean.split(/\r?\n/);
      const allowedSchemas = getAllowedSchemasForFile(relPath, spec);

      for (let idx = 0; idx < cleanLines.length; idx += 1) {
        const lineNum = idx + 1;
        const lineText = cleanLines[idx];

        if (RX_STAGE2_SA_ROOT.test(lineText)) {
          pushViolation({
            rule: 'stage2_sa_root',
            file: relPath,
            line: lineNum,
            message: `Legacy ${TOK_STAGE2} dynamic root lookup must be replaced by @morpheus/contracts`,
            snippet: extractLineSnippet(rawLines, lineNum),
          });
        }

        if (RX_SYNC_SDK_CORE.test(lineText)) {
          pushViolation({
            rule: 'sync_sdk_core',
            file: relPath,
            line: lineNum,
            message: `Legacy ${TOK_SYNC_SCRIPT} copy mechanism reference must be removed`,
            snippet: extractLineSnippet(rawLines, lineNum),
          });
        }

        if (!isRuntimeIntegrationTest && allowedSchemas !== null) {
          RX_PRIVATE_SCHEMA_REF.lastIndex = 0;
          let sm;
          while ((sm = RX_PRIVATE_SCHEMA_REF.exec(lineText)) !== null) {
            const schemaName = sm[1];
            if (!allowedSchemas.has(schemaName)) {
              pushViolation({
                rule: 'cross_schema_sql',
                file: relPath,
                line: lineNum,
                message: `Cross-schema SQL reference "${sm[0]}" is forbidden inside ${repoId} (allowed: ${[...allowedSchemas].join(', ') || 'none'})`,
                snippet: extractLineSnippet(rawLines, lineNum),
              });
            }
          }
        }

        if (!isMigrationManifest) {
          if (RX_PUBLIC_SA.test(lineText) || RX_STUDIO_PREFS.test(lineText) || RX_PUBLIC_STUDIO_LEGACY.test(lineText)) {
            RX_PUBLIC_SA.lastIndex = 0;
            RX_STUDIO_PREFS.lastIndex = 0;
            RX_PUBLIC_STUDIO_LEGACY.lastIndex = 0;
            pushViolation({
              rule: 'legacy_public_table',
              file: relPath,
              line: lineNum,
              message: `Legacy ${TOK_PUBLIC_SA}* / ${TOK_STUDIO_PREFS} table access is retired in v2`,
              snippet: extractLineSnippet(rawLines, lineNum),
            });
          }

          if (RX_PUBLIC_BUSINESS_DDL.test(lineText)) {
            RX_PUBLIC_BUSINESS_DDL.lastIndex = 0;
            pushViolation({
              rule: 'public_business_ddl',
              file: relPath,
              line: lineNum,
              message: 'DDL in public schema is forbidden in v2; use repo private schema',
              snippet: extractLineSnippet(rawLines, lineNum),
            });
          }
        }

        if (!isTest) {
          if (RX_LEGACY_WALLET.test(lineText) || RX_LEGACY_REPLICATE_CODE.test(lineText)) {
            RX_LEGACY_WALLET.lastIndex = 0;
            RX_LEGACY_REPLICATE_CODE.lastIndex = 0;
            pushViolation({
              rule: 'legacy_wallet_or_replicate',
              file: relPath,
              line: lineNum,
              message: 'Legacy Morpheus Wallet or Replicate fallback code is retired under Goal 9 BYO Higgsfield-only policy',
              snippet: extractLineSnippet(rawLines, lineNum),
            });
          }
        }
      }
    }

    if (SQL_EXTENSIONS.has(ext)) {
      const allowedSchemas = getAllowedSchemasForFile(relPath, spec);
      for (let idx = 0; idx < rawLines.length; idx += 1) {
        const lineNum = idx + 1;
        const lineText = rawLines[idx];
        const trimmed = lineText.trim();
        if (trimmed.startsWith('--')) continue;

        if (allowedSchemas !== null) {
          RX_PRIVATE_SCHEMA_REF.lastIndex = 0;
          let sm;
          while ((sm = RX_PRIVATE_SCHEMA_REF.exec(lineText)) !== null) {
            if (!allowedSchemas.has(sm[1])) {
              pushViolation({
                rule: 'cross_schema_sql',
                file: relPath,
                line: lineNum,
                message: `Cross-schema SQL reference "${sm[0]}" is forbidden inside ${repoId}`,
                snippet: trimmed.slice(0, 180),
              });
            }
          }
        }

        if (RX_PUBLIC_SA.test(lineText) || RX_STUDIO_PREFS.test(lineText) || RX_PUBLIC_STUDIO_LEGACY.test(lineText)) {
          RX_PUBLIC_SA.lastIndex = 0;
          RX_STUDIO_PREFS.lastIndex = 0;
          RX_PUBLIC_STUDIO_LEGACY.lastIndex = 0;
          pushViolation({
            rule: 'legacy_public_table',
            file: relPath,
            line: lineNum,
            message: `Legacy ${TOK_PUBLIC_SA}* / ${TOK_STUDIO_PREFS} SQL reference is retired in v2`,
            snippet: trimmed.slice(0, 180),
          });
        }

        if (RX_PUBLIC_BUSINESS_DDL.test(lineText)) {
          RX_PUBLIC_BUSINESS_DDL.lastIndex = 0;
          pushViolation({
            rule: 'public_business_ddl',
            file: relPath,
            line: lineNum,
            message: 'DDL in public schema is forbidden in v2; use repo private schema',
            snippet: trimmed.slice(0, 180),
          });
        }

        if (RX_LEGACY_WALLET.test(lineText)) {
          RX_LEGACY_WALLET.lastIndex = 0;
          pushViolation({
            rule: 'legacy_wallet_or_replicate',
            file: relPath,
            line: lineNum,
            message: 'Legacy wallet SQL table/column is forbidden under Goal 9 BYO zero-wallet policy',
            snippet: trimmed.slice(0, 180),
          });
        }
      }
    }
  }

  for (const c of detectImportCycles(adjacency, repoRoot)) {
    pushViolation({
      rule: 'import_cycle',
      file: c.file,
      line: c.line,
      message: `Circular module import cycle detected: ${c.cycle.join(' -> ')}`,
    });
  }

  const byRule = {};
  for (const v of violations) {
    byRule[v.rule] = (byRule[v.rule] ?? 0) + 1;
  }

  return {
    ok: violations.length === 0,
    repoId,
    packageName: pkg?.name ?? null,
    rootDir: repoRoot,
    filesScanned: allFiles.length,
    violations,
    byRule,
  };
}

function parseCliArgs(argv) {
  const repos = [];
  let verifyLock = false;
  let strictExports = false;
  let json = false;
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--repo' && argv[i + 1]) {
      repos.push(argv[i + 1]);
      i += 1;
    } else if (arg === '--verify-lock') {
      verifyLock = true;
    } else if (arg === '--strict-exports') {
      strictExports = true;
    } else if (arg === '--json') {
      json = true;
    }
  }
  return { repos, verifyLock, strictExports, json };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = parseCliArgs(process.argv.slice(2));
  const reports = [];
  let lockResult = null;
  let failed = false;

  if (args.verifyLock || args.repos.length === 0) {
    lockResult = checkReleaseLock();
    if (!lockResult.valid) failed = true;
  }

  const targetRepos = args.repos.length > 0 ? args.repos : [path.resolve(fileURLToPath(new URL('../..', import.meta.url)))];
  for (const dir of targetRepos) {
    const report = lintRepository(dir, { strictExports: args.strictExports });
    reports.push(report);
    if (!report.ok) failed = true;
  }

  if (args.json) {
    console.log(JSON.stringify({ ok: !failed, lockResult, reports }, null, 2));
  } else {
    if (lockResult) {
      console.log(`[release-lock] ${lockResult.valid ? 'OK' : 'MISMATCH'} (contracts=${lockResult.contractVersion}, digest=${lockResult.modelRegistryDigest})`);
      for (const m of lockResult.mismatches) {
        console.error(`  - ${m.field}: ${m.detail} (expected=${m.expected}, actual=${m.actual})`);
      }
    }
    for (const r of reports) {
      console.log(`[boundary-lint] ${r.repoId} (${r.filesScanned} files): ${r.ok ? 'PASS' : `${r.violations.length} violation(s)`}`);
      for (const v of r.violations.slice(0, 25)) {
        console.log(`  - [${v.rule}] ${v.fileLine} — ${v.message}`);
      }
      if (r.violations.length > 25) {
        console.log(`  ... and ${r.violations.length - 25} more`);
      }
    }
  }
  process.exitCode = failed ? 1 : 0;
}
