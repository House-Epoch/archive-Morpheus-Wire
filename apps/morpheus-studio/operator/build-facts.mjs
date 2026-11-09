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
    // A held run restored after a Studio restart has no launch (never stored), so no press can start it: it holds no build,
    // as holdsBuild (pregraph-resume.mjs) reads it. Counting it left the chat saying "already being built" with no card to press.
    if (s.status === 'awaiting_approval' && typeof s.launch !== 'function') continue;
    return { run_id: s.id, project: s.project, status: s.status, source_hash: s.source_hash ?? null, started: s.started ?? null, requested: s.requested ?? null };
  }
  return null;
}

/**
 * An unfinished graph: a project with time points whose living stage is not complete. Story Atom's overview
 * (story_atom_projects open) reports living_stage_complete: false for it, with its cursor job still open (live, dev 3236).
 * A missing key is unknown, not unfinished: only an explicit false counts.
 */
export function graphUnfinished(overview) {
  return Number(overview?.time_points) > 0 && overview?.living_stage_complete === false;
}

/** A finished graph: time points and an explicit living_stage_complete true (a missing key is unknown, not finished). */
export function graphFinished(overview) {
  return Number(overview?.time_points) > 0 && overview?.living_stage_complete === true;
}

// A run that ended without a graph and with nothing left running: the chat says it stopped and offers Try again (never "being made").
const STOPPED = new Set(['failed', 'stopped', 'blocked', 'needs_repair', 'interrupted', 'graph_missing']);
/**
 * A stopped build for a project: its newest run ended in a stopped status, or a build was tried (tried: the run may already be
 * swept from memory) and the project holds a source but no time points. A source with no try is a story just attached: attaching
 * saves it before the turn runs, so it alone says nothing stopped. False for an unknown time point count.
 */
export function buildStopped(builds, { timePoints, hasSource = false, tried = false } = {}) {
  if (STOPPED.has(builds?.[0]?.status)) return true;
  return timePoints === 0 && hasSource === true && tried === true;
}

/** What the person makes from the finished story: the choice kept per project (projects, action making). */
export const MAKING = ['comic', 'storyboard', 'video', 'film', 'trailer', 'social', 'music_video', 'product_showcase', 'custom'];

/** The person's runs for one project still held in memory, newest first. */
export function buildsOf(pregraphs, user, project) {
  return [...pregraphs.values()]
    .filter(s => s.user === user && s.project === project)
    .sort((a, b) => String(b.requested ?? '').localeCompare(String(a.requested ?? '')))
    .map(s => ({ run_id: s.id, status: s.status, source_hash: s.source_hash ?? null, requested: s.requested ?? null, started: s.started ?? null, finished: s.finished ?? null }));
}
