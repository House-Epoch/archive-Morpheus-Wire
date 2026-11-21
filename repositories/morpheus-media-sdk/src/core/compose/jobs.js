import { createHash } from 'node:crypto';
import { z } from 'zod';
import { mediaId, projectId, workspaceId } from '../ids.js';
import { assembleWorkspace } from './service.js';
import { renderAssembly } from './assembly.js';

const fail = (code, status = 409) => Object.assign(Error(code), { status });
const scope = { project_id: projectId, workspace_id: workspaceId, idempotency_key: z.string().min(8).max(100) };
export const assemblyStatusInput = z.object(scope).strict();
export const assemblyInput = z.object({ ...scope, clips: z.array(mediaId).min(1).max(60),
  voiceovers: z.array(z.object({ media_id: mediaId, at_seconds: z.number().min(0).max(7200) }).strict()).max(40).default([]),
  frame: z.enum(['16:9', '9:16', '1:1']).default('16:9') }).strict();
const running = new WeakMap();
const scopeOf = p => ({ project_id: p.project_id, workspace_id: p.workspace_id, idempotency_key: p.idempotency_key });
const sizes = { '16:9': { width: 854, height: 480 }, '9:16': { width: 480, height: 854 }, '1:1': { width: 480, height: 480 } };
const codeOf = error => /^[a-z_]{1,80}$/.test(error?.message || '') ? error.message : 'assembly_failed';
const canonical = value => JSON.stringify(value, (_key, v) => v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);
function receipt(row, p) {
  const state = row.interrupted ? 'interrupted' : row.state;
  const data = { ...scopeOf(p), state, paid: false, ...(row.result || {}), ...(row.error_code ? { error_code: row.error_code } : {}) };
  if (state === 'running') data.next_action = { kind: 'poll', tool: 'read_assembly', arguments: scopeOf(p), after_ms: 1500 };
  if (['failed', 'interrupted'].includes(state)) data.next_action = { kind: 'retry', tool: 'start_assembly', arguments: row.request.arguments,
    reason: 'Retry the same saved cut and key after resolving the reported failure. No provider work is repeated.' };
  if (state === 'ready') data.next_action = { kind: 'deliver', tool: 'get_media_delivery', arguments: { project_id: p.project_id, media_id: row.result.media_id } };
  return { data, summary: state === 'ready' ? 'The assembled cut is stored and ready for download.' : 'Assembly ' + state.replaceAll('_', ' ') + '. No paid job ran.' };
}
export async function readAssembly(ctx, input) {
  const p = assemblyStatusInput.parse(input);
  await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  return receipt(await ctx.repo.assembly(ctx.owner, 'read', p), p);
}
export async function startAssembly(ctx, input) {
  const p = assemblyInput.parse(input), key = scopeOf(p);
  await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  const existing = await ctx.repo.assembly(ctx.owner, 'read', key);
  let request;
  if (existing.state !== 'not_found') {
    if (canonical(existing.request.arguments) !== canonical(p)) throw fail('idempotency_conflict');
    if (existing.state === 'ready' || (existing.state === 'running' && !existing.interrupted)) return receipt(existing, p);
    request = existing.request;
  } else request = { arguments: p, audio: await ctx.repo.media(ctx.owner, 'audio_get', { project_id: p.project_id, workspace_id: p.workspace_id }) };
  // Bound resident input bytes before claiming or downloading. Only ready clean media is eligible.
  const items = [...p.clips.map(id => [id, 'video/']), ...p.voiceovers.map(v => [v.media_id, 'audio/']),
    ...(request.audio.a1?.media_id ? [[request.audio.a1.media_id, 'audio/']] : [])];
  let total = 0;
  for (const [id, type] of items) {
    const m = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: id });
    if (m.status !== 'ready' || m.variant !== 'clean' || !m.mime_type.startsWith(type)) throw fail('assembly_input_not_ready', 422);
    total += Number(m.size);
    if (!Number.isFinite(total) || total > 128 * 1024 * 1024) throw fail('assembly_inputs_too_large', 413);
  }
  const activeKey = canonical([ctx.owner, key]), active = running.get(ctx.repo);
  if (active) {
    if (active.key !== activeKey) throw fail('assembly_busy', 429);
    if (canonical(active.request) !== canonical(request)) throw fail('idempotency_conflict');
    return receipt(await active.ready, p);
  }
  // Reserve local capacity before the asynchronous claim; the database lease coordinates replicas.
  let resolveClaim, rejectClaim;
  const ready = new Promise((resolve, reject) => { resolveClaim = resolve; rejectClaim = reject; });
  void ready.catch(() => {});
  running.set(ctx.repo, { key: activeKey, request, ready });
  let row;
  try { row = await ctx.repo.assembly(ctx.owner, 'claim', { ...key, request,
    request_hash: createHash('sha256').update(canonical(request)).digest('hex') }); }
  catch (error) { rejectClaim(error); running.delete(ctx.repo); throw error; }
  resolveClaim(row);
  if (!row.claimed) { running.delete(ctx.repo); return receipt(row, p); }
  const work = async () => {
    const signal = AbortSignal.timeout(240000);
    try {
      const renderKey = 'async-' + createHash('sha256').update(canonical([ctx.owner, key, request])).digest('hex');
      const result = await assembleWorkspace({ ...ctx, assemblySignal: signal }, { ...p, idempotency_key: renderKey, size: sizes[p.frame], audio_snapshot: request.audio },
        input => renderAssembly(ctx.runFfmpeg, { ...input, signal }));
      await ctx.repo.assembly(ctx.owner, 'complete', { ...key, lease_token: row.lease_token, result });
    } catch (error) {
      try { await ctx.repo.assembly(ctx.owner, 'fail', { ...key, lease_token: row.lease_token, error_code: signal.aborted ? 'assembly_timed_out' : codeOf(error) }); }
      catch { ctx.log?.({ event: 'assembly_receipt_write_failed' }); }
    } finally { running.delete(ctx.repo); }
  };
  // This is actual server execution; the durable receipt survives a lost MCP response.
  void work();
  return receipt(row, p);
}
export const assemblyJobTools = [
  { name: 'start_assembly', title: 'Start the final cut', bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, render: 'json',
    input: assemblyInput, run: startAssembly,
    description: 'Start a free deterministic MP4 render of ready clips in order, with a frozen A1 and mute snapshot. Returns a durable running receipt promptly. Repeated identical requests reuse it. Read read_assembly with the same workspace and idempotency key until ready; no provider is called.' },
  { name: 'read_assembly', title: 'Read final-cut progress', bucket: 'media_drive', scope: ['projects:read', 'media:read'], readOnly: true, render: 'json',
    input: assemblyStatusInput, run: readAssembly,
    description: 'Read the owner-scoped durable final-cut receipt. A ready receipt includes the stored media ID. Failed or interrupted renders return explicit same-key recovery; running does not mean delivered.' },
];
