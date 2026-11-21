import { z } from 'zod';

// Every id, title, node and storage key is full-word lowercase snake_case (docs/samo 01 §1). Story Atom issues the ids of
// projects, workspaces, nodes and time points; Morpheus Wire takes them as they are and never invents or renames one.
export const STORY_ID = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
// A user id is Story Atom's (it owns users): user_<name>, full-word lowercase snake_case, never a uuid.
export const USER_ID = /^user_[a-z0-9]+(_[a-z0-9]+)*$/;
export const isUserId = v => typeof v === 'string' && v.length <= 160 && USER_ID.test(v);
// A time point is time_point_NNNN; Story Atom's Add Source inserts sub-points as time_point_NNNN_KK (two or more digits).
export const TIME_POINT = /^time_point_[0-9]{4,}(_[0-9]{2,})?$/;
// Ids Morpheus mints for its own records: <word>_<32 hex>, e.g. media_3f2a…, job_9c1d…
export const minted = word => new RegExp('^' + word + '_[0-9a-f]{32}$');

const story = what => z.string().max(160).regex(STORY_ID, what + ' is a Story Atom id: full-word lowercase snake_case');
export const projectId = story('project_id');
export const workspaceId = story('workspace_id');
export const nodeId = story('node');
export const slotId = story('slot');
export const timePoint = z.string().max(40).regex(TIME_POINT, 'time_point looks like time_point_0001');
export const mediaId = z.string().regex(minted('media'), 'media_id looks like media_<32 hex>');
export const linkId = z.string().regex(minted('link'), 'link_id looks like link_<32 hex>');
export const jobId = z.string().regex(minted('job'), 'job_id looks like job_<32 hex>');
export const waveId = z.string().regex(minted('wave'), 'wave_id looks like wave_<32 hex>');

// The person-facing name of a node when Story Atom sent none: character_evan_mercer → Evan Mercer.
const KIND_WORDS = new Set(['character', 'location', 'sublocation', 'prop', 'wardrobe', 'faction', 'state']);
export function nameOf(node) {
  const words = String(node).split('_');
  const rest = KIND_WORDS.has(words[0]) && words.length > 1 ? words.slice(1) : words;
  return rest.map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
}
