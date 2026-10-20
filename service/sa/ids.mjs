// IDS - code builds every id; the agent fills text only. Full-word lowercase snake_case (shared contract section 1).
import { kindOf } from './level_dag.mjs';

export const ID_RE = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
export const isId = id => typeof id === 'string' && ID_RE.test(id);
export const slug = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const pad = (n, w) => String(n).padStart(w, '0');

export const timePointId = order => `time_point_${pad(order, 4)}`;
export const sourceId = n => `source_${pad(n, 4)}`;
export const flagId = n => `flag_${pad(n, 6)}`;
export const projectId = name => `project_${slug(name) || 'untitled'}`;
export const userId = name => `user_${slug(name) || 'unnamed'}`;
export const workspaceId = name => `workspace_${slug(name) || 'untitled'}`;

// node id = kind prefix + name slug; `taken(id)` lets the caller add _2, _3 ... on a clash with another node
export function nodeId(kind, name, taken = () => false) {
  const k = kindOf(kind); if (!k) throw new Error('UNKNOWN_KIND');
  const base = `${k.id_prefix}_${slug(name) || 'unnamed'}`;
  let id = base;
  for (let n = 2; taken(id); n++) id = `${base}_${n}`;
  return id;
}

let runSeq = 0;
export function runId(now = new Date()) {
  const t = now.toISOString().replace(/[-:]/g, '').replace('T', '_').slice(0, 15);
  runSeq = (runSeq + 1) % 1e6;
  return `run_${t}_${pad(runSeq, 6)}`;
}
