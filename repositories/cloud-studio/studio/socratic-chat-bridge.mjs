const EVENT_KIND = { 'skill-success': 'skill_completed', 'skill-failure': 'skill_failed' };
const QUIET = new Set(['duplicate', 'suppressed', 'stopped']);
const STATUSES = new Set(['completed', 'pending', 'failed', 'unsupported', 'conflict', 'rejected', 'reconciliation_required', ...QUIET]);

/** Trusted chat-to-harness boundary. Adapters are supplied by the server, never request JSON. */
export async function runSocraticChatBridge({ ctx, person, project, text, turnId, userEntry, entries, notice, store, signal, send, persist }) {
  if (typeof ctx?.socraticHost?.run !== 'function') return null;
  const eventKind = notice?.step === 'skill-pending' && notice.requires_input === true ? 'input_required' : EVENT_KIND[notice?.step];
  if (notice && (!notice.tool_result || !eventKind)) return null;
  const origin = notice?.origin_turn_id ?? (!notice ? turnId : [...entries].reverse().find(e => e.role === 'user' && !e.notice)?.turn_id);
  const eventId = notice?.key ?? turnId;
  const isCurrent = async () => {
    if (signal?.aborted || !origin) return false;
    const latest = (await store.readChat(person.id, project)).findLast(e => e?.role === 'user' && !e.notice);
    return latest?.turn_id === origin;
  };
  const scope = Object.freeze({
    actorId: person.id, projectId: project,
    conversationId: ctx.conversationId ?? `${person.id}:${project}`,
    workspaceId: ctx.workspaceId ?? null,
    turnId: origin ?? turnId, eventId, eventKind: notice ? eventKind : 'user_input',
    currentUserText: notice ? undefined : text,
    currentUserEntryId: notice ? undefined : userEntry.turn_id,
    arrivedAt: userEntry.at, abortSignal: signal, isCurrent,
    ...(notice ? { eventResult: notice.tool_result } : {}),
  });
  let result;
  try { result = await ctx.socraticHost.run(scope); }
  catch { result = { status: 'failed', code: 'socratic_host_failed' }; }
  if (!result || !STATUSES.has(result.status)) result = { status: 'failed', code: 'invalid_socratic_host_result' };
  await persist({ role: 'system', type: 'socratic_turn_result', content: '', turn_id: turnId, event_id: eventId, outcome: result, at: new Date().toISOString() });
  if (QUIET.has(result.status)) return { turns: 0, aborted: Boolean(signal?.aborted), status: result.status, architecture: true };
  if (!(await isCurrent())) return { turns: 0, aborted: Boolean(signal?.aborted), status: 'suppressed', architecture: true };

  const writes = Array.isArray(result.writes) ? result.writes : [];
  const verified = writes.some(w => w.status === 'verified' && w.readback !== undefined && Array.isArray(w.receipts) && w.receipts.length);
  const incomplete = writes.some(w => w.status !== 'verified');
  const pending = result.status === 'pending' || result.skillResults?.some(r => r.status === 'pending');
  const question = typeof result.question === 'string' ? result.question.trim() : '';
  const parts = [];
  if (verified) parts.push('I saved the confirmed details.');
  if (incomplete) parts.push('Some details are kept in this chat but are not saved to your story yet.');
  if (pending) parts.push('That step is still running. I’ll continue when it finishes.');
  if (result.status === 'reconciliation_required') parts.push('That step needs a status check before I can confirm it finished.');
  if (['failed', 'rejected', 'conflict', 'unsupported'].includes(result.status)) parts.push('I couldn’t complete that step. Your message is kept here.');
  if (question) parts.push(question);
  const reply = parts.join(' ') || 'I’ve noted that here.';
  await persist({ role: 'assistant', content: reply, turn_id: turnId, ...(notice ? { notice_key: notice.key } : {}), at: new Date().toISOString() });
  send('text', { delta: reply });
  return { turns: 1, aborted: Boolean(signal?.aborted), status: result.status, architecture: true };
}
