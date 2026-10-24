// Studio chat tool: add_source. Replaces the old add_source tool in studio/tools.mjs. Two steps the person confirms in the chat:
// suggest reads where the new pages fit and writes nothing; confirm adds them after the time point the person agreed to.
// Every action calls the same functions as the add-source routes (studio/server.mjs) through ctx.addSource.
import { attachedSource, ATTACHED, clean, needProject, obj, PID_NOTE, sa } from '../tool-helpers.mjs';

// How long suggest waits for the placement: every intervalMs, up to timeoutMs. Exported so tests can shorten it.
export const POLL = { intervalMs: 2000, timeoutMs: 150000 };

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** A plain description of the time point the new scene follows: its place, time of day and first words. Null if it cannot be read. */
async function describeSpot(ctx, project_id, id) {
  try {
    const win = await sa(ctx, 'story_atom_window', { project_id, from: id, to: id });
    const t = (win?.time_points ?? [])[0];
    if (!t) return null;
    const words = String(t.text ?? '').replace(/\s+/g, ' ').trim().split(' ').slice(0, 8).join(' ');
    const head = t.location ? `the scene at ${t.location}` : 'the scene';
    const when = t.time_of_day ? ` at ${String(t.time_of_day).toLowerCase()}` : '';
    return `${head}${when}, which opens "${words}..."`;
  } catch {
    return null;
  }
}

/** The finished suggestion, in plain words for the chat. The form keeps its ids only where the confirm call needs them. */
async function suggested(ctx, project_id, result) {
  const form = result?.form ?? {};
  const opens = !form.after_time_point;
  const where = opens ? 'the very start of the story' : await describeSpot(ctx, project_id, form.after_time_point);
  const tell = opens
    ? 'This scene fits at the very start of the story. Shall I put it there?'
    : where ? `This scene fits after ${where}. Shall I put it there?` : 'This scene has a place in the story. Shall I put it there?';
  return {
    status: 'suggested',
    suggested_after: form.after_time_point ?? null,
    reason: form.reason ?? null,
    where_in_story: where,
    who: (form.who ?? []).map(w => ({ name: w.mention, is_new: w.node_id === 'new', why: w.why ?? null })),
    places: [...new Set((form.per_new_time_point ?? []).map(p => p.place).filter(Boolean))],
    tell,
  };
}

// Busy answers from the add-source routes (studio/server.mjs): the route refuses with the code as its message (HTTP 409).
// They are not failures: the person is told, and the same call is made again once the other work is done.
const BUSY = {
  graph_note_running: { status: 'busy', retry: true, tell: "I'm still updating the story from your last note. I'll put the scene in as soon as that's done." },
  pregraph_already_running: { status: 'busy', retry: true, tell: 'Something else is still being built. I\'ll try again in a moment.' },
};
/** Runs a route call; a busy refusal becomes a busy answer, any other error propagates unchanged. */
async function whileNotBusy(call) {
  try {
    return { done: await call() };
  } catch (error) {
    const busy = BUSY[error?.message];
    if (!busy) throw error;
    return { busy: { ...busy, error: error.message } };
  }
}

async function suggest(ctx, a) {
  const project_id = needProject(ctx, a);
  const source = a.attached ? await attachedSource(ctx) : null;
  const text = source ? source.text : a.text;
  if (!text) throw new Error('text_or_attached_required');
  const started = await whileNotBusy(() => ctx.addSource.suggest(project_id, clean({ text, name: a.name ?? source?.name })));
  if (started.busy) return started.busy;
  const deadline = Date.now() + POLL.timeoutMs;
  for (;;) {
    const state = await ctx.addSource.view(project_id);
    if (state?.status === 'suggested') return suggested(ctx, project_id, state.result);
    if (state?.status === 'failed') return { status: 'failed', error: state.result?.error ?? null, tell: 'I could not work out where this scene fits. Nothing was written. Shall I try again?' };
    if (Date.now() + POLL.intervalMs > deadline) return { status: 'running', tell: 'Still reading where this scene fits. I will check again.' };
    await sleep(POLL.intervalMs);
  }
}

async function confirm(ctx, a) {
  const project_id = needProject(ctx, a);
  if (typeof a.after !== 'string' || !a.after) throw new Error('after_required: confirm only with the time point the person agreed to');
  const submitted = await whileNotBusy(() => ctx.addSource.submit(project_id, { after: a.after }));
  if (submitted.busy) return submitted.busy;
  return { status: submitted.done?.status ?? 'running', tell: 'Putting the new scene in now.' };
}

async function status(ctx, a) {
  const state = await ctx.addSource.view(needProject(ctx, a));
  if (state?.status === 'done') {
    const n = (state.result?.new_time_points ?? []).length;
    return { status: 'done', new_time_points: n, tell: `The new scene is in, with its people and places. It adds ${plural(n, 'new time point')}.` };
  }
  if (state?.status === 'failed') return { status: 'failed', error: state.result?.error ?? null, tell: 'The new scene could not be added.' };
  if (state?.status === 'suggested') return { status: 'suggested', tell: 'The placement is waiting for the person to confirm it.' };
  return { status: state?.status ?? 'unknown', tell: 'Still adding the new scene.' };
}

async function cancel(ctx, a) {
  const r = await ctx.addSource.cancel(needProject(ctx, a));
  return { status: 'cancelled', tell: r?.cancelling ? 'Stopping the new scene now.' : 'Nothing was being added.' };
}

const ACTIONS = { suggest, confirm, status, cancel };

export const TOOLS = [{
  name: 'add_source',
  description: 'Adds new pages or a new scene to a project that already has a graph, in steps the person confirms in the chat. '
    + 'Triggers: "I wrote a new scene", "here\'s an extra page", "I added a scene between X and Y", or pasted pages that are new to a project with a graph. '
    + 'Not for a first script (use pre-graph) and not for a correction or a fact about existing text (use graph note). '
    + 'action suggest: reads where the new pages fit and returns the placement with its reason; it writes NOTHING. Pass text, or attached: true for the attached script. Then tell the person the placement and wait for their answer. '
    + 'action confirm: pass after, the time point the person agreed to (the suggested one, or the spot they named). Call confirm ONLY after the person explicitly agreed in the chat. '
    + 'If suggest or confirm answers busy (retry: true), tell the person its tell line, wait a moment, and call the same action again with the same arguments. '
    + 'action status: check progress until it is done. action cancel: stop an add that is running.',
  params: obj({
    action: { type: 'string', enum: ['suggest', 'confirm', 'status', 'cancel'], description: 'suggest, confirm, status or cancel.' },
    project_id: PID_NOTE,
    text: { type: 'string', minLength: 1, maxLength: 600000, description: 'The new pages only (suggest).' },
    attached: ATTACHED,
    name: { type: 'string', maxLength: 200, description: 'A short name for the new pages (optional).' },
    after: { type: 'string', minLength: 1, maxLength: 200, description: 'The time point the person confirmed (confirm only).' },
  }, ['action']),
  async handler(ctx, a) {
    const fn = ACTIONS[a.action];
    if (!fn) throw new Error('unknown_action');
    return fn(ctx, a);
  },
}];
