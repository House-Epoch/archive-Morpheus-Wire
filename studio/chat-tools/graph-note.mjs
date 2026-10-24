// Chat tool for the Graph Note skill: the person's story notes go to the project's Graph Note loop.
// ctx.graphNote (CONTRACT.md): status(project), start(project), note(project, { text }) -> { id }.
// Background work (the Investigator, ripples, levels) is never reported in 'tell'.
import { PID_NOTE, needProject, obj } from '../tool-helpers.mjs';

const NOTE_MAX = 20000;
const ACTIONS = ['note', 'status', 'start'];

const sumLists = lists => Object.values(lists && typeof lists === 'object' ? lists : {})
  .reduce((n, list) => n + (Array.isArray(list) ? list.length : 0), 0);

/** Compact progress in plain words: notes waiting, notes applied, and whether the loop has settled. */
function progress(status) {
  const s = status && typeof status === 'object' ? status : {};
  const waiting = (Array.isArray(s.postbox) ? s.postbox.length : 0) + sumLists(s.inboxes);
  const applied = Object.values(s.receipts && typeof s.receipts === 'object' ? s.receipts : {})
    .filter(r => r?.status === 'applied').length;
  const failed = Array.isArray(s.failed) ? s.failed.length : 0;
  const settled = Boolean(s.settled) && waiting === 0;
  let tell = 'The story is up to date.';
  if (!s.started) tell = 'The story update has not started yet.';
  else if (!settled) tell = `Still working on the story: ${waiting} of your notes waiting, ${applied} applied.`;
  if (failed > 0) tell += ' Some of your notes did not land yet.';
  return { started: Boolean(s.started), running: Boolean(s.running), settled, notes_waiting: waiting, notes_applied: applied, tell };
}

export const TOOLS = [
  {
    name: 'graph_note',
    description: "Graph Note: the person's story details and corrections for a project whose graph is built. "
      + "Use action note with text = their words, unchanged, for a detail (\"Rosa is Julie's cousin\") or a correction (\"That's wrong, the bathroom is in Julie's house\"). "
      + 'Use status to check progress, start to begin growing the story. Not for new scenes or pages (use add_source).',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      text: { type: 'string', minLength: 1, maxLength: NOTE_MAX, description: 'For note: the person\'s words, unchanged.' },
      project_id: PID_NOTE,
    }, ['action']),
    async handler(ctx, a) {
      if (!ACTIONS.includes(a.action)) throw new Error('invalid_action');
      const project = needProject(ctx, a);
      if (a.action === 'status') return progress(await ctx.graphNote.status(project));
      if (a.action === 'start') return { ...progress(await ctx.graphNote.start(project)), tell: "Okay, I've started updating the story." };
      const text = typeof a.text === 'string' ? a.text : '';
      if (!text.trim()) throw new Error('text_required');
      if (text.length > NOTE_MAX) throw new Error('text_too_long');
      // A note waits for a running loop; if none is running, start it first (start is idempotent).
      const before = await ctx.graphNote.status(project);
      if (!before?.running) await ctx.graphNote.start(project);
      const out = await ctx.graphNote.note(project, { text });
      const accepted = Boolean(out?.id);
      return {
        accepted,
        note_id: out?.id ?? null,
        tell: accepted ? "Got it - I'll update the story with that." : "That didn't land. Do you want me to send it again?",
      };
    },
  },
];
