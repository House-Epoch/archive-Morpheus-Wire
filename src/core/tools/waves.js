import { z } from 'zod';
import { WAVES, priceItems, selected, waveItems } from '../execution/waves.js';

// Generation waves (src/core/execution/waves.js): estimate a chunk of paid media from the graph, freeze it for the person's
// approval in their Morpheus Wire session, and read its budget. Approval itself is never a tool.
const project = { project_id: z.uuid() };
const wave = z.enum(Object.keys(WAVES));
const keys = z.array(z.string().regex(/^[a-z_]+(:[A-Za-z0-9_.*-]+){0,4}:?$/).max(200)).max(200).default([]);
const shape = { ...project, wave, include: keys, exclude: keys, tours: z.boolean().default(true), voiceover_lines: z.number().int().min(0).max(40).default(0) };
const execution = (ctx, action, p) => ctx.repo.wave(ctx.token, ctx.resource, action, p);
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const fmt = n => (Math.round(n * 100) / 100).toString();

async function estimate(ctx, p) {
  const { items } = await waveItems(ctx, p.project_id, p.wave, { tours: p.tours, voiceover_lines: p.voiceover_lines });
  const chosen = selected(items, p);
  return { all: items.length, ...(await priceItems(ctx, chosen)) };
}
// The homepage approval page, told which service holds the wave (both share one database; the page calls this one).
const approvalUrl = (ctx, id) => (ctx.config.homepage || ctx.config.issuer) + '/#/approve?wave=' + id + '&service=' + encodeURIComponent(ctx.config.issuer);
const strip = ({ owner_user_id, ...w }) => w;

export const waveTools = [
  {
    name: 'estimate_wave', title: 'Estimate a generation wave', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'json', readOnly: true, openWorld: true,
    description: 'The items one generation wave would make, counted from the graph (only what is missing), each with its route, model and price, and the total and ceiling in ' +
      'Higgsfield credits. Waves: references (moodboard samples and plates), cover, frames (one Director Board per block), output (one 480p clip or comic page per block, ' +
      'plus voiceover lines). Prices come from the provider\'s own cost check when connected (no job), else the dated price table. include and exclude take item keys or prefixes ending in ":". Writes nothing.',
    input: z.object(shape).strict(),
    run: async (ctx, p) => {
      const e = await estimate(ctx, p);
      return { data: { project_id: p.project_id, wave: p.wave, title: WAVES[p.wave].title, ...e },
        summary: WAVES[p.wave].title + ': ' + plural(e.items.length, 'item') + (e.all > e.items.length ? ' of ' + e.all : '') + ', about ' + fmt(e.estimate_credits) + ' credits (ceiling ' + fmt(e.ceiling_credits) + ').' };
    },
  },
  {
    name: 'request_wave_approval', title: 'Request approval for a wave', bucket: 'media_drive', scope: ['projects:write', 'media:write'], render: 'json', mutation: true, openWorld: true,
    description: 'Freeze one wave\'s itemized estimate (recounted and repriced by the service, never taken from the caller) and return the Morpheus Wire page where the person ' +
      'approves it. Once approved, jobs for its items are admitted without a per-job approval until its ceiling or its 24-hour expiry. A newer request for the same wave replaces one still waiting.',
    input: z.object({ ...shape, idempotency_key: z.string().min(8).max(100) }).strict(),
    run: async (ctx, p) => {
      const e = await estimate(ctx, p);
      if (!e.items.length) return { data: { project_id: p.project_id, wave: p.wave, items: [], state: 'nothing_to_make' }, summary: 'Nothing in this wave is missing; no approval is needed.' };
      const w = strip(await execution(ctx, 'request', { project_id: p.project_id, wave: p.wave, items: e.items, price_source: e.price_source, idempotency_key: p.idempotency_key }));
      return { data: { ...w, title: WAVES[p.wave].title, unit: e.unit, approval_url: approvalUrl(ctx, w.id) },
        summary: WAVES[p.wave].title + ': ' + plural(w.items.length, 'item') + ', estimate ' + fmt(w.estimate_credits) + ' credits, ceiling ' + fmt(w.ceiling_credits) + '. Waiting for approval in Morpheus Wire.' };
    },
  },
  {
    name: 'read_wave', title: 'Read a generation wave', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'json', readOnly: true, widget: true,
    description: 'One wave\'s state (pending_approval, approved, expired, cancelled), its items, its reserved and remaining credits and the jobs admitted into it; without wave_id, the project\'s waves.',
    input: z.object({ ...project, wave_id: z.uuid().optional() }).strict(),
    run: async (ctx, p) => {
      if (!p.wave_id) {
        const { waves } = await execution(ctx, 'list', p);
        return { data: { project_id: p.project_id, waves: waves.map(strip) }, summary: plural(waves.length, 'wave') + ': ' + (waves.map(w => w.wave + ' ' + w.state).join(', ') || 'none yet') + '.' };
      }
      const w = strip(await execution(ctx, 'read', p));
      return { data: { ...w, approval_url: w.state === 'pending_approval' ? approvalUrl(ctx, w.id) : undefined },
        summary: WAVES[w.wave].title + ' wave is ' + w.state.replace('_', ' ') + ': ' + fmt(w.reserved_credits) + ' of ' + fmt(w.ceiling_credits) + ' credits reserved.' };
    },
  },
];
