// Conservative *proposals* for dialogue continuity. Time points are immutable
// source-exposure coordinates, not fictional time. Similar words are NOT a
// reason to join two utterances. This does not author dialogue or infer speakers.
const DELIVERY = new Set(['spoken', 'written', 'thought', 'reported', 'unknown']);

function fragmentKey(fragment, i) {
  // Provisional identifier only: never use this as a canonical dialogue CID.
  return fragment.fragment_id || [
    fragment.source_id, fragment.source_revision, fragment.point_id,
    fragment.token_start, fragment.token_end, i,
  ].join(':');
}

export function proposeDialogueContinuations(observations, points) {
  if (!Array.isArray(observations) || !Array.isArray(points)) throw Error('dialogue_input_invalid');
  const pointById = new Map(points.map(p => [p.id, p]));
  if (pointById.size !== points.length) throw Error('dialogue_time_duplicate');
  const fragments = observations.filter(o => o?.level === 6 && o.kind === 'dialogue');
  const checked = fragments.map((o, index) => {
    const p = pointById.get(o.point_id);
    const delivery = o.delivery || 'unknown';
    if (!p || !DELIVERY.has(delivery) || typeof o.label !== 'string' || !o.label ||
        o.source_id !== p.source_id || o.source_revision !== p.source_revision ||
        !Number.isInteger(o.token_start) || !Number.isInteger(o.token_end) ||
        o.token_start < p.token_start || o.token_end > p.token_end ||
        o.token_end <= o.token_start) throw Error('dialogue_fragment_invalid');
    return { ...o, delivery, point: p, fragment_key: fragmentKey(o, index) };
  }).sort((a, b) => a.token_start - b.token_start || a.token_end - b.token_end);
  const proposals = [];
  for (let i = 1; i < checked.length; i++) {
    const previous = checked[i - 1], current = checked[i];
    // Chronological proximity is a necessary gate, not sufficient proof.
    if (previous.source_id !== current.source_id ||
        previous.source_revision !== current.source_revision) continue;
    const gap = current.point.ordinal - previous.point.ordinal;
    if (gap < 0 || gap > 1) continue;
    if (previous.token_end !== current.token_start) continue;
    // A point may contain multiple separate utterances. Only a matching
    // explicit cue can link fragments inside the *same* 15-token point.
    if (gap === 0 && !(previous.cue_id && previous.cue_id === current.cue_id)) continue;
    if ((previous.cue_id && current.cue_id && previous.cue_id !== current.cue_id) ||
        previous.ends_utterance === true || current.starts_utterance === true ||
        (previous.speaker && current.speaker && previous.speaker !== current.speaker) ||
        (previous.delivery !== 'unknown' && current.delivery !== 'unknown' &&
          previous.delivery !== current.delivery)) continue;
    proposals.push(Object.freeze({
      op: 'needs_review', reason: 'possible_dialogue_continuation',
      from_fragment: previous.fragment_key,
      to_fragment: current.fragment_key,
      evidence: [previous.point_id, current.point_id],
      source_id: previous.source_id,
      source_revision: previous.source_revision,
      source_token_spans: [[previous.token_start, previous.token_end],
                           [current.token_start, current.token_end]],
      temporal_gap: gap,
      confidence_status: 'unresolved',
      // Do not assemble text. The LLM validates source line boundaries first.
    }));
  }
  return Object.freeze(proposals);
}
