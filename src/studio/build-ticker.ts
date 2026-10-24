/**
 * The three-step ticker on the build card (Learning, Relating, Verifying), read from a run's events. Pure: the card polls the
 * run and passes its events and status here, so a reload rebuilds the same ticker from the same list.
 * Event names come from studio/pregraph.mjs, studio/stage2-modes.mjs, studio/skill/binding.mjs and studio/skill/mentions.mjs.
 */
export type TickerState = 'done' | 'active' | 'upcoming' | 'failed';
export type TickerStep = { label: 'Learning' | 'Relating' | 'Verifying'; state: TickerState };
export type Ticker = { steps: TickerStep[]; started: boolean; done: boolean };

const LABELS: TickerStep['label'][] = ['Learning', 'Relating', 'Verifying'];
const LEARNING = new Set(['stage1', 'windows_done', 'stage1_wave_done', 'stage1_batch_saved', 'place', 'stage1_done']);
const RELATING = new Set(['stage2_mode', 'binding_write', 'binding_loop', 'binding_loops_done']);
const VERIFYING = new Set(['mvg', 'done']);
// Story Atom's own jobs after the binding loops: their progress belongs to Verifying.
const VERIFY_STAGES = new Set(['cleanup', 'l5_pass', 'living_stage']);
// The events that turn the active step red. Every other event (waiting, submit_answer_lost, internal_error_recovered...) is neutral.
const STOPS = new Set(['blocked', 'windows_failed']);

/** The step index an event moves the ticker to, 'stop' for a failure event, or null for an event that moves nothing. */
function stepOf(e: { type?: unknown; stage?: unknown }): number | 'stop' | null {
  const type = typeof e.type === 'string' ? e.type : '';
  if (STOPS.has(type)) return 'stop';
  if (type === 'progress') {
    const stage = typeof e.stage === 'string' ? e.stage : '';
    if (stage === 'stage1') return 0;
    return VERIFY_STAGES.has(stage) ? 2 : null;
  }
  if (LEARNING.has(type)) return 0;
  if (RELATING.has(type)) return 1;
  if (VERIFYING.has(type)) return 2;
  return null;
}

/**
 * The ticker of a run. The furthest step an event reached is kept, so the ticker never moves backwards and any unknown
 * event is ignored. A failure event marks the step it is on red until a later event moves the run past it. Before the
 * first event nothing is started; the first event starts Learning (the card shows Starting until then). Done only on the
 * done event (or a done status), when every step is done.
 */
export function tickerOf(events: readonly unknown[], status: string): Ticker {
  let reached = -1;
  let stopped = false;
  let done = status === 'done';
  for (const raw of events) {
    const e = (raw && typeof raw === 'object' ? raw : {}) as { type?: unknown; stage?: unknown };
    if (e.type === 'done') done = true;
    const at = stepOf(e);
    if (at === 'stop') stopped = true;
    else if (at !== null && at > reached) { reached = at; stopped = false; }
  }
  const started = events.length > 0 || done;
  const current = Math.max(reached, 0);
  const steps = LABELS.map((label, i): TickerStep => {
    let state: TickerState;
    if (done) state = 'done';
    else if (!started) state = 'upcoming';
    else if (stopped && i === current) state = 'failed';
    else if (i < current) state = 'done';
    else if (i === current) state = 'active';
    else state = 'upcoming';
    return { label, state };
  });
  return { steps, started, done };
}
