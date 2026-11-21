import { z } from 'zod';
import { linkMedia } from '../execution/links.js';
import { mediaId, projectId, workspaceId } from '../ids.js';
import { audioImportTool } from '../execution/host-audio-import.js';

// AUDIO [20] per workspace: the A1 master song (the pacing spine) and which clips play silent in the edit.
const scope = { project_id: projectId, workspace_id: workspaceId, idempotency_key: z.string().min(8).max(100) };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

// Bar-aligned blocks of about 30 s across the song.
export function masterBlocks(totalSec, bpm = 120, beatsPerBar = 4, target = 30) {
  const secPerBeat = 60 / Math.max(20, Math.min(300, bpm)), secPerBar = secPerBeat * Math.max(1, beatsPerBar);
  const barsPerBlock = Math.max(1, Math.round(target / secPerBar)), totalBars = Math.ceil(totalSec / secPerBar);
  const blocks = [];
  for (let bar = 0, k = 1; bar < totalBars; k++) {
    const n = Math.min(barsPerBlock, totalBars - bar);
    blocks.push({ block: k, bar_start: bar + 1, bar_end: bar + n, start_sec: +(bar * secPerBar).toFixed(3), end_sec: +Math.min(totalSec, (bar + n) * secPerBar).toFixed(3) });
    bar += n;
  }
  return { bpm, beats_per_bar: beatsPerBar, seconds_per_bar: +secPerBar.toFixed(4), bars_per_block: barsPerBlock, blocks };
}

export const audioTools = [
  audioImportTool,
  {
    name: 'get_workspace_audio', title: 'Read workspace audio', bucket: 'media_drive', scope: ['projects:read', 'media:read'], render: 'json', readOnly: true,
    description: 'Read the saved A1 recording, measured or pending timing, and muted clip IDs for this workspace.',
    input: z.object({ project_id: projectId, workspace_id: workspaceId }).strict(),
    run: async (ctx, p) => ({ data: await ctx.repo.media(ctx.owner, 'audio_get', p), summary: 'Saved workspace audio settings.' }),
  },
  {
    name: 'set_master_audio', title: 'Set the master song', bucket: 'media_drive', scope: ['projects:write', 'media:read'], render: 'receipt', mutation: true,
    description: 'Make an uploaded song track A1 of a workspace, the pacing spine: link it to the workspace as its audio_track and save its bar-aligned blocks (about 30 s each).',
    input: z.object({ ...scope, media_id: mediaId, duration_sec: z.number().positive().max(7200), bpm: z.number().min(20).max(300).optional(),
      beats_per_bar: z.number().int().min(1).max(12).optional() }).strict()
      .refine(p => (p.bpm === undefined) === (p.beats_per_bar === undefined), 'Supply both measured tempo and meter, or omit both'),
    run: async (ctx, p) => {
      const timing = p.bpm === undefined ? { bpm: null, beats_per_bar: null, blocks: [], timing_status: 'tempo_required' }
        : { ...masterBlocks(p.duration_sec, p.bpm, p.beats_per_bar), timing_status: 'bar_aligned' };
      const a1 = { media_id: p.media_id, duration_sec: p.duration_sec, ...timing };
      await ctx.repo.media(ctx.owner, 'audio_set', { project_id: p.project_id, workspace_id: p.workspace_id, a1, idempotency_key: p.idempotency_key + ':a1' });
      const linked = await linkMedia(ctx, p.project_id, { node: p.workspace_id, media_id: p.media_id, role: 'audio_track', slot: 'master_song', workspace_id: p.workspace_id,
        association_meta: { track: 'A1' } }, { idempotency_key: p.idempotency_key + ':link' });
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, track: 'A1', blocks: timing.blocks.length, timing_status: timing.timing_status, held: linked.held },
        summary: timing.timing_status === 'tempo_required' ? 'Set the master song; bar-aligned pacing awaits known tempo and meter.'
          : 'Set the master song: ' + plural(timing.blocks.length, 'block') + ' of ' + timing.bars_per_block + ' bars.' };
    },
  },
  {
    name: 'set_clip_audio', title: 'Mute clips in the edit', bucket: 'media_drive', scope: 'projects:write', render: 'receipt', mutation: true,
    description: 'Which clips of a workspace play silent in the stitched film, by media_id. An empty list unmutes all; every other clip keeps its own sound under the music and voiceover.',
    input: z.object({ ...scope, muted: z.array(mediaId).max(200) }).strict(),
    run: async (ctx, p) => {
      const muted = [...new Set(p.muted)].sort();
      await ctx.repo.media(ctx.owner, 'clip_mute_set', { project_id: p.project_id, workspace_id: p.workspace_id, muted, idempotency_key: p.idempotency_key });
      return { data: { project_id: p.project_id, workspace_id: p.workspace_id, muted }, summary: muted.length ? 'Muted ' + plural(muted.length, 'clip') + '.' : 'Every clip plays its own sound.' };
    },
  },
];
