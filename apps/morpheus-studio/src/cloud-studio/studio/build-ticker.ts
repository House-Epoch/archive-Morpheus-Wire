/**
 * The four-step ticker on the build card (Learning, Relating, Verifying, Complete), read from a run. Pure: the card polls the run
 * and passes its status, its events and, when the server sends it, the run's `seen` keys here, so a reload rebuilds the same
 * ticker. The server keeps `seen` for the whole run (not only the newest events), so the early steps survive the event cap.
 * Event names come from studio/pregraph.mjs, studio/skill/binding.mjs, studio/skill/mentions.mjs
 * and studio/time-graph-owners.mjs.
 */
export type TickerState = 'done' | 'active' | 'upcoming' | 'failed';
export type TickerStep = { label: 'Learning' | 'Relating' | 'Verifying' | 'Complete'; state: TickerState };
export type Ticker = { steps: TickerStep[]; started: boolean; done: boolean };
/** A ticker key the run produced with the first and last event position it came at. */
export type SeenKey = { key: string; first: number; last: number };

const LABELS: TickerStep['label'][] = ['Learning', 'Relating', 'Verifying', 'Complete'];
// The stage names a binding pass gives its progress (studio/skill/binding.mjs and mentions.mjs; the tallies are named there).
const BINDING_1_STAGES = [
  'binding_1_parents', 'binding_1_characters', 'binding_1_locations', 'binding_1_time_of_day',
  'binding_1_mentions_characters', 'binding_1_mentions_locations', 'binding_1_mark_unresolved',
];
const BINDING_2_STAGES = ['binding_2_levels', 'binding_2_semantic'];
// Story Atom's own jobs after the binding passes: their progress belongs to Complete.
const COMPLETE_STAGES = ['cleanup', 'l5_pass', 'living_stage'];
// The keys that move the ticker onto each step. Time points (Learning) are the stage-1 events and their saves; Relating is
// binding pass 1 (R0 is the row before it); Verifying is binding pass 2 (R1 ends pass 1); Complete starts when pass 2
// finishes (R2 or binding_loops_done) and is active until the done event.
const STEP_OF_KEY = new Map<string, number>([
  ...['stage1', 'windows_done', 'stage1_wave_done', 'stage1_batch_saved', 'place', 'stage1_done', 'progress:stage1', 'build_started', 'build_job', 'build_job:stage1'].map(k => [k, 0] as const),
  ...['stage2_mode', 'binding_write:1', 'binding_loop:R0', 'build_job:binding', 'build_job:binding_1', ...BINDING_1_STAGES.map(s => `progress:${s}`)].map(k => [k, 1] as const),
  ...['binding_write:2', 'binding_loop:R1', 'build_job:binding_2', ...BINDING_2_STAGES.map(s => `progress:${s}`)].map(k => [k, 2] as const),
  ...['binding_loop:R2', 'binding_loops_done', 'mvg', 'build_job:complete', ...COMPLETE_STAGES.map(s => `progress:${s}`)].map(k => [k, 3] as const),
]);
// The events that turn the active step red. Every other event (waiting, submit_answer_lost, internal_error_recovered...) is neutral.
const STOPS = new Set(['blocked', 'windows_failed']);
// Run statuses that end without a finished graph: the active step turns red, unless the run is done. stage1_done is not here:
// it is the normal end of a stage-1-only run, and the card reads it as the first part done (see FIRST_PART_DONE).
// interrupted: the operator stopped while the run was going (studio/pregraph-resume.mjs runView); its reached steps stay.
export const FAILED_STATUSES = ['failed', 'stopped', 'blocked', 'needs_repair', 'expired', 'interrupted', 'graph_missing', 'graph_unverified'];
// The stage-1-only end (studio/pregraph.mjs): Learning reads done and nothing is active.
const FIRST_PART_DONE = 'stage1_done';

/**
 * The key an event is remembered under: its type, with the round for binding_write, the loop for binding_loop, and the stage
 * for progress ('progress:<stage>'). The server uses the same rule (studio/pregraph-record.mjs). Keys with no step still count.
 */
export function keyOf(e: unknown): string {
  const ev = (e && typeof e === 'object' ? e : {}) as { type?: unknown; stage?: unknown; round?: unknown; loop?: unknown };
  const type = typeof ev.type === 'string' ? ev.type : '';
  if (!type) return '';
  if (type === 'progress') return `progress:${typeof ev.stage === 'string' ? ev.stage : ''}`;
  if (type === 'binding_write') return `binding_write:${String(ev.round ?? '')}`;
  if (type === 'binding_loop') return `binding_loop:${String(ev.loop ?? '')}`;
  if (type === 'build_job') {
    const jb = ev as { stage?: unknown; job?: unknown };
    const s = typeof jb.stage === 'string' ? jb.stage : typeof jb.job === 'string' ? jb.job : '';
    return s ? `build_job:${s}` : 'build_job';
  }
  return type;
}

/** The steps the chat hears about when they turn green (the same order as the ticker; 'started' is the card's own Approve press). */
export const NOTICE_STEPS = ['learning', 'relating', 'verifying', 'complete'] as const;
export type NoticeStep = typeof NOTICE_STEPS[number];

/**
 * The ticker before a run exists: nothing started, every step upcoming. A press on Approve starts a run with no green step, so
 * the card's baseline is this, not the first read: a step already green at that first read (the poll came late) is still news.
 */
export const BEFORE_RUN: Ticker = tickerOf([], 'running');

/**
 * The notice steps that turned green between two reads of a run. The first read (before is null) is the baseline: nothing is
 * new yet, so a card mounted on a run that is already past a step does not announce it.
 */
export function newlyDone(before: Ticker | null, after: Ticker): NoticeStep[] {
  if (!before) return [];
  return NOTICE_STEPS.filter((_, i) => after.steps[i].state === 'done' && before.steps[i].state !== 'done');
}

/** The seen keys of a plain event list, positions counted from 1: the same shape the server keeps, so the events alone rebuild the ticker. */
export function seenOf(events: readonly unknown[]): SeenKey[] {
  const out = new Map<string, SeenKey>();
  events.forEach((e, i) => {
    const key = keyOf(e);
    if (!key) return;
    const at = i + 1;
    out.set(key, { key, first: out.get(key)?.first ?? at, last: at });
  });
  return [...out.values()];
}

/** The step a key moves the ticker to: 0-3, 'stop' for a failure key, or null for a key that moves nothing. */
function stepOfKey(key: string): number | 'stop' | null {
  if (STOPS.has(key)) return 'stop';
  return STEP_OF_KEY.get(key) ?? null;
}

/**
 * The ticker of a run. The furthest step reached is kept, so the ticker never moves backwards and any unknown event is
 * ignored. A failure event marks the step it is on red until a later event moves the run past it: red when the last failure
 * came after the first event of the furthest step. A run that ended in a failed status is red on its step too, even with no
 * failure event. Before the first event nothing is started; the first event starts Learning (the card shows Starting until
 * then). A stage-1-only end (stage1_done) reads Learning done, unless a failure came after Learning began: then Learning is red.
 * Done only on the done event (or a done status), when every step is done; Complete is never done before that.
 * `seen` (the server's keys) is used when given.
 */
export function tickerOf(events: readonly unknown[], status: string, seen?: readonly SeenKey[]): Ticker {
  const keys = seen ?? seenOf(events);
  let reached = -1;
  let stopAt = -1;
  let done = status === 'done';
  for (const k of keys) {
    if (k.key === 'done') done = true;
    const at = stepOfKey(k.key);
    if (at === 'stop') stopAt = Math.max(stopAt, k.last);
    else if (at !== null) reached = Math.max(reached, at);
  }
  // The position the furthest step was first reached at; a failure after it (and only after it) is the one that counts.
  let raisedAt = -1;
  for (const k of keys) {
    if (reached >= 0 && stepOfKey(k.key) === reached) raisedAt = raisedAt < 0 ? k.first : Math.min(raisedAt, k.first);
  }
  const firstPartDone = !done && (status === FIRST_PART_DONE || keys.some(k => k.key === FIRST_PART_DONE));
  const started = events.length > 0 || keys.length > 0 || done;
  const stopped = !done && (stopAt > raisedAt || FAILED_STATUSES.includes(status));
  const current = Math.max(reached, 0);
  const steps = LABELS.map((label, i): TickerStep => {
    let state: TickerState;
    if (done) state = 'done';
    else if (firstPartDone && i === 0) state = stopped && current === 0 ? 'failed' : 'done';
    else if (!started) state = 'upcoming';
    else if (stopped && i === current) state = 'failed';
    else if (i < current) state = 'done';
    else if (i === current) state = 'active';
    else state = 'upcoming';
    return { label, state };
  });
  return { steps, started, done };
}

/** The card's phase: the state a run's status and events read as; null while the run has no event yet (still starting). */
export type BuildPhase = 'waiting' | 'starting' | 'building' | 'done' | 'partial' | 'failed' | 'declined';
export function buildPhaseOf(status: string, events: readonly unknown[]): BuildPhase | null {
  if (status === 'done') return 'done';
  if (status === 'stage1_done') return 'partial';
  if (status === 'graph_recovering') return 'building';
  if (FAILED_STATUSES.includes(status)) return 'failed';
  if (status === 'declined') return 'declined';
  // A held build waits for the person's press, whatever events an earlier attempt left on it.
  if (status === 'awaiting_approval') return 'waiting';
  return events.length > 0 ? 'building' : null;
}

// The statuses the server resumes under the same run id (studio/run-journal.mjs RESUMABLE). Other failed statuses (needs_repair,
// expired) have no run to continue, so their Try again starts from the project as before.
const RESUMABLE_STATUSES = ['interrupted', 'failed', 'stopped', 'blocked', 'graph_missing'];
/**
 * Which resume call the card's Try again makes. A run that can resume goes to its own route, so the same run id, journal and
 * steps continue; otherwise (no run id, or a status with no run to continue) the project route starts a resume from the project.
 */
export function resumeCall({ run, project, status }: { run: string; project: string; status: string }): { url: string; body?: { project: string } } {
  // graph_missing is handled by the same-run, provider-free recovery route; it never starts a project build.
  if (run && RESUMABLE_STATUSES.includes(status)) return { url: '/studio-api/pregraph/' + encodeURIComponent(run) + '/resume' };
  return { url: '/studio-api/pregraph/resume', body: { project } };
}

/**
 * The card a chat tool result puts in the chat: a build_graph result that names a run. `offer` is a cut-off build the chat
 * offered to continue (its press reads Continue building). A result that says the project is already building carries the
 * live run's id, so the card follows that run as building.
 */
export function buildCardOf(tool: { name: string; structured?: Record<string, unknown> | null }): { run: string; status: string; offer: boolean } | null {
  const st = tool.structured;
  if (tool.name !== 'build_graph' || typeof st?.run_id !== 'string') return null;
  const status = st.status === 'already_building' ? 'running' : String(st.status ?? '');
  return { run: st.run_id, status, offer: st.resume === true };
}
