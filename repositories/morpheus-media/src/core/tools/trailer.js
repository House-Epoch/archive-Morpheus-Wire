import { z } from 'zod';
import { mediaId, nodeId, projectId, slotId, timePoint, workspaceId } from '../ids.js';
import { pickTrailerArrangement, importWorkspaceMedia } from '../execution/trailer.js';

const scope = { project_id: projectId, workspace_id: workspaceId };
const idem = { idempotency_key: z.string().min(8).max(100) };

const dialogueEntry = z.object({
  speaker: z.string().max(160).optional(),
  line: z.string().max(1000),
}).strict();

const tpInput = z.object({
  time_point: timePoint.optional(),
  id: timePoint.optional(),
  location: nodeId.nullable().optional(),
  parent_location: nodeId.nullable().optional(),
  verbatim: z.string().max(2000).optional(),
  source: z.string().max(2000).optional(),
  action: z.string().max(2000).optional(),
  dialogue: z.array(dialogueEntry).max(20).optional(),
  cast: z.array(nodeId).max(30).optional(),
}).strict();

const nodeInput = z.object({
  id: nodeId.optional(),
  node: nodeId.optional(),
  kind: z.string().max(60).optional(),
  name: z.string().max(200).optional(),
  fields: z.record(z.string(), z.unknown()).optional(),
}).strict();

export const trailerTools = [
  {
    name: 'plan_trailer',
    title: 'Plan trailer arrangement',
    bucket: 'media_drive',
    scope: ['projects:read', 'media:read'],
    render: 'json',
    readOnly: true,
    description: 'Select complete trailer beats (hook, setup, turn, escalation, button) sized to target_seconds and board_budget without cutting mid-sentence or splitting dialogue lines, assign per-board duration_seconds in the arrangement, generate an optional edit-time narration_script that never repeats on-screen dialogue, and list ready frames or clips from other workspaces as reuse_candidates. Runs as a background job when the planner model is still reasoning: if status is "running" (done: false), poll plan_trailer with the returned run id until done is true.',
    input: z.object({
      ...scope,
      target_seconds: z.number().int().min(8).max(240).default(60),
      board_budget: z.number().int().min(1).max(16).optional(),
      include_narration: z.boolean().default(true),
      time_points: z.array(tpInput).max(500).default([]),
      spoiler_line: timePoint.nullable().optional(),
      allow_late_story: z.boolean().optional(),
      nodes: z.array(nodeInput).max(500).default([]),
      run: z.string().max(120).optional(),
      wait_ms: z.number().int().min(0).max(20000).optional(),
    }).strict(),
    run: async (ctx, p) => {
      const data = await pickTrailerArrangement(ctx, p);
      if (data.status === 'running') {
        return {
          data,
          summary: `Trailer planner run ${data.run} is running in the background; poll plan_trailer with { project_id: "${p.project_id}", workspace_id: "${p.workspace_id}", run: "${data.run}" } until done is true.`,
        };
      }
      return {
        data,
        summary: `Planned ${data.picks.length} trailer pick(s) (${data.time_points.length} time points, ${data.estimated_seconds}s) with ${data.reuse_candidates.length} reusable media item(s).`,
      };
    },
  },
  {
    name: 'import_workspace_media',
    title: 'Import media from another workspace',
    bucket: 'media_drive',
    scope: ['projects:write', 'media:read'],
    render: 'receipt',
    mutation: true,
    description: 'Link an independent copy of a ready frame or clip from source_workspace_id into workspace_id so the trailer workspace owns its own link state and recutting the source workspace never mutates the trailer.',
    input: z.object({
      ...scope,
      ...idem,
      source_workspace_id: workspaceId,
      media_id: mediaId,
      node: nodeId,
      role: z.enum(['frame', 'clip', 'reference', 'icon', 'state', 'sheet', 'voiceover', 'audio_track']),
      slot: slotId.optional(),
      time_point: timePoint.optional(),
    }).strict(),
    run: async (ctx, p) => {
      const data = await importWorkspaceMedia(ctx, p);
      return {
        data,
        summary: `Imported ${p.role} ${p.media_id} from ${p.source_workspace_id} into ${p.workspace_id} on ${p.node}.`,
      };
    },
  },
];
