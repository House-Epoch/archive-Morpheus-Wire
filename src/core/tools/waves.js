import { z } from 'zod';
import { KINDS, WAVES, assertStyleConfirmed, estimate, selected, waveItems } from '../execution/waves.js';
import { approveStoryboard, reviewResults, submitReview } from '../execution/review.js';
import { nodeId, projectId, waveId, workspaceId } from '../ids.js';
import { PAYERS } from '../execution/payer.js';

// required_media, scoped to one workspace (docs/samo 01 §3): estimate the media the workspace still needs (or the stale
// media to rebuild), freeze it for the APPROVE widget, and read it. Conversation confirmation is a separate Story Atom operation; previews never approve.
const scope = { project_id: projectId, workspace_id: workspaceId };
const wave = z.enum(Object.keys(WAVES));
const keys = z.array(z.string().regex(/^[a-z0-9_]+(:[a-z0-9_*]*){0,4}$/).max(200)).max(200).default([]);
const kinds = z.array(z.enum(KINDS)).max(KINDS.length).default([]);
// payer: the account the wave bills to (the Studio's Pay With). Optional; missing is today's behaviour, the owner's connection.
const payer = z.enum(PAYERS).optional();
const shape = { ...scope, wave, kinds, include: keys, exclude: keys, payer };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const fmt = n => (Math.round(n * 100) / 100).toString();

async function count(ctx, p) {
  const { items, unrouted } = await waveItems(ctx, p.project_id, p.workspace_id, p.wave, { kinds: p.kinds });
  const chosen = selected(items, p);
  return { all: items.length, items: chosen, unrouted, ...estimate(chosen) };
}
// What the APPROVE widget needs to approve exactly this manifest (through Story Atom, which hands it to Morpheus Wire).
// The press's binding includes the project and workspace (press contract).
const approve = w => ({ project_id: w.project_id, workspace_id: w.workspace_id, wave_id: w.wave_id, manifest_hash: w.manifest_hash, expected_version: w.version, estimate_credits: Number(w.estimate_credits) });

export const waveTools = [
  {
    name: 'estimate_wave', title: 'Estimate required media', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'wave', readOnly: true,
    description: 'The required media of one workspace for one wave, from Story Atom\'s required_media (or its stale_set for rebuild), each slot with its route, model and ' +
      'route-table price, and the estimate in Higgsfield credits. Waves: references, cover, storyboards, output (clips with their one dialogue extension, comic pages, voiceover), rebuild. ' +
      'Scope: all (leave kinds, include and exclude empty), by kind (kinds: any of cast, location, prop, identity, state), or chosen (include and exclude take item keys or prefixes ending in ":"). ' +
      'payer (optional: higgsfield, wallet or runway) is echoed back, not billed. Writes nothing.',
    input: z.object(shape).strict(),
    run: async (ctx, p) => {
      if (p.wave === 'references') await assertStyleConfirmed(ctx, p.project_id, p.workspace_id);
      const e = await count(ctx, p);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, title: WAVES[p.wave].title, payer: p.payer ?? null, ...e },
        summary: WAVES[p.wave].title + ' for ' + p.workspace_id + ': ' + plural(e.items.length, 'item') + (e.all > e.items.length ? ' of ' + e.all : '') + ', about ' + fmt(e.estimate_credits) + ' credits.' };
    },
  },
  {
    name: 'request_wave_approval', title: 'Request approval for required media', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Freeze one wave of a workspace (recounted and repriced by the service, never taken from the caller) for the APPROVE widget. The person may approve by APPROVE button or contextual Story Atom chat/voice confirmation of the presented canonical wave estimate; ' +
      'then each item\'s jobs are admitted without another approval for 24 hours. A newer request for the same wave of the workspace replaces one still waiting. ' +
      'payer (optional: higgsfield, wallet or runway) is the account the wave bills to; it is stored on the wave and bound into the approval. Missing = the owner\'s provider connection. ' +
      'Dispatch refuses wallet and runway, and a payer that does not match the item\'s provider.',
    input: z.object({ ...shape, idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      if (p.wave === 'references') await assertStyleConfirmed(ctx, p.project_id, p.workspace_id);
      const e = await count(ctx, p);
      if (!e.items.length) return { data: { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: [], unrouted: e.unrouted, state: 'nothing_to_make' },
        summary: 'Nothing in this wave is missing; no approval is needed.' };
      const w = await ctx.repo.wave(ctx.owner, 'request', { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: e.items, idempotency_key: p.idempotency_key, payer: p.payer ?? null });
      return { data: { ...w, title: WAVES[p.wave].title, unit: e.unit, unrouted: e.unrouted, approve: approve(w) },
        summary: WAVES[p.wave].title + ': ' + plural(w.items.length, 'item') + ', about ' + fmt(w.estimate_credits) + ' credits. Waiting for person approval: button or contextual chat/voice via story_atom_approval.' };
    },
  },
  {
    name: 'read_wave', title: 'Read required media waves', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'wave', readOnly: true, widget: true,
    description: 'One wave\'s state (pending_approval, approved, expired, cancelled), its items and the jobs admitted into it; without wave_id, the workspace\'s waves.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId.optional(), wave_id: waveId.optional() }).strict(),
    run: async (ctx, p) => {
      if (!p.wave_id) {
        const { waves } = await ctx.repo.wave(ctx.owner, 'list', p);
        return { data: { project_id: p.project_id, workspace_id: p.workspace_id ?? null, waves }, summary: plural(waves.length, 'wave') + ': ' + (waves.map(w => w.workspace_id + ' ' + w.wave + ' ' + w.state).join(', ') || 'none yet') + '.' };
      }
      const w = await ctx.repo.wave(ctx.owner, 'read', p);
      return { data: { ...w, ...(w.state === 'pending_approval' ? { approve: approve(w) } : {}) },
        summary: WAVES[w.wave].title + ' wave is ' + w.state.replace('_', ' ') + ': ' + plural(w.jobs.length, 'job') + ' admitted.' };
    },
  },
];

// Review of a finished wave (MEDIA_LOCKED §2 WALK ALL RESULTS, ONE APPROVAL; §7 storyboard approval). The logic is in
// execution/review.js; these tools only carry it. Nothing in them runs a job: a redo wave waits for its APPROVE press.
const reviewScope = { project_id: projectId, wave_id: waveId };
const decision = z.object({ item: z.string().min(1).max(200), decision: z.enum(['keep', 'redo']), note: z.string().trim().max(500).optional() }).strict();
export const reviewTools = [
  {
    name: 'review_results', title: 'Review results of a wave', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'wave', readOnly: true,
    description: 'One finished wave\'s results as one list: every output to review, with its checks, flags and decision so far. References show a preview; a storyboard shows its frames, never its board. ' +
      'One total: rows, passed, flagged, credits spent, and the credits of the redo already proposed for this wave. Writes nothing.',
    input: z.object(reviewScope).strict(),
    run: async (ctx, p) => {
      const data = await reviewResults(ctx, p);
      return { data: { ...data, ...(data.redo ? { approve: approve(data.redo) } : {}) },
        summary: data.title + ': ' + plural(data.total.rows, 'row') + ', ' + data.total.flagged + ' flagged, about ' + fmt(data.total.credits_spent) + ' credits spent' +
          (data.total.redo_rows ? '; redo of ' + plural(data.total.redo_rows, 'row') + ', about ' + fmt(data.total.redo_credits) + ' credits, waiting for approval.' : '.') };
    },
  },
  {
    name: 'submit_review', title: 'Submit review of a wave', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Record keep or redo for every row of one finished wave, in one batch. The redo rows become ONE redo wave, each item priced from the route table and waiting for the APPROVE press. ' +
      'Nothing runs before that press. A keep is only for a row whose checks passed.',
    input: z.object({ ...reviewScope, decisions: z.array(decision).min(1).max(500) }).strict(),
    run: async (ctx, p) => {
      const data = await submitReview(ctx, p);
      return { data: { ...data, ...(data.redo ? { approve: approve(data.redo) } : {}) },
        summary: 'Recorded ' + plural(data.decided, 'decision') + (data.redo ? '; redo of ' + plural(data.rejected, 'item') + ' waiting for approval.' : '; nothing to redo.') };
    },
  },
  {
    name: 'approve_storyboard', title: 'Approve a storyboard', bucket: 'media_drive', scope: ['projects:write'], render: 'wave', mutation: true,
    description: 'Approve one storyboard board once every frame of it is kept in review. Records the approval only: it spends nothing, and a clip of the board can then start.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId, board: nodeId }).strict(),
    run: async (ctx, p) => {
      const data = await approveStoryboard(ctx, p);
      return { data, summary: 'Storyboard ' + p.board + ' approved: ' + plural(data.frames, 'frame') + ' kept.' };
    },
  },
];
