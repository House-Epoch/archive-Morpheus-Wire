// Chat tool for the Graph Note skill: the person's story notes and corrections go to the project's Graph Note loop.
// ctx.graphNote (CONTRACT.md + Amendment 1): status(project), start(project), note(project, { text, kind }) -> { id },
// receipt(project, id) -> { id, kind, status, ... }.
// Progress counts only the person's own notes (status.receipts). The postbox, inboxes, levels, ripples and the
// Investigator are internal and never reported in 'tell'.
import { PID_NOTE, needProject, obj, sa } from '../tool-helpers.mjs';

const NOTE_MAX = 20000;
const ACTIONS = ['note', 'status', 'start', 'receipt'];
const KINDS = ['note', 'correction'];
const WAITING = new Set(['queued', 'routed', 'applied_rippling']);
// Story Atom's graph-note tools (sa-graphnote schema v1, story-atom#43): the agent picks the path, code never routes (EJ Q1).
const PATHS = ['direct', 'inbox'];
const PATH_TOOL = { direct: 'story_atom_graph_note_write', inbox: 'story_atom_graph_note_inbox' };
const ORIGIN = { surface: 'studio_chat' };

/** The note through Story Atom's own tool on the path the agent chose; null when Story Atom does not offer it yet. */
async function noteInStoryAtom(ctx, project, path, note) {
  const tools = typeof ctx.saTools === 'function' ? await ctx.saTools().catch(() => []) : [];
  if (!tools.includes(PATH_TOOL[path])) return null;
  if (path === 'direct') {
    const out = await sa(ctx, PATH_TOOL.direct, { project_id: project, note, origin: ORIGIN });
    return { path, accepted: true, changed: Boolean(out?.changed), written: out?.written ?? null, rejected: out?.rejected ?? null,
      tell: out?.changed ? 'Added.' : 'That note did not change the story.' };
  }
  const out = await sa(ctx, PATH_TOOL.inbox, { project_id: project, item: note, origin: ORIGIN });
  return { path, accepted: Boolean(out?.run), run: out?.run ?? null,
    tell: out?.run ? 'Noted. It is being worked into the story.' : "That didn't land. Do you want me to send it again?" };
}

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
  else if (!settled || waiting > 0) tell = 'Your notes are being worked into the story.';
  if (failed > 0) tell += ' Some of your notes did not land yet.';
  return { started: Boolean(s.started), running: Boolean(s.running), settled, notes_waiting: waiting, notes_applied: applied, notes_failed: failed, tell };
}

const NO_WRITE = /nothing new to write|no change|nothing to write|did not change/i;

/**
 * Writes made by a receipt's settled deliveries and ripples. A delivery or ripple counts only when it is applied. Its
 * `applied` text either carries counts ("2 added, 0 updated, 1 linked") or is one line from the specialist (one write);
 * "nothing new to write" and empty text count as none.
 */
export function writesIn(receipt) {
  const items = [...(Array.isArray(receipt?.deliveries) ? receipt.deliveries : []), ...(Array.isArray(receipt?.ripples) ? receipt.ripples : [])];
  let n = 0;
  for (const d of items) {
    if (!d || d.status !== 'applied') continue;
    const text = typeof d.applied === 'string' ? d.applied.trim() : '';
    if (!text || NO_WRITE.test(text)) continue;
    const counts = [...text.matchAll(/(\d+) (added|updated|linked)/g)].map(m => Number(m[1]));
    n += counts.length ? counts.reduce((a, b) => a + b, 0) : 1;
  }
  return n;
}

/**
 * One note's receipt in plain words. Applied with no write says the story did not change (never "Added."). A held or
 * unplaced part adds a line. Still working and failed keep their plain lines.
 */
export function receiptOut(receipt) {
  const status = receipt?.status;
  const closer = (Array.isArray(receipt?.held) && receipt.held.length) || (Array.isArray(receipt?.unplaced) && receipt.unplaced.length);
  const part = closer ? ' Part of it needs a closer look.' : '';
  if (status === 'applied') {
    const changed = writesIn(receipt) > 0;
    const tell = changed
      ? 'Added.' + part
      : 'That note did not change the story.' + part + ' Do you want me to try saying it another way?';
    return { changed, tell };
  }
  if (status === 'failed') return { changed: null, tell: "That didn't land. Do you want me to send it again?" };
  return { changed: null, tell: 'Still working on that.' };
}

export const TOOLS = [
  {
    name: 'graph_note',
    description: 'Story details and corrections once built. note: their words; path direct or inbox. receipt, status, start.',
    params: obj({
      action: { type: 'string', enum: ACTIONS },
      text: { type: 'string', minLength: 1, maxLength: NOTE_MAX, description: 'Their words.' },
      kind: { type: 'string', enum: KINDS, description: 'correction if wrong.' },
      id: { type: 'string', pattern: '^inbox_\\d+$', description: 'note_id.' },
      path: { type: 'string', enum: PATHS, description: 'direct or inbox.' },
      forms: { type: 'object' },
      run: { type: 'string', maxLength: 120, description: 'inbox run.' },
      project_id: PID_NOTE,
    }, []),
    async handler(ctx, a) {
      // A note sent with its words and no action is a note (loop 8: the person's details were refused for a missing action).
      if (a.action === undefined && ((typeof a.text === 'string' && a.text.trim()) || (a.forms && typeof a.forms === 'object'))) a = { ...a, action: 'note' };
      if (!ACTIONS.includes(a.action)) throw new Error('invalid_action');
      const project = needProject(ctx, a);
      if (a.action === 'status') return progress(await ctx.graphNote.status(project));
      if (a.action === 'start') return { ...progress(await ctx.graphNote.start(project)), tell: "Okay, I've started updating the story." };
      if (a.action === 'receipt' && typeof a.run === 'string' && a.run) {
        // An inbox note sent to Story Atom: its run reports the result; a change is said only when it is true.
        const r = await sa(ctx, 'story_atom_run', { run: a.run });
        const done = Boolean(r?.done || r?.status === 'done');
        const changed = done ? Boolean(r?.result?.changed) : null;
        return { run: a.run, status: r?.status ?? null, changed,
          tell: !done ? 'Still working on that.' : changed ? 'Added.' : 'That note did not change the story. Do you want me to try saying it another way?' };
      }
      if (a.action === 'receipt') {
        if (typeof a.id !== 'string' || !/^inbox_\d+$/.test(a.id)) throw new Error('invalid_id');
        const r = await ctx.graphNote.receipt(project, a.id);
        if (!r) throw new Error('not_found');
        const out = receiptOut(r);
        return { note_id: a.id, status: r.status, changed: out.changed, tell: out.tell };
      }
      const kind = a.kind ?? 'note';
      if (!KINDS.includes(kind)) throw new Error('invalid_kind');
      const text = typeof a.text === 'string' ? a.text : '';
      if (a.forms && typeof a.forms === 'object' && !text.trim()) {
        const out = await sa(ctx, 'story_atom_change', { project_id: project, forms: a.forms });
        const changed = Boolean((out?.written ?? 0) > 0 || (Array.isArray(out?.written_entries) && out.written_entries.length > 0));
        return { path: 'direct', accepted: true, changed, written: out?.written ?? null, rejected: out?.rejected ?? null,
          tell: changed ? 'Added.' : 'That note did not change the story.' };
      }
      if (!text.trim()) throw new Error('text_required');
      if (text.length > NOTE_MAX) throw new Error('text_too_long');
      if (a.path !== undefined || (a.forms && typeof a.forms === 'object')) {
        const chosenPath = a.path ?? 'direct';
        if (!PATHS.includes(chosenPath)) throw new Error('invalid_path');
        const notePayload = {
          text,
          kind,
          ...(a.forms && typeof a.forms === 'object' ? { forms: a.forms } : {}),
          ...(typeof a.about === 'string' && a.about.trim() ? { about: a.about.trim() } : {}),
          ...(Array.isArray(a.time_points) && a.time_points.length ? { time_points: a.time_points } : {}),
        };
        const out = await noteInStoryAtom(ctx, project, chosenPath, notePayload);
        if (out) return out;
        if (a.forms && typeof a.forms === 'object') {
          const directOut = await sa(ctx, 'story_atom_change', { project_id: project, forms: a.forms });
          const changed = Boolean((directOut?.written ?? 0) > 0 || (Array.isArray(directOut?.written_entries) && directOut.written_entries.length > 0));
          return { path: 'direct', accepted: true, changed, written: directOut?.written ?? null, rejected: directOut?.rejected ?? null,
            tell: changed ? 'Added.' : 'That note did not change the story.' };
        }
      }
      // A note waits for a running loop; if none is running, start it first (start is idempotent).
      const before = await ctx.graphNote.status(project);
      if (!before?.running) await ctx.graphNote.start(project);
      const out = await ctx.graphNote.note(project, { text, kind });
      const accepted = Boolean(out?.id);
      return {
        accepted,
        note_id: out?.id ?? null,
        tell: accepted ? 'Noted.' : "That didn't land. Do you want me to send it again?",
      };
    },
  },
];
