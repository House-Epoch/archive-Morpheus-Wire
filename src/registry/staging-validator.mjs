import { createHash } from 'node:crypto';
import { readFile, readdir } from 'node:fs/promises';
import { isAbsolute, relative, resolve } from 'node:path';

const SEMVER = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?$/u;
const CODE = /^[a-z][a-z0-9]{1,2}$/u;
const DOTTED_ID = /^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9_]*)+$/u;
const SHA256 = /^sha256:[0-9a-f]{64}$/u;
const KINDS = new Set(['primitive', 'static_mesh', 'dynamic_mesh', 'module', 'prefab', 'prop', 'assembly']);
const TIERS = new Set(['A', 'B', 'C', 'primitive']);
const CONTEXTS = new Set(['world', 'acts', 'any']);
const AFFORDANCES = new Set(['SIT', 'LAY', 'SURF', 'HOLD', 'CONT', 'PORTAL', 'ANCHOR', 'LIT']);
const MOUNTS = new Set(['floor', 'wall', 'ceiling']);
const ORIENTATIONS = new Set(['none', 'front', 'surface', 'seeded']);
const CANDIDATE_FIELDS = new Set([
  '$schema',
  'format',
  'formatVersion',
  'version',
  'code',
  'id',
  'kind',
  'tier',
  'category',
  'contexts',
  'affordances',
  'placement',
  'anchorSets',
  'semantics',
  'preview',
  'deterministicFixture',
]);
const PLACEMENT_FIELDS = new Set([
  'footprint',
  'frontClearance',
  'mount',
  'wallAffinity',
  'cornerAffinity',
  'orient',
]);
const PREVIEW_FIELDS = new Set(['shape', 'size', 'color']);
const FIXTURE_FIELDS = new Set(['path', 'seed', 'sha256']);

function isObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function positivePair(value) {
  return Array.isArray(value) && value.length === 2 && value.every((item) => Number.isFinite(item) && item > 0);
}

function unitInterval(value) {
  return Number.isFinite(value) && value >= 0 && value <= 1;
}

function hasOnlyFields(value, allowed) {
  return isObject(value) && Object.keys(value).every((key) => allowed.has(key));
}

function safeText(value, max = 180) {
  return String(value ?? '')
    .replace(/[\u0000-\u001f\u007f]/gu, ' ')
    .replace(/\s+/gu, ' ')
    .trim()
    .slice(0, max);
}

function issue(code, target, message, suggestion) {
  return Object.freeze({ code, target: safeText(target, 120), message: safeText(message), suggestion: safeText(suggestion) });
}

export function formatRegistryRepairLine(item) {
  return (
    'E! ' +
    item.code +
    ' target=' +
    JSON.stringify(item.target || 'candidate') +
    ' message=' +
    JSON.stringify(item.message) +
    (item.suggestion ? ' sugg=' + JSON.stringify(item.suggestion) : '')
  );
}

export function editDistance(left, right) {
  const a = String(left);
  const b = String(right);
  const row = Array.from({ length: b.length + 1 }, (_, index) => index);
  for (let i = 1; i <= a.length; i += 1) {
    let diagonal = row[0];
    row[0] = i;
    for (let j = 1; j <= b.length; j += 1) {
      const previous = row[j];
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, diagonal + (a[i - 1] === b[j - 1] ? 0 : 1));
      diagonal = previous;
    }
  }
  return row[b.length];
}

export function fixtureSha256(bytes) {
  return 'sha256:' + createHash('sha256').update(bytes).digest('hex');
}

function allCanonicalIds(registry) {
  const groups = [
    registry.statements,
    registry.materials,
    registry.relations,
    registry.poses,
    registry.cameras,
    registry.rules,
    registry.entries,
  ];
  return new Set(groups.flatMap((items) => (items ?? []).map((item) => item.id)));
}

function allCanonicalCodes(registry) {
  const groups = [registry.materials, registry.relations, registry.poses, registry.cameras, registry.rules, registry.entries];
  return new Set(groups.flatMap((items) => (items ?? []).map((item) => item.code)));
}

async function validateFixture(candidate, issues, target, stagingDirectory) {
  const fixture = candidate.deterministicFixture;
  if (!isObject(fixture)) {
    issues.push(issue('REG108', target, 'deterministicFixture is required', 'attach path, seed, and sha256'));
    return;
  }
  if (!hasOnlyFields(fixture, FIXTURE_FIELDS)) {
    issues.push(issue('REG100', target, 'deterministicFixture contains unknown fields', 'remove fields outside path, seed, sha256'));
  }
  if (typeof fixture.path !== 'string' || !fixture.path.endsWith('.json')) {
    issues.push(issue('REG108', target, 'deterministicFixture.path must name a JSON fixture', 'use fixtures/name.fixture.json'));
  }
  if (!Number.isSafeInteger(fixture.seed) || fixture.seed < 0) {
    issues.push(issue('REG108', target, 'deterministicFixture.seed must be a non-negative safe integer', 'set a fixed integer seed'));
  }
  if (!SHA256.test(fixture.sha256 ?? '')) {
    issues.push(issue('REG108', target, 'deterministicFixture.sha256 must be a lowercase SHA-256 stamp', 'set sha256:<64 hex>'));
  }
  if (typeof fixture.path !== 'string' || !fixture.path.endsWith('.json') || !SHA256.test(fixture.sha256 ?? '')) return;

  const fixturePath = resolve(stagingDirectory, fixture.path);
  const relativePath = relative(stagingDirectory, fixturePath);
  if (!relativePath || relativePath.startsWith('..') || isAbsolute(relativePath)) {
    issues.push(issue('REG108', target, 'fixture must stay inside registry/staging', 'use a relative fixtures/... path'));
    return;
  }
  try {
    const bytes = await readFile(fixturePath);
    if (fixtureSha256(bytes) !== fixture.sha256) {
      issues.push(issue('REG109', target, 'fixture SHA-256 does not match referenced bytes', 'refresh the fixture stamp'));
    }
  } catch {
    issues.push(issue('REG108', target, 'deterministic fixture cannot be read', 'add the referenced fixture under registry/staging'));
  }
}

export async function validateRegistryCandidate(candidate, options) {
  const registry = options.registry;
  const peers = options.peers ?? [];
  const target = options.target ?? 'candidate';
  const stagingDirectory = resolve(options.stagingDirectory);
  const issues = [];

  if (!isObject(candidate)) {
    issues.push(issue('REG100', target, 'candidate must be a JSON object', 'emit one candidate object'));
  } else {
    if (!hasOnlyFields(candidate, CANDIDATE_FIELDS)) {
      issues.push(issue('REG100', target, 'candidate contains unknown fields', 'remove properties outside the staging schema'));
    }
    if (candidate.format !== 'spatiallang-registry-candidate' || candidate.formatVersion !== '1.0.0') {
      issues.push(issue('REG100', target, 'candidate format must be spatiallang-registry-candidate@1.0.0', 'set format and formatVersion'));
    }
    if (!SEMVER.test(candidate.version ?? '')) {
      issues.push(issue('REG101', target, 'candidate version must be semantic version', 'set version like 1.0.0'));
    }
    if (!CODE.test(candidate.code ?? '')) {
      issues.push(issue('REG102', target, 'code must be 2-3 lowercase ASCII characters', 'choose an unused 2-3 character code'));
    }
    if (!DOTTED_ID.test(candidate.id ?? '')) {
      issues.push(issue('REG103', target, 'id must be a stable lowercase dotted semantic ID', 'use mesh.category.name'));
    }
    if (!KINDS.has(candidate.kind)) {
      issues.push(issue('REG100', target, 'kind is not supported', 'use a registry catalog kind'));
    }
    if (!TIERS.has(candidate.tier)) {
      issues.push(issue('REG100', target, 'tier is not supported', 'use C for a new farm candidate'));
    }
    if (typeof candidate.category !== 'string' || !/^[a-z][a-z0-9_-]*$/u.test(candidate.category)) {
      issues.push(issue('REG100', target, 'category must be a lowercase registry category', 'set the matching catalog category'));
    }
    if (
      !Array.isArray(candidate.contexts) ||
      candidate.contexts.length === 0 ||
      new Set(candidate.contexts).size !== candidate.contexts.length ||
      candidate.contexts.some((value) => !CONTEXTS.has(value))
    ) {
      issues.push(issue('REG100', target, 'contexts must be a unique non-empty world/acts/any array', 'set contexts to ["world"]'));
    }
    if (
      !Array.isArray(candidate.affordances) ||
      new Set(candidate.affordances).size !== candidate.affordances.length ||
      candidate.affordances.some((value) => !AFFORDANCES.has(value))
    ) {
      issues.push(issue('REG100', target, 'affordances must contain unique registry affordance tags', 'remove unknown or repeated tags'));
    }
    if (typeof candidate.semantics !== 'string' || candidate.semantics.trim().length < 8) {
      issues.push(issue('REG100', target, 'semantics must explain the candidate behavior', 'add a concise semantic description'));
    }

    const placement = candidate.placement;
    if (
      !isObject(placement) ||
      !hasOnlyFields(placement, PLACEMENT_FIELDS) ||
      !positivePair(placement.footprint) ||
      !positivePair(placement.frontClearance) ||
      !MOUNTS.has(placement.mount) ||
      !unitInterval(placement.wallAffinity) ||
      !unitInterval(placement.cornerAffinity) ||
      !ORIENTATIONS.has(placement.orient)
    ) {
      issues.push(
        issue(
          'REG107',
          target,
          'placement must define footprint, frontClearance, mount, affinities, and orient',
          'supply complete deterministic placement metadata',
        ),
      );
    }
    if (!Array.isArray(candidate.anchorSets)) {
      issues.push(issue('REG107', target, 'anchorSets must be an array, empty when no sockets exist', 'set anchorSets to []'));
    }

    const preview = candidate.preview;
    if (
      !isObject(preview) ||
      !hasOnlyFields(preview, PREVIEW_FIELDS) ||
      typeof preview.shape !== 'string' ||
      !Array.isArray(preview.size) ||
      preview.size.length !== 3 ||
      preview.size.some((value) => !Number.isFinite(value) || value <= 0) ||
      !/^#[0-9a-fA-F]{6}$/u.test(preview.color ?? '')
    ) {
      issues.push(issue('REG100', target, 'preview must define shape, positive 3D size, and hex color', 'add deterministic preview metadata'));
    }

    const canonicalCodes = allCanonicalCodes(registry);
    const canonicalIds = allCanonicalIds(registry);
    if (canonicalCodes.has(candidate.code) || peers.some((peer) => peer.code === candidate.code)) {
      issues.push(issue('REG104', target, 'code collides with a canonical or staged code', 'choose a unique code'));
    }
    if (canonicalIds.has(candidate.id) || peers.some((peer) => peer.id === candidate.id)) {
      issues.push(issue('REG105', target, 'id collides with a canonical or staged semantic ID', 'choose a unique semantic ID'));
    }

    if (CODE.test(candidate.code ?? '') && typeof candidate.category === 'string') {
      const comparable = [
        ...(registry.entries ?? []).filter((entry) => entry.category === candidate.category),
        ...peers.filter((peer) => peer.category === candidate.category),
      ];
      const tooClose = comparable.find((entry) => editDistance(candidate.code, entry.code) < 2);
      if (tooClose && tooClose.code !== candidate.code) {
        issues.push(
          issue(
            'REG106',
            target,
            'code is edit-distance 1 from same-category code ' + tooClose.code,
            'choose a code at edit-distance 2 or greater',
          ),
        );
      }
    }

    await validateFixture(candidate, issues, target, stagingDirectory);
  }

  return Object.freeze({
    ok: issues.length === 0,
    target,
    candidate,
    issues: Object.freeze(issues),
    repairLines: Object.freeze(issues.map(formatRegistryRepairLine)),
  });
}

async function candidateFiles(directory) {
  const files = [];
  for (const item of await readdir(directory, { withFileTypes: true })) {
    const path = resolve(directory, item.name);
    if (item.isDirectory()) files.push(...(await candidateFiles(path)));
    else if (item.isFile() && item.name.endsWith('.candidate.json')) files.push(path);
  }
  return files.sort((a, b) => a.localeCompare(b));
}

export async function validateStagingDirectory({ registry, stagingDirectory }) {
  const directory = resolve(stagingDirectory);
  let files;
  try {
    files = await candidateFiles(directory);
  } catch {
    const item = issue('REG110', directory, 'registry staging directory cannot be read', 'create registry/staging');
    return { ok: false, files: 0, valid: 0, issues: [item], repairLines: [formatRegistryRepairLine(item)], results: [] };
  }

  const peers = [];
  const results = [];
  const parseIssues = [];
  for (const file of files) {
    const target = relative(directory, file).replaceAll('\\', '/');
    let candidate;
    try {
      candidate = JSON.parse(await readFile(file, 'utf8'));
    } catch {
      const item = issue('REG100', target, 'candidate is not valid JSON', 'repair the JSON document');
      parseIssues.push(item);
      continue;
    }
    const result = await validateRegistryCandidate(candidate, {
      registry,
      peers,
      target,
      stagingDirectory: directory,
    });
    results.push(result);
    peers.push(candidate);
  }
  const issues = [...parseIssues, ...results.flatMap((result) => result.issues)];
  return Object.freeze({
    ok: issues.length === 0,
    files: files.length,
    valid: results.filter((result) => result.ok).length,
    issues: Object.freeze(issues),
    repairLines: Object.freeze(issues.map(formatRegistryRepairLine)),
    results: Object.freeze(results),
  });
}
