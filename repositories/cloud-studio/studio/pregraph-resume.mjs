// Try again on a failed or interrupted build: the decision and the new run's state for POST /studio-api/pregraph/resume.
// Pure functions (no I/O, no import of server.mjs, which starts the server when loaded). The run itself is launched by server.mjs
// through its own launchPregraph, so the pipeline's cursor (Story Atom's current job) decides where it continues.
import { seenKey, seenList } from './pregraph-record.mjs';
import { RESUMABLE } from './run-journal.mjs';

/**
 * Whether a startPregraph input ingests source material and therefore stages (audit #5): text or a sample, or a
 * brand-new project (which cannot start without one). A project-only continuation and a task retry build where
 * that graph already lives - canonical for an old build, the staging project itself when it is named.
 */
export function stagedSourceBuild({ text, sample, retry_task_key } = {}) {
  if (retry_task_key !== undefined) return false;
  return (typeof text === 'string' && Boolean(text)) || (typeof sample === 'string' && Boolean(sample));
}

/**
 * The refusal for a resume while the person has a build in hand, or null when none applies. `busy` is the person's slot
 * (a run starting or running, or a source being added); `active` is their live run (awaiting approval or running), or null.
 * With the same project's live run, the answer carries its id, so the card polls that run instead of starting another.
 */
export function resumeBlock({ busy, active, project }) {
  if (!busy && !active) return null;
  if (active && active.project === project) return { error: 'pregraph_already_running', id: active.run_id };
  return { error: 'pregraph_already_running' };
}

/**
 * The refusal for a project with nothing to resume (no time points yet: a first build goes through build_graph), or
 * { ok: true }. Held to the same cost cap as an existing project in startPregraph: about 25 words per time point, at most maxWords.
 */
export function resumeDecision({ timePoints, words, maxWords }) {
  if (!(Number(timePoints) > 0)) return { error: 'no_graph' };
  const actualWords = Number(words) > 0 ? Number(words) : Number(timePoints) * 25;
  if (actualWords > maxWords) return { error: 'source_too_long' };
  return { ok: true };
}

/**
 * The ticker keys a resumed run starts with, from what the project already holds. Time points saved means Learning is done;
 * the resumed run goes on into binding, so Relating is the step it reaches (stage2_mode is the event binding starts with).
 * The keys use the server's own rule (seenKey), positioned like recorded events so tickerOf reads them as reached steps.
 * A project with no time points primes nothing (Learning starts from the run's first event).
 * Not primed: Verifying (binding pass 2). Story Atom's overview does not carry the pass, so the run's own events move the ticker there.
 */
export function primedSeen(timePoints) {
  if (!(Number(timePoints) > 0)) return {};
  const types = ['stage1_done', 'stage2_mode'];
  return Object.fromEntries(types.map((type, i) => [seenKey({ type }), { first: i + 1, last: i + 1 }]));
}

/**
 * The new run's state, as launchPregraph expects it: the same shape startPregraph builds for an existing project.
 * approved: false (the chat's offer) leaves it awaiting the person's press; the approve route then launches it.
 */
export function resumeState({ id, user, project, name, timePoints, words, approved = true, now = new Date().toISOString() }) {
  const seen = primedSeen(timePoints);
  return {
    id, user, project, source: null, source_hash: null, stage1_only: false, name: name ?? null, sample: null,
    words: Number(words) > 0 ? Number(words) : (Number(timePoints) || 0) * 25, status: approved ? 'running' : 'awaiting_approval', requested: now, started: null, events: [], seen, eventCount: Object.keys(seen).length,
    result: null, stage1: null, resumed: true,
  };
}

/**
 * A run as its owner sees it (GET /studio-api/pregraph/:id). `stop` is the in-process abort handle launchPregraph sets and the
 * journal never stores, so a run marked running without it has no process behind it (an operator restart left it): it reads as
 * interrupted, so the card offers Try again. Its events and seen keys stay, so the ticker still shows the steps it reached.
 */
export function runView(state) {
  const { stop, launch: _launch, source: _source, seen, checkpoint: _checkpoint, ...shown } = state;
  const status = state.status === 'running' && !stop ? 'interrupted' : state.status;
  return { ...shown, status, events: state.events.slice(-8), seen: seenList(seen),
    resumable: RESUMABLE.has(status), resumed_at: state.resumed_at ?? [], steps_done: Object.keys(state.checkpoint ?? {}), stage1_done: Boolean(state.stage1_done) };
}

/**
 * The fields a run takes when its process starts (launchPregraph and every resume): running, with a start time and no finish.
 * A journal-restored run is 'interrupted' until this runs, so Try again moves it from interrupted to running under the same id.
 */
export function startedFields(now = new Date().toISOString()) {
  return { status: 'running', started: now, finished: null };
}

/**
 * Whether a run is a live build of its person that can still finish: running, or held for the press with its launch in place.
 * A held run restored from the journal has no launch function (it is not stored), so it can never be approved and must not
 * block a resume (studio/server.mjs resumeRun reads the person's build through this).
 */
export function holdsBuild(state) {
  if (!state) return false;
  if (state.status === 'running') return true;
  return state.status === 'awaiting_approval' && typeof state.launch === 'function';
}

/**
 * The approve press for a run: { ok: true } after its launch runs, or the refusal when the run is not awaiting approval
 * (or has no launch function to run). Only the person's press reaches this (POST /studio-api/pregraph/:id/approve).
 */
export function approveRun(state) {
  if (state?.status !== 'awaiting_approval' || typeof state.launch !== 'function') return { error: 'not_awaiting_approval' };
  state.launch();
  return { ok: true };
}
