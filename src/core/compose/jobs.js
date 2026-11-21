import { createHash } from 'node:crypto';
import { z } from 'zod';
import { mediaId, projectId, workspaceId } from '../ids.js';
import { assembleWorkspace, resolveWorkspaceAssemblyPlan } from './service.js';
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
const OUTPUT_DIAGNOSTIC_TYPES = {
  target_frames: 'number', target_frame_rate: 'number', target_seconds: 'number',
  video_present: 'boolean', video_frame_count: 'number|null', video_frame_count_matches: 'boolean',
  video_rate_numerator: 'number|null', video_rate_denominator: 'number|null', video_rate_matches: 'boolean',
  video_seconds: 'number|null', video_duration_frames: 'number|null', video_duration_matches: 'boolean',
  audio_present: 'boolean', audio_seconds: 'number|null', audio_duration_in_bounds: 'boolean',
  container_seconds: 'number|null', container_duration_in_bounds: 'boolean',
};
function logOutputDurationFailure(ctx, error) {
  if (error?.message !== 'assembly_output_duration_out_of_bounds') return;
  const values = error.diagnostics;
  if (!values || typeof values !== 'object' || Array.isArray(values) ||
      Object.keys(values).length !== Object.keys(OUTPUT_DIAGNOSTIC_TYPES).length ||
      Object.keys(values).some(key => !Object.hasOwn(OUTPUT_DIAGNOSTIC_TYPES, key))) return;
  for (const [key, type] of Object.entries(OUTPUT_DIAGNOSTIC_TYPES)) {
    const value = values[key];
    if (type === 'boolean' ? typeof value !== 'boolean' :
        type === 'number' ? typeof value !== 'number' || !Number.isFinite(value) :
        value !== null && (typeof value !== 'number' || !Number.isFinite(value))) return;
  }
  try { ctx.log?.({ event: 'assembly_output_validation_failed', ...values }); } catch { /* preserve the original assembly error */ }
}
const canonical = value => JSON.stringify(value, (_key, v) => v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);
function receipt(row, p) {
  const state = row.interrupted ? 'interrupted' : row.state;
  const data = { ...scopeOf(p), state, paid: false, ...(row.result || {}), ...(row.error_code ? { error_code: row.error_code } : {}) };
  if (state === 'running') data.next_action = { kind: 'poll', tool: 'read_assembly', arguments: scopeOf(p), after_ms: 1500 };
  if (['failed', 'interrupted'].includes(state)) {
    if (Object.hasOwn(row.request ?? {}, 'arrangement_plan')) data.next_action = { kind: 'retry', tool: 'start_assembly',
      arguments: row.request.arguments, reason: 'Retry the saved audio and arrangement snapshot under the same key.' };
    else data.recovery = { kind: 'new_idempotency_key_required',
      reason: 'This legacy receipt has no frozen arrangement version. A new attempt needs a new idempotency key.' };
  }
  if (state === 'ready') data.next_action = { kind: 'deliver', tool: 'get_media_delivery', arguments: { project_id: p.project_id, media_id: row.result.media_id } };
  return { data, summary: state === 'ready' ? 'The assembled cut is stored and ready for download.' : 'Assembly ' + state.replaceAll('_', ' ') + '. No paid job ran.' };
}
export async function readAssembly(ctx, input) {
  const p = assemblyStatusInput.parse(input);
  const row = await ctx.repo.assembly(ctx.owner, 'read', p);
  if (row.state === 'not_found') await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  return receipt(row, p);
}
export async function startAssembly(ctx, input) {
  const p = assemblyInput.parse(input), key = scopeOf(p);
  const existing = await ctx.repo.assembly(ctx.owner, 'read', key);
  let request;
  if (existing.state !== 'not_found') {
    if (canonical(existing.request.arguments) !== canonical(p)) throw fail('idempotency_conflict');
    // An unversioned legacy receipt remains readable without rediscovery and is never resumed on the old key.
    if (!Object.hasOwn(existing.request, 'arrangement_plan')) return receipt(existing, p);
    try {
      await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
      const currentPlan = await resolveWorkspaceAssemblyPlan(ctx, p);
      if (canonical(existing.request.arrangement_plan ?? null) !== canonical(currentPlan)) throw fail('idempotency_conflict');
    } catch (error) {
      if (error.message === 'idempotency_conflict') throw error;
      if (error.status !== 503 && error.message !== 'story_atom_unavailable') throw fail('idempotency_conflict');
      return receipt(existing, p);
    }
    if (existing.state === 'ready' || (existing.state === 'running' && !existing.interrupted)) return receipt(existing, p);
    request = existing.request;
  }
  if (!request) {
    await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
    const arrangement_plan = await resolveWorkspaceAssemblyPlan(ctx, p);
    request = { arguments: p, audio: await ctx.repo.media(ctx.owner, 'audio_get', { project_id: p.project_id, workspace_id: p.workspace_id }),
      arrangement_plan };
  }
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
      const result = await assembleWorkspace({ ...ctx, assemblySignal: signal }, { ...p, idempotency_key: renderKey, size: sizes[p.frame], audio_snapshot: request.audio,
        arrangement_plan: request.arrangement_plan ?? null },
        input => renderAssembly(ctx.runFfmpeg, { ...input, signal }));
      await ctx.repo.assembly(ctx.owner, 'complete', { ...key, lease_token: row.lease_token, result });
    } catch (error) {
      try { logOutputDurationFailure(ctx, error); } catch { /* diagnostics must not mask the assembly failure */ }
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
    description: 'Start a free deterministic MP4 render of ready clips in order, with frozen A1, mute and arrangement snapshots. Returns a durable receipt promptly. A failed or interrupted versioned request can resume under the same key after its arrangement is verified; an unversioned legacy receipt needs a new key. No provider is called.' },
  { name: 'read_assembly', title: 'Read final-cut progress', bucket: 'media_drive', scope: ['projects:read', 'media:read'], readOnly: true, render: 'json',
    input: assemblyStatusInput, run: readAssembly,
    description: 'Read the owner-scoped durable final-cut receipt, even when Story Atom is unavailable. A ready receipt includes the stored media ID. A failed or interrupted versioned frozen request can resume under the same key after its arrangement is verified; an unversioned legacy receipt needs a new key.' },
];
