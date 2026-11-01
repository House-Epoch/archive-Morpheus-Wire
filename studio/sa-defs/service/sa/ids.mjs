// IDS - code builds every id; the agent fills text only. Full-word lowercase snake_case (shared contract section 1).
import { randomBytes, randomUUID } from 'node:crypto';
import { kindOf, kindFromId } from './level_dag.mjs';

export const ID_RE = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
export const isId = id => typeof id === 'string' && ID_RE.test(id);
// time_point_0140 (appended or segmented) or time_point_0140_01 (inserted after time_point_0140, see sources.mjs)
export const TIME_POINT_RE = /^time_point_[0-9]{4,}(_[0-9]{2,})?$/;
export const isTimePoint = id => typeof id === 'string' && TIME_POINT_RE.test(id);
export const USER_RE = /^user_[a-z0-9]+(_[a-z0-9]+)*$/;
export const isUserId = id => typeof id === 'string' && USER_RE.test(id);
export const slug = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const pad = (n, w) => String(n).padStart(w, '0');

export const timePointId = order => `time_point_${pad(order, 4)}`;
export const sourceId = n => `source_${pad(n, 4)}`;
export const flagId = n => `flag_${pad(n, 6)}`;
// Retained for legacy aliases and links; new canonical project IDs use newProjectId().
export const projectId = name => `project_${slug(name) || 'untitled'}`;
// Project identity is opaque and immutable. The legacy name-derived id stays as an alias.
export const newProjectId = () => `project_${randomUUID().replaceAll('-', '')}`;
export const userId = name => `user_${slug(name) || 'unnamed'}`;
export const workspaceId = name => `workspace_${slug(name) || 'untitled'}`;
// token rows (never the secret itself): token_<32 hex>
export const tokenId = () => `token_${randomBytes(16).toString('hex')}`;

// node id = kind prefix + name slug; `taken(id)` lets the caller add _2, _3 ... on a clash with another node.
// Ids are unambiguous: when the name would make the id read as a longer kind prefix or as a time point
// (character "Interior Bob" -> character_interior_bob reads as character_interior; time "Point 3" -> time_point_3),
// code inserts `named_`: character_named_interior_bob, time_named_point_3.
export function nodeId(kind, name, taken = () => false) {
  const k = kindOf(kind); if (!k) throw new Error('UNKNOWN_KIND');
  const s = slug(name) || 'unnamed';
  let base = `${k.id_prefix}_${s}`;
  if (kindFromId(base) !== kind || kindFromId(`${base}_2`) !== kind) base = `${k.id_prefix}_named_${s}`;   // _2: numbered copies too
  let id = base;
  for (let n = 2; taken(id); n++) id = `${base}_${n}`;
  return id;
}

// STATE FORM id: state_<of_node>_<n>, numbered per base node (state_character_evan_mercer_1)
export function stateId(ofNode, taken = () => false) {
  let n = 1;
  while (taken(`state_${ofNode}_${n}`)) n++;
  return `state_${ofNode}_${n}`;
}

let runSeq = 0;
export function runId(now = new Date()) {
  const t = now.toISOString().replace(/[-:]/g, '').replace('T', '_').slice(0, 15);
  runSeq = (runSeq + 1) % 1e6;
  return `run_${t}_${pad(runSeq, 6)}`;
}
