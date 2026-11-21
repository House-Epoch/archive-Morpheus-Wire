const registry = new Map();
const TTL_MS = 30 * 60 * 1000;
const RUNNING_TTL_MS = 6 * 60 * 60 * 1000;
const MAX_ENTRIES = 128;
const MAX_REFUSALS = 20;
const MAX_REASON = 500;
const MAX_DIAGNOSTIC = 1200;

const scopeKey = ({ owner, project_id, workspace_id, wave_id }) =>
  [owner, project_id, workspace_id ?? '', wave_id].map(v => String(v ?? '')).join('|');
const nowIso = () => new Date().toISOString();
const bounded = (value, max) => typeof value === 'string' ? value.slice(0, max) : undefined;

function lintDetails(details) {
  if (!details || details.phase !== 'world_apply' || details.terminal_reason !== 'lint_exhausted') return undefined;
  const last = details.last_lint;
  const diagnostic = typeof last?.diagnostic === 'string' && /^Lint Status: \d+ Errors; codes: [A-Z][A-Z0-9_]*(?:, [A-Z][A-Z0-9_]*)*$/.test(last.diagnostic)
    ? last.diagnostic.slice(0, MAX_DIAGNOSTIC) : '';
  return {
    phase: 'world_apply',
    terminal_reason: 'lint_exhausted',
    reason: details.reason === 'SpatialLang lint rejected every candidate through the world build rounds.'
      ? details.reason : 'SpatialLang lint rejected every candidate through the world build rounds.',
    rounds: Number.isInteger(details.rounds) ? details.rounds : null,
    lint_rounds: Number.isInteger(details.lint_rounds) ? details.lint_rounds : null,
    last_lint: last ? {
      round: Number.isInteger(last.round) ? last.round : null,
      ...(typeof last.candidate_sha256 === 'string' && /^[a-f0-9]{64}$/.test(last.candidate_sha256) ? { candidate_sha256: last.candidate_sha256 } : {}),
      diagnostic,
      diagnostic_truncated: last.diagnostic_truncated === true,
    } : null,
  };
}

function safeRefusal(result) {
  const details = lintDetails(result?.details);
  const rawCode = bounded(result?.code ?? result?.error, 100);
  const code = rawCode && /^[A-Za-z0-9_.:-]+$/.test(rawCode) ? rawCode : 'unknown';
  return {
    item: bounded(result?.item, 200) ?? null,
    code,
    reason: details?.reason ?? 'Preparation refused.',
    ...(details ? { details } : {}),
  };
}

function prune(now = Date.now()) {
  for (const [key, entry] of registry) {
    if (now - entry.updated_at_ms > (entry.state === 'running' ? RUNNING_TTL_MS : TTL_MS)) registry.delete(key);
  }
  while (registry.size > MAX_ENTRIES) registry.delete(registry.keys().next().value);
}

export function beginWavePreparation(scope, total) {
  prune();
  const entry = {
    scope: { owner: scope.owner, project_id: scope.project_id, workspace_id: scope.workspace_id, wave_id: scope.wave_id },
    state: 'running',
    source: 'process_local',
    durable: false,
    items: Number.isInteger(total) ? total : 0,
    completed: 0,
    prepared: 0,
    refused: 0,
    refused_items: [],
    omitted_refusals: 0,
    active_item: null,
    started_at: nowIso(),
    updated_at: nowIso(),
    updated_at_ms: Date.now(),
    worldFailures: new Map(),
  };
  registry.set(scopeKey(scope), entry);
  prune();
  return entry;
}

export function startWavePreparationItem(entry, item) {
  if (!entry || entry.state !== 'running') return;
  entry.active_item = {
    key: bounded(item?.key, 200) ?? null,
    route: bounded(item?.route, 80) ?? null,
    phase: 'prepare_wave_item',
  };
  entry.updated_at = nowIso();
  entry.updated_at_ms = Date.now();
}

export function finishWavePreparationItem(entry, result) {
  if (!entry || entry.state !== 'running') return;
  entry.completed++;
  entry.active_item = null;
  if (result?.error) {
    entry.refused++;
    if (entry.refused_items.length < MAX_REFUSALS) entry.refused_items.push(safeRefusal(result));
    else entry.omitted_refusals++;
  } else {
    entry.prepared++;
  }
  entry.updated_at = nowIso();
  entry.updated_at_ms = Date.now();
}

export function touchWavePreparation(entry) {
  if (!entry || entry.state !== 'running') return;
  entry.updated_at = nowIso();
  entry.updated_at_ms = Date.now();
}

export function completeWavePreparation(entry) {
  if (!entry) return;
  entry.state = 'complete';
  entry.active_item = null;
  entry.updated_at = nowIso();
  entry.updated_at_ms = Date.now();
}

export function readWavePreparation(scope) {
  prune();
  const entry = registry.get(scopeKey(scope));
  if (!entry) return { state: 'unknown', source: 'process_local', durable: false };
  return {
    state: entry.state,
    source: entry.source,
    durable: entry.durable,
    items: entry.items,
    completed: entry.completed,
    prepared: entry.prepared,
    refused: entry.refused,
    refused_items: entry.refused_items.map(x => ({ ...x, ...(x.details ? { details: { ...x.details, ...(x.details.last_lint ? { last_lint: { ...x.details.last_lint } } : {}) } } : {}) })),
    ...(entry.omitted_refusals ? { omitted_refusals: entry.omitted_refusals } : {}),
    active_item: entry.active_item ? { ...entry.active_item } : null,
    started_at: entry.started_at,
    updated_at: entry.updated_at,
  };
}
