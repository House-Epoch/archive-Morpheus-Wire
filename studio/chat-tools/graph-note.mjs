// Chat tool for the Graph Note skill: the person's story notes and corrections go to the project's Graph Note loop.
// ctx.graphNote (CONTRACT.md + Amendment 1): status(project), start(project), note(project, { text, kind }) -> { id },
// receipt(project, id) -> { id, kind, status, ... }.
// Progress counts only the person's own notes (status.receipts). The postbox, inboxes, levels, ripples and the
// Investigator are internal and never reported in 'tell'.
import { PID_NOTE, needProject, obj } from '../tool-helpers.mjs';

const NOTE_MAX = 20000;
const ACTIONS = ['note', 'status', 'start', 'receipt'];
const KINDS = ['note', 'correction'];
const WAITING = new Set(['queued', 'routed', 'applied_rippling']);

/** Compact progress in plain words, counted from the person's receipts only. */
function progress(status) {
  const s = status && typeof status === 'object' ? status : {};
  const receipts = Array.isArray(s.receipts) ? s.receipts : [];
  const waiting = receipts.filter(r => WAITING.has(r?.status)).length;
  const applied = receipts.filter(r => r?.status === 'applied').length;
  const failed = receipts.filter(r => r?.status === 'failed').length;
  const settled = Boolean(s.settled);
  let tell = 'The story is up to date.';
  if (!s.started) tell = 'The story update has not started yet.';
  else if (!settled || waiting > 0) tell = `Still working on the story: ${waiting} of your notes waiting, ${applied} applied.`;
  if (failed > 0) tell += ' Some of your notes did not land yet.';
  return { started: Boolean(s.started), running: Boolean(s.running), settled, notes_waiting: waiting, notes_applied: applied, notes_failed: failed, tell };
}

/** One note's receipt in plain words: applied, still working, or failed. */
function receiptTell(status) {
  if (status === 'applied') return 'Added.';
  if (status === 'failed') return "That didn't land. Do you want me to send it again?";
  return 'Still working on that.';
}

export const TOOLS = [
  {
    name: 'graph_note',
    description: "Story details and corrections for a built graph. note: their words unchanged, kind correction if the graph is wrong, else note. "
      + 'receipt (id), status, start. Not for new scenes (add_source).',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      text: { type: 'string', minLength: 1, maxLength: NOTE_MAX, description: 'For note: the person\'s words, unchanged.' },
      kind: { type: 'string', enum: KINDS, description: 'For note: correction when the person says the graph is wrong, otherwise note. Defaults to note.' },
      id: { type: 'string', pattern: '^inbox_\\d+$', description: 'For receipt: the note_id returned by note.' },
      project_id: PID_NOTE,
    }, ['action']),
    async handler(ctx, a) {
      if (!ACTIONS.includes(a.action)) throw new Error('invalid_action');
      const project = needProject(ctx, a);
      if (a.action === 'status') return progress(await ctx.graphNote.status(project));
      if (a.action === 'start') return { ...progress(await ctx.graphNote.start(project)), tell: "Okay, I've started updating the story." };
      if (a.action === 'receipt') {
        if (typeof a.id !== 'string' || !/^inbox_\d+$/.test(a.id)) throw new Error('invalid_id');
        const r = await ctx.graphNote.receipt(project, a.id);
        if (!r) throw new Error('not_found');
        return { note_id: a.id, status: r.status, tell: receiptTell(r.status) };
      }
      const kind = a.kind ?? 'note';
      if (!KINDS.includes(kind)) throw new Error('invalid_kind');
      const text = typeof a.text === 'string' ? a.text : '';
      if (!text.trim()) throw new Error('text_required');
      if (text.length > NOTE_MAX) throw new Error('text_too_long');
      // A note waits for a running loop; if none is running, start it first (start is idempotent).
      const before = await ctx.graphNote.status(project);
      if (!before?.running) await ctx.graphNote.start(project);
      const out = await ctx.graphNote.note(project, { text, kind });
      const accepted = Boolean(out?.id);
      return {
        accepted,
        note_id: out?.id ?? null,
        tell: accepted ? "Got it - I'll update the story with that." : "That didn't land. Do you want me to send it again?",
      };
    },
  },
];
