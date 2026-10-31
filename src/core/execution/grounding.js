import { createHash } from 'node:crypto';
import { z } from 'zod';
import { mediaId, timePoint } from '../ids.js';
import { BOARD_CELLS } from './routes.js';
import { linkMedia } from './links.js';
import { coded } from './waves.js';
import { boardInternal, isInternalMedia } from '../board-policy.js';

// Grounding media (optional): pictures or a video that pin a place, a frame or a clip to a real layout. Stored as node media links with the
// internal role board (hidden from the person, never name-tagged) in new slots, then read by the normal path of each route:
//   location_draft -> the location node's grounding_top_down / grounding_left / grounding_right (images after the exploration picture)
//   storyboard     -> each time point node's grounding_frame (drawn into that time point's cell of the layout sheet, image 1)
//   clip           -> the board node's grounding_media (slot 6 of the clip inputs, video_references)
export const GROUNDING_SENTENCE = 'Grounding media, e.g. from SpatialLang, if applicable.';
export const LOCATION_KEYS = Object.freeze({ top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' });
export const FRAME_SLOT = 'grounding_frame';
export const VIDEO_SLOT = 'grounding_media';
const KEY_ROUTE = Object.freeze({ top_down: 'location_draft', left: 'location_draft', right: 'location_draft', cells: 'storyboard', video: 'clip' });

export const groundingMedia = z.object({
  top_down: mediaId.optional().describe('location_draft only: a top-down grounding picture of the place. Lands in the location node slot grounding_top_down and goes to the provider as an untagged image reference after the exploration picture (if any). ' + GROUNDING_SENTENCE),
  left: mediaId.optional().describe('location_draft only: a left perspective grounding picture of the place (slot grounding_left, after the top-down one). ' + GROUNDING_SENTENCE),
  right: mediaId.optional().describe('location_draft only: a right perspective grounding picture of the place (slot grounding_right, after the left one). ' + GROUNDING_SENTENCE),
  cells: z.array(z.object({ time_point: timePoint, media_id: mediaId }).strict()).min(1).max(BOARD_CELLS).optional()
    .describe('storyboard only: one grounding picture per time point of the board. Lands in that time point node slot grounding_frame and is drawn into its cell of the 2x2 layout sheet (image 1). ' + GROUNDING_SENTENCE),
  video: mediaId.optional().describe('clip only: a grounding video. Lands in the board node slot grounding_media and goes to the provider as the sixth clip input (video_references, "Grounding Video"). ' + GROUNDING_SENTENCE),
}).strict().optional().describe('Optional grounding media for this route; every key must fit the route or the call is refused (grounding_media_route_mismatch). When absent nothing changes. ' + GROUNDING_SENTENCE);

const present = g => Object.entries(g ?? {}).filter(([, v]) => v !== undefined).map(([k]) => k);

// Refuses, before anything is stored, a key that does not fit the route.
export function assertGroundingFits(route, g) {
  const keys = present(g);
  const wrong = keys.filter(k => KEY_ROUTE[k] !== route);
  if (wrong.length) throw coded('grounding_media_route_mismatch', 400, { route, keys: wrong, allowed: Object.keys(KEY_ROUTE).filter(k => KEY_ROUTE[k] === route) });
  return keys.length > 0;
}

async function link(ctx, project_id, workspace_id, node, slot, media_id) {
  // The internal board and its working sheets are never a person's grounding (the same refusal as link_node_media).
  if (isInternalMedia(await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id }))) throw boardInternal();
  let key = `grounding-${slot}-${node}-${media_id}`;
  if (key.length > 100) key = 'grounding-' + createHash('sha256').update(key).digest('hex').slice(0, 40);
  await linkMedia(ctx, project_id, { node, media_id, role: 'board', slot, workspace_id: workspace_id ?? null }, { idempotency_key: key });
}

// Links the given grounding media to the right node and slot. node: the location node, or the board node (clip). boardTimePoints: the
// board's time point ids (storyboard cells must be among them).
export async function linkGrounding(ctx, { project_id, workspace_id, route, node, grounding, boardTimePoints = [] }) {
  if (!assertGroundingFits(route, grounding)) return [];
  if (!node && route !== 'storyboard') throw coded('node_required', 400, { reason: 'grounding_media_node_required' });
  const linked = [];
  for (const [key, slot] of Object.entries(LOCATION_KEYS)) {
    if (grounding[key]) { await link(ctx, project_id, workspace_id, node, slot, grounding[key]); linked.push({ node, slot, media_id: grounding[key] }); }
  }
  if (grounding.video) { await link(ctx, project_id, workspace_id, node, VIDEO_SLOT, grounding.video); linked.push({ node, slot: VIDEO_SLOT, media_id: grounding.video }); }
  if (grounding.cells) {
    const off = grounding.cells.filter(c => !boardTimePoints.includes(c.time_point)).map(c => c.time_point);
    if (off.length) throw coded('grounding_media_time_point_not_on_board', 400, { time_points: off, board: boardTimePoints });
    for (const c of grounding.cells) { await link(ctx, project_id, workspace_id, c.time_point, FRAME_SLOT, c.media_id); linked.push({ node: c.time_point, slot: FRAME_SLOT, media_id: c.media_id }); }
  }
  return linked;
}

// A storyboard cell's time points for validation: the frozen dissect when given, else Story Atom's board read for the node.
export async function boardTimePointsOf(ctx, { project_id, workspace_id, node, dissect }) {
  if (dissect?.board?.time_points?.length) return dissect.board.time_points.map(t => t.time_point);
  if (!node || typeof ctx.storyAtom?.boardInputs !== 'function') return [];
  const bi = await ctx.storyAtom.boardInputs(ctx.owner, { project_id, workspace_id, time_point: node });
  return (bi?.time_points ?? []).map(t => t.time_point);
}
