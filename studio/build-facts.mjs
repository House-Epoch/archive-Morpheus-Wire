// Build facts for the chat (ctx.activeBuild, ctx.builds) and the source fingerprint of a pregraph run.
// Pure functions over the pregraphs Map of server.mjs: no I/O, no imports of server.mjs (which starts the server when loaded).
// Only the fields listed here leave this module: never the source text, the stop handle or the launch function.
import { createHash } from 'node:crypto';

const LIVE = new Set(['awaiting_approval', 'running']);

/** sha256 hex of the source text, or null when a run has no text (a project_id-only run). */
export function sourceHashOf(text) {
  return typeof text === 'string' && text ? createHash('sha256').update(text).digest('hex') : null;
}

/** The person's run that is waiting for approval or running (at most one per person), or null. */
export function activeBuildOf(pregraphs, user) {
  for (const s of pregraphs.values()) {
    if (s.user !== user || !LIVE.has(s.status)) continue;
    return { run_id: s.id, project: s.project, status: s.status, source_hash: s.source_hash ?? null, started: s.started ?? null, requested: s.requested ?? null };
  }
  return null;
}

/** The person's runs for one project still held in memory, newest first. */
export function buildsOf(pregraphs, user, project) {
  return [...pregraphs.values()]
    .filter(s => s.user === user && s.project === project)
    .sort((a, b) => String(b.requested ?? '').localeCompare(String(a.requested ?? '')))
    .map(s => ({ run_id: s.id, status: s.status, source_hash: s.source_hash ?? null, requested: s.requested ?? null, started: s.started ?? null, finished: s.finished ?? null }));
}
