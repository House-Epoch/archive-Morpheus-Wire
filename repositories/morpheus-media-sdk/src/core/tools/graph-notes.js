import { z } from 'zod';
import { nodeId, projectId, timePoint } from '../ids.js';

// GRAPH NOTES FROM MEDIA (EJ Q1, 2026-10-26). Morpheus Wire never writes the graph. While it works, the calling agent may hand a
// note to Story Atom through its sa-graphnote contract (schema v1, story-atom PR #43): a small, simple note written directly, or a
// moderate, larger or complex one put in the inbox for Postman. The CALLING AGENT chooses the path; code never routes, reads or
// changes the note. Story Atom's answer is returned as it came (an inbox run is polled with Story Atom's story_atom_run).
const note = z.object({
  text: z.string().min(1).max(8000), kind: z.enum(['note', 'correction']),
  about: z.array(nodeId).max(50).optional(), time_points: z.array(timePoint).max(200).optional(),
  hint_level: z.number().int().min(1).max(6).optional(),
}).strict();
export const graphNoteInput = z.object({
  project_id: projectId, path: z.enum(['direct', 'inbox']), note,
  // Direct path only: forms in the shape of story_atom_change, written by Story Atom exactly as given.
  forms: z.record(z.string().regex(/^[a-z][a-z0-9_]{0,40}$/), z.array(z.record(z.string(), z.unknown())).max(100)).optional(),
  agent: z.string().max(80).optional(), request_id: z.string().max(100).optional(),
}).strict().refine(p => p.path === 'direct' || !p.forms, { message: 'forms go with the direct path only', path: ['forms'] });

export const graphNoteTools = [{
  name: 'send_graph_note', title: 'Send a graph note to Story Atom', bucket: 'media_drive', scope: ['projects:write'], render: 'receipt', mutation: true,
  description: 'Hand a note learned during media work to the Story Atom graph-note skill (sa-graphnote), the same note as story_atom_graph_note_write (direct) and story_atom_graph_note_inbox (inbox). ' +
    'path "direct" writes a small, simple note now; path "inbox" queues a moderate, larger or complex one for Postman (poll the returned run with story_atom_run). You choose the path. ' +
    'note: { text (the words the person used, unchanged), kind note|correction (correction when something already in the story is wrong), about?: node ids, time_points?, hint_level? 1-6 }. ' +
    'Write only what the person confirmed. Morpheus Wire does not write the graph itself.',
  input: graphNoteInput,
  run: async (ctx, p) => {
    const origin = { surface: 'morpheus_media', ...(p.agent ? { agent: p.agent } : {}), ...(p.request_id ? { request_id: p.request_id } : {}) };
    // A Story Atom without the graph-note routes (story-atom PR #43 not deployed) answers 404: said plainly, nothing was written.
    const send = () => (p.path === 'direct'
      ? ctx.storyAtom.graphNoteWrite(ctx.owner, { project_id: p.project_id, note: p.note, ...(p.forms ? { forms: p.forms } : {}), origin })
      : ctx.storyAtom.graphNoteInbox(ctx.owner, { project_id: p.project_id, item: p.note, origin }));
    const answer = await send().catch(error => {
      if (error.status === 404) throw Object.assign(Error('graph_notes_not_available'), { status: 404, category: 'dependency', details: { reason: 'graph_notes_not_available', path: p.path } });
      throw error;
    });
    const summary = p.path === 'direct'
      ? 'Story Atom took the note' + (answer?.changed === true ? ' and changed the graph.' : '; the graph is unchanged.')
      : 'The note is in Story Atom\'s inbox' + (answer?.run ? ' (run ' + answer.run + ')' : '') + '; nothing is changed until that run is done.';
    return { data: answer, summary };
  },
}];
