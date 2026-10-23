// Approval host (engine side). Paid media waves are approved ONLY by the person pressing Approve in Story Atom's own SDK approval
// widget (dist/graph-widget.html), embedded by the UI as-is. This file lets that widget work inside the local app:
//   - it calls Story Atom's SDK bridge (POST <saUrl>/internal/sdk/mcp) as the one local person: Authorization = this runtime's
//     service token, x-storyatom-authorization = a person token minted with Story Atom's own issueToken (memory only, never logged);
//   - it lists the project's waves that wait for approval (read from Morpheus Wire), builds the widget's preview, and forwards
//     ONLY the three widget tools (get_approval_state, story_atom_press, story_atom_approve) from the iframe's callTool.
// A chat "yes" never approves: Story Atom (story_atom_approval confirm/retry_delivery) and Morpheus Wire (/internal/confirm_wave)
// refuse it in local mode with WIDGET_APPROVAL_ONLY_LOCAL. Approving is not dispatching; this file spends nothing.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { sa, ROOTS } from './deps.mjs';
import { LOCAL_USER } from './runtime.mjs';

const SCOPES = ['projects:read', 'projects:write', 'media:read', 'media:write'];
export const WIDGET_TOOLS = new Set(['get_approval_state', 'story_atom_press', 'story_atom_approve']);
const fail = (status, message) => Object.assign(new Error(message), { status });

// person token per runtime, in memory only
const tokens = new WeakMap();   // rt -> { token, exp }
async function personToken(rt) {
  const t = tokens.get(rt);
  if (t && t.exp - Date.now() > 10 * 60_000) return t.token;
  const { issueToken } = await sa('service/sa/auth.mjs');
  const r = await issueToken(rt.store, { user_id: LOCAL_USER, client_id: 'local_widget', scopes: SCOPES, ttl_seconds: 24 * 3600, refresh: false });
  tokens.set(rt, { token: r.access_token, exp: Date.now() + r.expires_in * 1000 });
  return r.access_token;
}

let rpcId = 0;
/** One Story Atom SDK bridge tools/call as the local person. Returns the full MCP result {content, structuredContent, _meta, isError?}. */
export async function sdkCall(rt, name, args = {}) {
  if (!rt.serviceToken) throw fail(500, 'SERVICE_TOKEN_UNAVAILABLE');
  const res = await fetch(rt.saUrl + '/internal/sdk/mcp', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + rt.serviceToken, 'x-storyatom-authorization': 'Bearer ' + await personToken(rt) },
    body: JSON.stringify({ jsonrpc: '2.0', id: ++rpcId, method: 'tools/call', params: { name, arguments: args } }) });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) throw fail(res.status === 403 || res.status === 401 ? 502 : res.status || 502, 'SDK_BRIDGE_' + res.status);
  if (body.error) throw fail(502, 'SDK_BRIDGE_ERROR: ' + (body.error.message || body.error.code));
  return body.result;
}

const saProject = rt => rt.saProjectId?.() || null;

// Read-only wave reads through Morpheus Wire's own repository (the /mcp tools return display text to a CLI profile, not data).
// repo.wave(owner, 'list' | 'read', ...) is the same call read_wave makes; it changes nothing.
async function mwWave(rt, args) {
  try {
    if (!args.wave_id) return await rt.local.repo.wave(LOCAL_USER, 'list', args);
    const { owner_user_id, ...w } = await rt.local.repo.wave(LOCAL_USER, 'read', args);
    return w;
  } catch (e) { throw fail(502, 'MW_READ_WAVE: ' + String(e.message).slice(0, 200)); }
}

/** Waves of this project that wait for the person: [{wave_id, workspace_id, wave, manifest_hash, version, estimate_credits, items_count, expires_at}]. */
export async function listApprovals(rt) {
  const project_id = saProject(rt);
  if (!project_id) return { approvals: [] };
  let waves = (await mwWave(rt, { project_id }))?.waves || [];
  if (!waves.length) {   // the project-wide list can be empty; ask each workspace
    for (const ws of await rt.store.list('sa_workspaces', { project_id })) waves.push(...((await mwWave(rt, { project_id, workspace_id: ws.id }))?.waves || []));
  }
  const out = [];
  for (const w of waves) {
    if (w.state !== 'pending_approval') continue;
    const full = w.manifest_hash && w.version ? w : await mwWave(rt, { project_id, workspace_id: w.workspace_id, wave_id: w.wave_id });
    if (full.state !== 'pending_approval') continue;
    if (full.expires_at && Date.parse(full.expires_at) <= Date.now()) continue;
    out.push({ wave_id: full.wave_id, workspace_id: full.workspace_id, wave: full.wave, manifest_hash: full.manifest_hash, version: full.version,
      estimate_credits: Number(full.estimate_credits), items_count: Array.isArray(full.items) ? full.items.length : (full.items_count ?? null), expires_at: full.expires_at ?? null });
  }
  return { approvals: out };
}

// ---------- per-modal widget session ----------
// Opening the approval modal mints a secret bound to {project, wave, workspace, ticket}. Only the host passes it, inside its
// window.openai bridge closure, in the X-Widget-Session header of /sdk-tool. 15 minutes, revoked on close. A press spends it: afterwards only the
// read-only get_approval_state of the bound wave still answers (2 minutes, the widget re-reads the state to confirm delivery); a second press or an approve refresh never.
// The secret itself is never stored (only its sha256), logged, or placed in a URL or in the widget's globals.
const SESSION_TTL_MS = 15 * 60_000, SPENT_GRACE_MS = 2 * 60_000;
const sessions = new Map();   // sha256(secret) -> { rt, project_id, wave_id, workspace_id, ticket, exp }
const hashOf = secret => crypto.createHash('sha256').update(String(secret)).digest('hex');
const TICKET_KEY = 'story_atom/press_ticket';
function sweep() { const now = Date.now(); for (const [k, v] of sessions) if (v.exp <= now) sessions.delete(k); }
function sessionFor(rt, secret) {
  sweep();
  const rec = typeof secret === 'string' && secret.length === 64 ? sessions.get(hashOf(secret)) : undefined;
  if (!rec || rec.rt !== rt || rec.project_id !== saProject(rt)) throw fail(403, 'WIDGET_SESSION_INVALID');
  return rec;
}
/** Revoke a session (modal closed / unmounted / pressed). Idempotent; an unknown secret changes nothing. */
export function closeSession(rt, secret) {
  if (typeof secret === 'string' && secret.length === 64) { const k = hashOf(secret); if (sessions.get(k)?.rt === rt) sessions.delete(k); }
  return { closed: true };
}

/** The widget's own preview of one frozen wave (story_atom_approve: shows the card, approves nothing). Full MCP result
 *  plus `widget_session`, the secret for the host only (the host removes it before handing anything to the widget). */
export async function previewApproval(rt, { wave_id, workspace_id }, log = () => {}) {
  const project_id = saProject(rt);
  if (!project_id) throw fail(400, 'NO_PROJECT_YET');
  if (!/^wave_[a-f0-9]{32}$/.test(String(wave_id || '')) || !workspace_id) throw fail(400, 'wave_id and workspace_id required');
  const w = await mwWave(rt, { project_id, workspace_id, wave_id });
  if (w.state !== 'pending_approval') throw fail(409, 'APPROVAL_NOT_PENDING:' + w.state);
  const result = await sdkCall(rt, 'story_atom_approve', { project_id, workspace_id, wave_id, manifest_hash: w.manifest_hash, expected_version: w.version, estimate_credits: Number(w.estimate_credits) });
  sweep();
  for (const [k, v] of sessions) if (v.rt === rt) sessions.delete(k);   // one live modal per project
  const secret = crypto.randomBytes(32).toString('hex');
  sessions.set(hashOf(secret), { rt, project_id, wave_id, workspace_id, ticket: result?._meta?.[TICKET_KEY] ?? null, exp: Date.now() + SESSION_TTL_MS });
  log('approval', { event: 'session_opened', wave_id });
  return { ...result, widget_session: secret };
}

/** The iframe widget's callTool: only its three tools reach the bridge, only inside a live session, only for the bound wave.
 *  The ticket, the session secret and the token are never logged. */
export async function forwardSdkTool(rt, { name, arguments: args = {} }, secret, log = () => {}) {
  if (!WIDGET_TOOLS.has(name)) throw fail(403, 'TOOL_NOT_ALLOWED');
  const rec = sessionFor(rt, secret);
  if (typeof args !== 'object' || args === null || Array.isArray(args)) throw fail(400, 'arguments must be an object');
  const press = name === 'story_atom_press';
  if (rec.spent && name !== 'get_approval_state') throw fail(403, 'WIDGET_SESSION_SPENT');
  const target = press ? (args.payload && typeof args.payload === 'object' && !Array.isArray(args.payload) ? args.payload : {}) : args;
  if (press) {
    if (typeof args.ticket !== 'string' || !rec.ticket || args.ticket !== rec.ticket) throw fail(403, 'WRONG_TICKET');
    if (target.wave_id !== rec.wave_id || target.job_id !== undefined) throw fail(403, 'WRONG_WAVE');
  } else {
    if (args.project_id !== rec.project_id) throw fail(403, 'WRONG_PROJECT');
    if (args.workspace_id !== rec.workspace_id) throw fail(403, 'WRONG_WORKSPACE');
    if (args.wave_id !== rec.wave_id || args.job_id !== undefined) throw fail(403, 'WRONG_WAVE');
  }
  if (press) { rec.spent = true; rec.exp = Math.min(rec.exp, Date.now() + SPENT_GRACE_MS); }   // single use: spent before the call, whatever its outcome
  let result, err = null;
  try { result = await sdkCall(rt, name, args); } catch (e) { err = e; }
  if (name === 'story_atom_approve' && !err && !rec.spent) {   // a preview refresh issues a new ticket
    const t = result?._meta?.[TICKET_KEY];
    if (t) rec.ticket = t;
  }
  if (press) {
    log('approval', { event: 'press', wave_id: target.wave_id ?? null, outcome: err ? 'error:' + err.message : result?.isError ? 'refused:' + (result.structuredContent?.code ?? 'error') : 'sent',
      state: result?.structuredContent?.state ?? result?.structuredContent?.wave_state ?? null });
  }
  if (err) throw err;
  return result;
}

/** GET /api/sdk/graph-widget.html: Story Atom's built widget, byte for byte. */
export function serveWidget(res) {
  const f = path.join(ROOTS.storyAtom, 'dist', 'graph-widget.html');
  if (!fs.existsSync(f)) throw fail(404, 'graph-widget.html not built');
  const buf = fs.readFileSync(f);
  res.writeHead(200, { 'content-type': 'text/html', 'content-length': buf.length, 'cache-control': 'no-store' });
  res.end(buf);
  return undefined;
}
