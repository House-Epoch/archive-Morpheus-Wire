import { z } from 'zod';
import { estimate, waveItems } from '../execution/waves.js';
import { ROUTES } from '../execution/routes.js';
import { jobId, mediaId, nodeId, projectId, timePoint, workspaceId } from '../ids.js';
import { canonicalJson } from '../press.js';
import { createHash } from 'node:crypto';

// Flags and decisions handed between Morpheus Wire and Story Atom (docs/samo 01 §3). Story Atom owns the flag bucket, the
// flag form and the rebase form; Morpheus raises system flags, records rebase choices and frame decisions, and acts on them.
const kind = z.string().max(60).regex(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export const frameDecisions = z.object({ project_id: projectId, workspace_id: workspaceId,
  // job_id: the prepared frame_regenerate job of that frame, approved by the regenerate press itself.
  decisions: z.array(z.object({ time_point: timePoint, value: z.enum(['regenerate', 'edit', 'keep']), job_id: jobId.optional() }).strict()).min(1).max(6) }).strict();
const rebaseList = z.array(z.object({ node: nodeId, choice: z.enum(['rebase', 'edit_only', 'keep_old']) }).strict()).min(1).max(100)
  .refine(l => new Set(l.map(r => r.node)).size === l.length, 'one choice per node');
export const rebaseInput = z.object({ project_id: projectId, workspace_id: workspaceId, idempotency_key: z.string().min(8).max(100), rebase: rebaseList }).strict();
// The REBASE FORM press handed over by Story Atom: base_version is the form's base revision (what the choices were made
// on); press_id is the press (press.js). Any idempotency_key Story Atom still sends is ignored: the rebuild wave's key is
// derived from project, workspace, choices, base_version and the stale_set (v0.17).
const pressScope = { project_id: projectId, workspace_id: workspaceId, rebase: rebaseList,
  idempotency_key: z.string().min(8).max(100).optional(), press_id: z.string().max(100).optional() };
// Story Atom forwards per-node revisions and the stale snapshot. Preserve that exact
// body for press verification; derive the rebuild revision only after verification.
// Keep the previous scalar contract during a rolling service deployment.
export const rebasePress = z.union([
  z.object({ ...pressScope, base_version: z.union([z.number().int().nonnegative(), z.string().min(1).max(200)]) }).strict(),
  z.object({ ...pressScope, base_version_snapshot: z.record(nodeId, z.number().int().nonnegative()),
    stale_set_snapshot: z.array(z.object({ node: nodeId, media_id: mediaId.nullable() }).strict()).max(10000) }).strict()
    .refine(p => Object.keys(p.base_version_snapshot).length === p.rebase.length &&
      p.rebase.every(r => Object.hasOwn(p.base_version_snapshot, r.node)), 'one revision per chosen node'),
]);

const covers = (job, time_point) => job.spec.association?.time_point === time_point || (job.spec.association?.targets || []).some(t => t.time_point === time_point);

// FRAME REVIEW decisions (CONFIRM DECISIONS writes frame_flag). Only the widget press, handed over by Story Atom and
// verified with it (press.js), is an approval: a regenerate press approves that frame's prepared regenerate job at once ("regenerate fires immediately").
// The model-facing tool records and hands over decisions; it never approves or spends.
export async function frameFlag(ctx, p, { pressed = false } = {}) {
  const decisions = [];
  for (const d of p.decisions) {
    let approved_job_id = null;
    if (pressed && d.value === 'regenerate' && d.job_id) {
      const job = await ctx.repo.execution(ctx.owner, 'read', { project_id: p.project_id, job_id: d.job_id });
      // Only the frame's own prepared regenerate, on its route's tool and models, in this workspace.
      const route = ROUTES.frame_regenerate, model = job.spec.arguments?.params?.model;
      if (job.state !== 'prepared' || job.spec.route !== 'frame_regenerate' || job.spec.tool !== route.tool || ![route.model, route.fallback].includes(model)
        || job.workspace_id !== p.workspace_id || !covers(job, d.time_point)) throw Object.assign(Error('invalid_request'), { status: 400 });
      const approved = await ctx.repo.approveExecution(ctx.owner, d.job_id, job.manifest_hash, job.version);
      approved_job_id = approved.job_id;
    }
    const sent = await ctx.storyAtom.frameFlag(ctx.owner, { project_id: p.project_id, workspace_id: p.workspace_id, time_point: d.time_point, value: d.value });
    decisions.push({ time_point: d.time_point, value: d.value, delivered: sent.delivered, held: sent.held, ...(approved_job_id ? { approved_job_id } : {}) });
  }
  return decisions;
}

// REBASE FORM answers per changed node: REBASE (rebuild everything stale from it), EDIT ONLY (keep the edit, rebuild
// nothing downstream), KEEP OLD (the previous version is current again). The rebuild list is Story Atom's stale_set, ALL of
// it, never a partial pick, in build order (references → cover → storyboards → video / comic → audio).
// Editor PATH B has no approval form: the REBASE FORM press itself (handed over by Story Atom and verified: pressed)
// authorizes the rebuild, made as an approved 'rebuild' wave and paid as it runs; the estimate is the "about X" on the form.
// The wave's idempotency key is hash(project_id, workspace_id, choices, base_version, stale_set) (made in SQL): a retry of
// the same press is the same wave; a new edit (new base, changed stale set) is a new one.
// The model-facing tool only records the choices and previews: what a rebuild would remake and what KEEP OLD would restore.
export async function rebaseChoices(ctx, p, { pressed = false } = {}) {
  const key = pressed ? p.press_id : p.idempotency_key;
  await ctx.repo.media(ctx.owner, 'rebase_choices', { project_id: p.project_id, workspace_id: p.workspace_id, rebase: p.rebase, idempotency_key: key });
  const keep = p.rebase.filter(r => r.choice === 'keep_old').map(r => r.node);
  const restored = [];
  if (pressed) for (const node of keep) {
    const out = await ctx.repo.media(ctx.owner, 'restore_previous', { project_id: p.project_id, workspace_id: p.workspace_id, node, idempotency_key: key + ':keep:' + node });
    restored.push({ node, restored: out.restored });
  }
  let rebuild = [], unrouted = [], stale = [], pending = null;
  if (p.rebase.some(r => r.choice === 'rebase')) {
    try {
      ({ items: rebuild, unrouted, stale } = await waveItems(ctx, p.project_id, p.workspace_id, 'rebuild'));
      rebuild.sort((a, b) => (a.stage ?? 9) - (b.stage ?? 9));
    } catch (error) {
      if (error.message !== 'story_atom_unavailable') throw error;
      // A press is not lost: nothing is recorded as its answer, so Story Atom's retry of the same press runs it again.
      if (pressed) throw error;
      pending = 'Story Atom is unreachable; the rebuild list is read when it is back.';
    }
  }
  let rebuild_wave = null;
  if (pressed && rebuild.length) {
    const by = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
    const w = await ctx.repo.wave(ctx.owner, 'editor_rebuild', { project_id: p.project_id, workspace_id: p.workspace_id, wave: 'rebuild', items: rebuild,
      choices: p.rebase.map(r => ({ node: r.node, choice: r.choice })).sort((a, b) => by(a.node, b.node)),
      base_version: p.base_version_snapshot ? 'snapshot_' + createHash('sha256').update(canonicalJson([p.base_version_snapshot, p.stale_set_snapshot])).digest('hex') : String(p.base_version),
      stale_set: stale.map(s => ({ node: s.node, media_id: s.media_id ?? null, reason: s.reason ?? null })).sort((a, b) => by(a.node + ':' + a.media_id, b.node + ':' + b.media_id)) });
    rebuild_wave = { wave_id: w.wave_id, state: w.state, idempotency_key: w.idempotency_key, estimate_credits: Number(w.estimate_credits), expires_at: w.expires_at };
  }
  return { project_id: p.project_id, workspace_id: p.workspace_id, choices: p.rebase, restored, ...(pressed ? {} : { would_restore: keep }), rebuild, unrouted, ...estimate(rebuild), rebuild_wave,
    ...(pending ? { pending } : {}) };
}

const write = { bucket: 'media_drive', mutation: true, render: 'receipt' };
export const flagTools = [
  {
    ...write, name: 'raise_flag', title: 'Raise a flag', scope: 'projects:write',
    description: 'raise_flag: put a system flag in the project\'s Story Atom flag bucket (a failure, a missing input, a review finding before the person sees a result). ' +
      'Held and delivered later while Story Atom is unreachable.',
    input: z.object({ project_id: projectId, kind, node: nodeId.optional(), message: z.string().trim().min(1).max(1000) }).strict(),
    run: async (ctx, p) => {
      const sent = await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: p.kind, node: p.node ?? null, message: p.message });
      return { data: { project_id: p.project_id, kind: p.kind, node: p.node ?? null, ...sent }, summary: sent.delivered ? 'Flag raised.' : 'Flag held; Story Atom gets it when it is back.' };
    },
  },
  {
    ...write, name: 'rebase_choices', title: 'Rebase choices', scope: ['projects:write', 'media:read'],
    description: 'rebase_choices {"rebase":[{node, choice: rebase|edit_only|keep_old}]}: records each choice and previews it: what a rebuild would remake (all of Story Atom\'s ' +
      'stale_set, in build order) with its route-table estimate, and which nodes keep_old would make current again. Only the person\'s confirmation (through ' +
      'Story Atom) restores and starts that rebuild (editor: no approval form, paid as it runs); this tool never restores or spends.',
    input: rebaseInput,
    run: async (ctx, p) => {
      const data = await rebaseChoices(ctx, p);
      return { data, summary: 'Recorded ' + plural(p.rebase.length, 'choice') + (data.rebuild.length ? '; a rebuild remakes ' + plural(data.rebuild.length, 'item') + ', about ' + data.estimate_credits + ' credits.' : '.') };
    },
  },
  {
    ...write, name: 'frame_flag', title: 'Frame decisions', scope: 'projects:write',
    description: 'frame_flag {time_point, value: regenerate|edit|keep} for the frames of one storyboard: recorded and handed to Story Atom. ' +
      'Spending is approved like any wave; this tool never approves. frame_regenerate is not available until its route is ready.',
    input: frameDecisions,
    run: async (ctx, p) => {
      const decisions = await frameFlag(ctx, p);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, decisions }, summary: 'Recorded ' + plural(decisions.length, 'frame decision') + '.' };
    },
  },
];
