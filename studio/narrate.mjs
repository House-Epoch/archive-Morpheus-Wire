// Progress in the chat: short plain lines Morpheus says by itself when the graph build reaches a new stage. They are
// stored in the conversation as assistant entries (kind: 'update'), so the page shows them and a reload keeps them.
// Lines never name internals (no counts, levels, nodes or ids); each one is said once per build.

export const LINES = {
  started: "Thanks - I'm starting on your story graph now. Keep chatting anytime; I'll let you know how it goes.",
  time: 'Still working on the graph - learning what happens and when.',
  binding: 'Connecting everything together - one more moment.',
  first_version: "The first version of your graph is ready. Now I'm filling in the details.",
  first_version_notes: "The first version of your graph is ready. Now I'm filling in the details, starting with what you told me.",
  halfway: 'Still growing your graph - about halfway through the details.',
  complete: 'Your story graph is complete. Have a look in the Graph tab whenever you like.',
  waiting: "Pausing for a moment while your sign-in refreshes - I'll carry on by myself.",
  stopped: 'The graph build stopped before it finished. Everything so far is saved - say "continue" and I\'ll pick it back up.',
};

const quote = text => {
  const t = String(text ?? '').replace(/\s+/g, ' ').trim();
  return t.length > 90 ? t.slice(0, 87).trimEnd() + '...' : t;
};
/** The line for a note or added source that is now in the graph. */
export function appliedLine(item) {
  if (item?.kind === 'source') return 'The extra story text you added is in the graph now.';
  const q = quote(item?.text);
  if (!item?.levels?.length) return q ? `I read your note ("${q}") - the graph already had that covered.` : 'I read your note - the graph already had that covered.';
  return q ? `Your note is in the graph now: "${q}"` : 'Your note is in the graph now.';
}

/** Pre-graph event -> line key (or null). `half` is true once at least half of the Time Graph work is done. */
export function pregraphKey(e) {
  if (!e?.type) return null;
  if (e.type === 'windows_done' && e.of > 1 && e.done * 2 >= e.of) return 'time';
  if (e.type === 'progress' && e.stage === 'stage1') return 'time';
  if (e.type === 'stage2_mode' || e.type === 'stage2_pass' || e.type === 'binding_write') return 'binding';
  if (e.type === 'waiting_for_session') return 'waiting';
  if (e.type === 'blocked') return 'stopped';
  return null;
}

/** Graph Note event -> line key (or null). The loop's own level numbers stay internal. */
export function graphNoteKey(e, status) {
  if (e?.type !== 'graph_note') return null;
  if (e.event === 'level_done' && e.level === 3) return 'halfway';
  if (e.event === 'level_done' && e.level === 6 && !(status?.queue?.length)) return 'complete';
  return null;
}

/**
 * One narrator per server. say() appends a line to (user, project)'s conversation, once per key; while a chat turn is
 * streaming for that conversation the line waits and is written right after the turn (flush), so it never lands between
 * a tool call and its result.
 */
export function createNarrator({ store, busy = () => false, now = () => new Date().toISOString(), log = () => undefined }) {
  const said = new Set();
  const waiting = new Map();
  const write = async (user, project, content) => {
    try { await store.appendChat(user, project, [{ role: 'assistant', kind: 'update', content, at: now() }]); }
    catch (error) { log(error); }
  };
  return {
    async say(user, project, key, content) {
      if (!user || !project || !content) return false;
      const id = user + ':' + project + ':' + key;
      if (said.has(id)) return false;
      said.add(id);
      const conv = user + ':' + project;
      if (busy(conv)) { waiting.set(conv, [...(waiting.get(conv) || []), content]); return true; }
      await write(user, project, content);
      return true;
    },
    /** Writes the lines held during a turn. Called when the turn ends. */
    async flush(user, project) {
      const conv = user + ':' + project;
      const held = waiting.get(conv);
      if (!held) return;
      waiting.delete(conv);
      for (const content of held) await write(user, project, content);
    },
    /** A new build on the same conversation may say its lines again. */
    reset(user, project, prefix = '') {
      const head = user + ':' + project + ':' + prefix;
      for (const id of [...said]) if (id.startsWith(head)) said.delete(id);
    },
  };
}
