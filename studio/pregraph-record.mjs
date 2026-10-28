/**
 * What a pregraph run keeps for its owner: the newest events (capped) and, apart from the cap, the distinct keys the run has
 * produced with the first and last event position each came at. The card's ticker reads the keys, so its steps survive the
 * event cap and a reload. The keys-to-steps mapping lives in src/studio/build-ticker.ts, not here.
 */
const EVENT_CAP = 60;

/**
 * The key an event is remembered under: its type, 'progress:<stage>' for a progress event, 'binding_write:<round>' and
 * 'binding_loop:<loop>' for those two (the same rule as keyOf in build-ticker.ts).
 */
export function seenKey(e) {
  const type = typeof e?.type === 'string' ? e.type : '';
  if (!type) return '';
  if (type === 'progress') return `progress:${typeof e.stage === 'string' ? e.stage : ''}`;
  if (type === 'binding_write') return `binding_write:${String(e.round ?? '')}`;
  if (type === 'binding_loop') return `binding_loop:${String(e.loop ?? '')}`;
  if (type === 'build_job') {
    const s = typeof e.stage === 'string' ? e.stage : typeof e.job === 'string' ? e.job : '';
    return s ? `build_job:${s}` : 'build_job';
  }
  return type;
}

/** Records one event on a run's state: the capped event list, the event count, the mvg flag and the seen keys. */
export function recordEvent(state, e) {
  if (e?.type === 'mvg') state.mvg = true;
  state.eventCount = (state.eventCount ?? 0) + 1;
  state.seen ??= {};
  const key = seenKey(e);
  if (key) state.seen[key] = { first: state.seen[key]?.first ?? state.eventCount, last: state.eventCount };
  state.events.push({ at: new Date().toISOString(), ...e });
  if (state.events.length > EVENT_CAP) state.events.shift();
}

/** The seen keys as the run view sends them: a list of { key, first, last }. */
export function seenList(seen) {
  return Object.entries(seen ?? {}).map(([key, p]) => ({ key, first: p.first, last: p.last }));
}
