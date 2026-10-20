import { z } from 'zod';
import { estimate, waveItems } from '../execution/waves.js';
import { ROUTES, routeOf } from '../execution/routes.js';
import { jobId, nodeId, projectId, timePoint, workspaceId } from '../ids.js';

// Flags and decisions handed between Morpheus Wire and Story Atom (docs/samo 01 §3). Story Atom owns the flag bucket, the
// flag form and the rebase form; Morpheus raises system flags, records rebase choices and frame decisions, and acts on them.
const kind = z.string().max(60).regex(/^[a-z][a-z0-9]*(_[a-z0-9]+)*$/);
const WAVE_ORDER = { references: 1, cover: 2, storyboards: 3, output: 4 };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

export const frameDecisions = z.object({ project_id: projectId, workspace_id: workspaceId,
  // job_id: the prepared frame_regenerate job of that frame, approved by the regenerate press itself.
  decisions: z.array(z.object({ time_point: timePoint, value: z.enum(['regenerate', 'edit', 'keep']), job_id: jobId.optional() }).strict()).min(1).max(6) }).strict();
export const rebaseInput = z.object({ project_id: projectId, workspace_id: workspaceId, idempotency_key: z.string().min(8).max(100),
  rebase: z.array(z.object({ node: nodeId, choice: z.enum(['rebase', 'edit_only', 'keep_old']) }).strict()).min(1).max(100) }).strict();

const covers = (job, time_point) => job.spec.association?.time_point === time_point || (job.spec.association?.targets || []).some(t => t.time_point === time_point);

// FRAME REVIEW decisions (CONFIRM DECISIONS writes frame_flag). Only the widget press, handed over by Story Atom, is an
// approval: a regenerate press approves that frame's prepared regenerate job at once ("regenerate fires immediately").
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
// nothing downstream), KEEP OLD (the previous version is current again). The rebuild list comes from Story Atom's stale_set,
// in build order (references → cover → storyboards → output); running it is a 'rebuild' wave, which needs APPROVE.
export async function rebaseChoices(ctx, p) {
  await ctx.repo.media(ctx.owner, 'rebase_choices', { project_id: p.project_id, workspace_id: p.workspace_id, rebase: p.rebase, idempotency_key: p.idempotency_key });
  const restored = [];
  for (const r of p.rebase.filter(r => r.choice === 'keep_old')) {
    const out = await ctx.repo.media(ctx.owner, 'restore_previous', { project_id: p.project_id, workspace_id: p.workspace_id, node: r.node, idempotency_key: p.idempotency_key + ':keep:' + r.node });
    restored.push({ node: r.node, restored: out.restored });
  }
  let rebuild = [], unrouted = [], pending = null;
  if (p.rebase.some(r => r.choice === 'rebase')) {
    try {
      ({ items: rebuild, unrouted } = await waveItems(ctx, p.project_id, p.workspace_id, 'rebuild'));
      rebuild.sort((a, b) => (WAVE_ORDER[routeOf(a.route)?.wave] ?? 9) - (WAVE_ORDER[routeOf(b.route)?.wave] ?? 9));
    } catch (error) {
      if (error.message !== 'story_atom_unavailable') throw error;
      pending = 'Story Atom is unreachable; the rebuild list is read when it is back.';
    }
  }
  return { project_id: p.project_id, workspace_id: p.workspace_id, choices: p.rebase, restored, rebuild, unrouted, ...estimate(rebuild), ...(pending ? { pending } : {}) };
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
    description: 'rebase_choices {"rebase":[{node, choice: rebase|edit_only|keep_old}]} from the REBASE FORM: records each choice, makes the previous version current again for keep_old, ' +
      'and returns what a rebuild would remake (from Story Atom\'s stale_set) with its route-table estimate. Rebuilding is a "rebuild" wave and needs APPROVE.',
    input: rebaseInput,
    run: async (ctx, p) => {
      const data = await rebaseChoices(ctx, p);
      return { data, summary: 'Recorded ' + plural(p.rebase.length, 'choice') + (data.rebuild.length ? '; a rebuild remakes ' + plural(data.rebuild.length, 'item') + ', about ' + data.estimate_credits + ' credits.' : '.') };
    },
  },
  {
    ...write, name: 'frame_flag', title: 'Frame decisions', scope: 'projects:write',
    description: 'frame_flag {time_point, value: regenerate|edit|keep} for the frames of one storyboard: recorded and handed to Story Atom. ' +
      'A regenerate is paid only from the FRAME REVIEW widget\'s own press; this tool never approves.',
    input: frameDecisions,
    run: async (ctx, p) => {
      const decisions = await frameFlag(ctx, p);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, decisions }, summary: 'Recorded ' + plural(decisions.length, 'frame decision') + '.' };
    },
  },
];
