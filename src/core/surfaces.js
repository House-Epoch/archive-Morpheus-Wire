import { DOMAIN_CODES } from './db.js';
import { DISPLAY, markdown } from './markdown.js';

export const DIRECTIVE = '<mcp_display_directive>Show the person the tables, diagram and links below exactly as written. Do not summarize, reorder or drop rows.</mcp_display_directive>';
const text = value => ({ type: 'text', text: value });

// What the host model reads on the inline-app surface (docs/contracts/llm-digest.md): every id it may act on, in a
// compact form, about 1,500 tokens at most. The full payload travels in _meta['mw/payload'] to the inspector only.
const LIST_MAX = 60, STRING_MAX = 200, BUDGET = 6000;
// Tools whose point is text for the model to read keep it (up to their own paging limits).
// Vault reads are budgeted by the tool itself, so their notes keep their bodies.
const TEXT_RENDERS = new Set(['document', 'doctrine', 'files', 'pack', 'vault', 'export', 'plan']);
const ID_KEYS = new Set(['id', 'cid', 'scope', 'type', 'version', 'is_stale', 'label', 'name', 'title', 'asset_id', 'association_id', 'role', 'status',
  'path', 'revision', 'document_revision', 'mime_type', 'stage', 'kind', 'in_window', 'seq', 'media_state', 'created', 'changed', 'from_cid', 'to_cid',
  'from', 'to', 'is_primary_thumbnail', 'bytes', 'size', 'tool', 'provider', 'connected', 'board_id', 'cids', 'action', 'at']);
const SKIP = new Set(['object_path', 'url', 'previews', 'signedUrl', 'token', '_view', 'node_id', 'revision_id', 'onboarding', 'metadata', 'input_hash', 'fields', 'body']);

const cut = (s, n = STRING_MAX) => (typeof s === 'string' && s.length > n ? s.slice(0, n) + '…' : s);
const at = (cid, scope) => cid + (scope ? '@' + scope : '');
// One line per story node: cid[@scope] type vN [STALE] "label".
export const nodeLine = n => [at(n.cid, n.scope), n.type, n.version != null ? 'v' + n.version : null, n.in_window && n.in_window !== 'first_degree' ? n.in_window : null,
  n.is_stale ? 'STALE' : null, (n.label || n.title || n.name) && (n.label || n.title || n.name) !== n.cid ? JSON.stringify(cut(n.label || n.title || n.name, 60)) : null].filter(Boolean).join(' ');
const edgeLine = e => {
  const from = e.from?.cid ? at(e.from.cid, e.from.scope) : at(e.from_cid, e.from_scope), to = e.to?.cid ? at(e.to.cid, e.to.scope) : at(e.to_cid, e.to_scope);
  return from + ' -' + (e.type || 'related_to') + '-> ' + to;
};
const isNode = o => o && typeof o === 'object' && typeof o.cid === 'string' && !('asset_id' in o) && !('association_id' in o);
const isEdge = o => o && typeof o === 'object' && (('from_cid' in o && 'to_cid' in o) || (o.from?.cid && o.to?.cid));

function slim(value, depth, strings) {
  if (typeof value === 'string') return cut(value, strings);
  if (value === null || typeof value !== 'object') return value;
  if (depth > 4) return undefined;
  if (Array.isArray(value)) return value.slice(0, LIST_MAX).map(x => isEdge(x) ? edgeLine(x) : isNode(x) ? nodeLine(x) : x && typeof x === 'object' && !Array.isArray(x) ? pick(x, depth, strings) : slim(x, depth + 1, strings));
  const out = {};
  for (const [k, v] of Object.entries(value)) {
    if (SKIP.has(k) && strings === STRING_MAX) continue;
    const s = slim(v, depth + 1, strings);
    if (s === undefined) continue;
    out[k] = s;
    if (Array.isArray(v) && v.length > LIST_MAX) out[k + '_total'] = v.length;
  }
  return out;
}
function pick(o, depth, strings) {
  const keys = Object.keys(o).filter(k => ID_KEYS.has(k));
  if (!keys.length) return slim(o, depth + 1, strings);
  return Object.fromEntries(keys.map(k => [k, slim(o[k], depth + 1, strings)]).filter(([, v]) => v !== undefined));
}

const stageView = s => s && s.stages ? {
  current: s.current_stage, recommended: s.recommended_next_stage, allowed: s.next_allowed_stages,
  statuses: s.stages.map(x => x.id + ':' + x.status).join(' '),
  ...(s.missing_dependencies?.length ? { missing: s.missing_dependencies } : {}),
} : undefined;

// Tool-specific views; everything else goes through slim().
const VIEWS = {
  window: d => d.not_modified ? { not_modified: true } : {
    window: d.window.start_chr_index + '..' + (d.window.start_chr_index + d.chr_events.length - 1) + '/' + d.window.total_chr,
    has_prev: d.window.has_prev, has_next: d.window.has_next, scope: d.scope,
    chr_events: d.chr_events.map(e => [e.cid, '#' + e.seq, 'v' + e.version, e.media_state, e.is_stale ? 'STALE' : null, JSON.stringify(cut(e.label, 80))].filter(Boolean).join(' ')),
    nodes: d.nodes.map(nodeLine),
    links: d.edges.slice(0, 80).map(edgeLine),
    media: d.associations.map(a => [at(a.cid, a.scope), a.role, a.asset_id, a.is_stale ? 'STALE' : null].filter(Boolean).join(' ')),
    truncated: d.truncated || undefined,
  },
  workspace: d => d.projects ? { projects: d.projects.map(p => ({ id: p.id, name: p.name, revision: p.revision })) } : {
    graph: { nodes: d.graph.nodes.map(nodeLine), edges_total: d.graph.edges.length, counts: d.graph.counts },
    media: d.media.map(a => [a.asset_id, a.mime_type, a.status].join(' ')),
    documents: d.documents.map(x => x.path + ' r' + x.revision),
    selection: d.selection ?? null,
    ...(d.chr_window?.window ? { chr_window: d.chr_window.window.total_chr ? (d.chr_window.window.start_chr_index + 1) + '..' + (d.chr_window.window.start_chr_index + d.chr_window.chr_events.length) + ' of ' + d.chr_window.window.total_chr + ' CHR events' : 'no CHR events yet' } : {}),
    ...(Array.isArray(d.issues) ? { issues: d.issues.map(i => i.kind + ' ' + (i.cid || i.from_cid || '')) } : {}),
  },
  // get_project_state carries everything; complete_stage and reopen_stage return only the stage (and its id).
  state: d => d.not_modified ? { not_modified: true } : !d.counts ? { stage_id: d.stage_id, project_revision: d.project_revision } : {
    counts: d.counts, stale: d.stale.map(s => at(s.cid, s.scope) + ' ' + cut(s.stale_reason, 80)), cut: d.cut,
    recent: d.recent.map(r => r.action + ' ' + r.idempotency_key), jobs: d.jobs, budgets: d.budgets,
    ...(d.levels?.length ? { levels: d.levels.map(l => l.level + ':' + l.status + ' (' + l.notes + ')').join(' ') } : {}),
  },
  node: d => ({
    node: nodeLine(d), fields: slim(d.fields, 2, STRING_MAX), body: cut(d.body, 600), locked: d.locked, versions: d.versions, stale_reason: d.stale_reason ?? undefined,
    edges_out: d.edges_out.map(e => edgeLine({ from: { cid: d.cid, scope: d.scope }, to: e.to, type: e.type })),
    edges_in: d.edges_in.map(e => edgeLine({ from: e.from, to: { cid: d.cid, scope: d.scope }, type: e.type })),
    media: d.associations.map(a => [a.role, a.asset_id, a.is_primary_thumbnail ? 'primary' : null, a.is_stale ? 'STALE' : null].filter(Boolean).join(' ')),
  }),
};

function shrink(value) {
  // Halve the longest list until the digest fits the budget.
  for (let i = 0; i < 12 && JSON.stringify(value).length > BUDGET; i++) {
    let longest = null;
    const visit = (o, depth = 0) => {
      if (!o || typeof o !== 'object' || depth > 4) return;
      for (const [k, v] of Object.entries(o)) {
        if (Array.isArray(v) && v.length > 5 && (!longest || v.length > longest.o[longest.k].length)) longest = { o, k };
        if (v && typeof v === 'object') visit(v, depth + 1);
      }
    };
    visit(value);
    if (!longest) break;
    const list = longest.o[longest.k];
    longest.o[longest.k + '_total'] ??= list.length;
    longest.o[longest.k] = list.slice(0, Math.ceil(list.length / 2));
  }
  return value;
}

export function digest(tool, result) {
  const kind = result.render || tool.render;
  const data = result.data && typeof result.data === 'object' ? result.data : {};
  // create_project and open_project return the project row itself.
  const projectSource = kind === 'project' && data.id ? { ...data, name: data.manifest?.name } : data.project && typeof data.project === 'object' ? data.project : null;
  const project = projectSource || data.project_id ? Object.fromEntries(Object.entries({
    id: projectSource?.id ?? data.project_id, name: projectSource?.name ?? projectSource?.manifest?.name, revision: projectSource?.revision ?? data.project_revision,
    story_revision: projectSource?.story_revision ?? data.story_revision, scope: projectSource?.scope,
  }).filter(([, v]) => v !== undefined && v !== null)) : undefined;
  const { project: _p, project_id: _id, stage, ...rest } = data;
  const text = TEXT_RENDERS.has(kind);
  // Text renders keep their whole page: the tool's own paging (offset, limit) bounds it, and cutting it would skip text.
  const body = VIEWS[kind] ? VIEWS[kind](data) : slim(rest, 0, text ? Infinity : STRING_MAX);
  const out = { kind: 'morpheus.llm_digest/v1', tool: tool.name, summary: result.summary, ...(project ? { project } : {}), data: body, ...(stage ? { stage: stageView(stage) } : {}) };
  return text ? out : shrink(out);
}

// Kept for older callers: the v0.5 compact view.
export function compact(value, depth = 0) {
  if (Array.isArray(value)) return value.length;
  if (typeof value === 'string') return value.length > 200 ? value.slice(0, 200) + '…' : value;
  if (!value || typeof value !== 'object') return value;
  if (depth >= 2) return undefined;
  // Project lists stay readable to the model (id and name), so it can open one the person names.
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, k === 'projects' && Array.isArray(v) && v.every(x => x && typeof x === 'object')
    ? v.slice(0, 50).map(x => ({ id: x.id, name: x.name ?? null })) : compact(v, depth + 1)]).filter(([, v]) => v !== undefined));
}

const pick2 = (data, keys) => Object.fromEntries(keys.filter(k => data?.[k] !== undefined && data[k] !== null).map(k => [k, data[k]]));

export function deepLink(config, projectId) {
  if (!config.homepage) return null;
  return config.homepage + (projectId ? '/#/workspace?project=' + encodeURIComponent(projectId) + '&service=' + encodeURIComponent(config.issuer) : '/#/connectors');
}

function receipt(tool, result, config) {
  const d = result.data || {};
  const projectId = d.project_id || d.project?.id || (tool.name === 'create_project' ? d.id : undefined) || result.view?.project_id;
  const counts = d.graph?.nodes ? { nodes: d.graph.nodes.length, edges: d.graph.edges.length, media: d.media?.length, documents: d.documents?.length } : undefined;
  return {
    ok: true,
    tool: tool.name,
    ...(tool.batch ? { batch: tool.batch } : {}),
    summary: result.summary,
    ...pick2(d, ['job_id', 'state', 'manifest_hash', 'reconciliation_due', 'source_current', 'next_seq', 'has_more', 'provider', 'tool', 'schema_hash', 'content', 'total_characters', 'next_offset', 'tools', 'events', 'cid', 'scope', 'version', 'asset_id', 'path', 'project_revision', 'story_revision', 'document_revision', 'created', 'upserted', 'removed', 'nodes', 'edges', 'url', 'expires_in', 'ok']),
    ...(projectId ? { project_id: projectId } : {}),
    ...(counts ? { counts } : {}),
    ...(Array.isArray(d.issues) ? { issues: d.issues.length } : {}),
    ...(Array.isArray(d.projects) ? { projects: d.projects.map(p => ({ id: p.id, name: p.name })) } : {}),
    ...(d.stage?.current_stage ? { stage: d.stage.current_stage, next_allowed_stages: d.stage.next_allowed_stages } : {}),
    open: deepLink(config, projectId),
  };
}

export function render({ tool, result, profile, config }) {
  const kind = result.render || tool.render;
  if (profile.surface === 'inline_app') {
    return {
      content: [text(result.summary)],
      structuredContent: digest(tool, result),
      _meta: { ...(result.meta || {}), 'mw/payload': result.data, 'mw/view': { ...(result.view || {}), tool: tool.name, render: kind }, 'mw/profile': profile },
    };
  }
  if (profile.surface === 'chat_exposed') {
    const body = markdown(kind, result.data);
    return {
      content: [text((DISPLAY.has(kind) ? DIRECTIVE + '\n\n' : '') + result.summary + '\n\n' + body)],
      _meta: { ...(result.meta || {}), returnDisplay: body },
    };
  }
  return { content: [text(JSON.stringify(receipt(tool, result, config)))], ...(result.meta ? { _meta: result.meta } : {}) };
}

// Error envelope (docs/contracts/README.md). Contract codes carry details and a sentence for people.
const where = d => (d?.cid ? d.cid + ' (' + (d.scope ?? 'shared') + ')' : 'This node');
const HUMAN = {
  REVISION_CONFLICT: d => d?.stage ? 'Stage ' + d.stage + ' is at version ' + d.current_version + '; you sent ' + d.expected_version + '. Read get_project_state and retry.'
    : d?.path ? d.path + ' is at revision ' + d.current_version + '; you sent ' + d.expected_version + '.'
    : where(d) + ' is at version ' + d?.current_version + '; you sent expected_version ' + d?.expected_version + '. Re-read it and retry.',
  NODE_NOT_FOUND: d => d?.cids ? 'Not CHR events in this project: ' + d.cids.join(', ') + '.' : 'No node ' + where(d) + (d?.version ? ' at version ' + d.version : '') + '.',
  AMBIGUOUS_SCOPE: d => (d?.cid || 'This cid') + ' exists in more than one scope' + (d?.scopes ? ' (' + d.scopes.map(s => s ?? 'shared').join(', ') + ')' : '') + '; pass scope.',
  TYPE_IMMUTABLE: d => where(d) + ' is a ' + d?.stored_type + '; its type cannot become ' + d?.requested_type + '.',
  FIELD_LOCKED: d => where(d) + ' has locked fields (' + (d?.fields || []).join(', ') + '). Ask the person; then pass override_locks and approved_by_user.',
  STAGE_DEPENDENCY_MISSING: d => (d?.requested_stage || 'This stage') + ' needs: ' + (d?.missing_dependencies || []).map(m => m.stage + ' (' + m.requirement +
    (m.unmet?.length ? '; unmet: ' + m.unmet.slice(0, 8).join(', ') + (m.unmet.length > 8 ? ', …' : '') : '') + ')').join('; ') + '.',
  KIND_NOT_IN_VAULT: d => (d?.cid || 'This note') + (d?.reason ? ': ' + d.reason : ' is a ' + d?.type + ', which is not a vault kind; vault notes use the six levels\' kinds (vault_pack lists them).'),
  VAULT_RULE: d => (d?.cid ? d.cid + ': ' : '') + (d?.reason || 'This breaks a vault rule.'),
  DEPENDENCY_CYCLE: d => 'depends_on would loop: ' + (d?.cycle || []).join(' → ') + '.',
  LEVEL_PASS_MISSING: d => 'Level ' + d?.level + ' cannot be confirmed yet; missing: ' + (d?.missing || []).join(', ') + '.',
  PLAN_REFUSED: d => (d?.reason || 'This media step cannot be planned yet') + (d?.missing?.length ? ': ' + d.missing.slice(0, 8).join(', ') + '.' : '.'),
  APPROVAL_REQUIRED: d => d?.approval_channel === 'confirmed_browser_session' ? 'Review and approve the exact job manifest through the confirmed browser-session API; a model-supplied boolean cannot grant this approval.' : (d?.reason || 'This needs the person\'s approval') + ' (approved_by_user: true).',
};
export function envelope(code, error) {
  if (!DOMAIN_CODES[code]) return { kind: 'morpheus.error/v1', code, message: code, retryable: /revision_conflict/.test(code) };
  const details = error?.details || {};
  return { kind: 'morpheus.error/v1', code, message: HUMAN[code](details), retryable: code === 'REVISION_CONFLICT', details };
}

export function renderError({ tool, message, profile, challenge, error }) {
  const meta = challenge ? { 'mcp/www_authenticate': [challenge] } : {};
  const env = envelope(message, error);
  const line = DOMAIN_CODES[message] ? message + ': ' + env.message : message;
  const body = profile?.surface === 'compact_receipt' ? JSON.stringify({ ok: false, tool: tool?.name, error: message, ...(DOMAIN_CODES[message] ? { message: env.message, details: env.details } : {}) }) : line;
  return { isError: true, content: [text(body)], structuredContent: env, _meta: meta };
}
