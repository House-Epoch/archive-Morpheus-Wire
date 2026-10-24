import { z } from 'zod';
import { KINDS, WAVES, estimate, selected, waveItems } from '../execution/waves.js';
import { projectId, waveId, workspaceId } from '../ids.js';

// required_media, scoped to one workspace (docs/samo 01 §3): estimate the media the workspace still needs (or the stale
// media to rebuild), freeze it for the APPROVE widget, and read it. Conversation confirmation is a separate Story Atom operation; previews never approve.
const scope = { project_id: projectId, workspace_id: workspaceId };
const wave = z.enum(Object.keys(WAVES));
const keys = z.array(z.string().regex(/^[a-z0-9_]+(:[a-z0-9_*]*){0,4}$/).max(200)).max(200).default([]);
const kinds = z.array(z.enum(KINDS)).max(KINDS.length).default([]);
const shape = { ...scope, wave, kinds, include: keys, exclude: keys };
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
      'Scope: all (leave kinds, include and exclude empty), by kind (kinds: any of cast, location, prop, identity, state), or chosen (include and exclude take item keys or prefixes ending in ":"). Writes nothing.',
    input: z.object(shape).strict(),
    run: async (ctx, p) => {
      const e = await count(ctx, p);
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, title: WAVES[p.wave].title, ...e },
        summary: WAVES[p.wave].title + ' for ' + p.workspace_id + ': ' + plural(e.items.length, 'item') + (e.all > e.items.length ? ' of ' + e.all : '') + ', about ' + fmt(e.estimate_credits) + ' credits.' };
    },
  },
  {
    name: 'request_wave_approval', title: 'Request approval for required media', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'wave', mutation: true,
    description: 'Freeze one wave of a workspace (recounted and repriced by the service, never taken from the caller) for the APPROVE widget. The person may approve by APPROVE button or contextual Story Atom chat/voice confirmation of the presented canonical wave estimate; ' +
      'then each item\'s jobs are admitted without another approval for 24 hours. A newer request for the same wave of the workspace replaces one still waiting.',
    input: z.object({ ...shape, idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const e = await count(ctx, p);
      if (!e.items.length) return { data: { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: [], unrouted: e.unrouted, state: 'nothing_to_make' },
        summary: 'Nothing in this wave is missing; no approval is needed.' };
      const w = await ctx.repo.wave(ctx.owner, 'request', { project_id: p.project_id, workspace_id: p.workspace_id, wave: p.wave, items: e.items, idempotency_key: p.idempotency_key });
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
