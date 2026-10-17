// Only trusted source parser IDs or source cue positions may bypass Laya.
// A score is a proposal. A source-attested boundary is not model confidence.
export function createEvidenceFirstContinuityJudge({
  verifiedCueIds, modelJudge,
} = {}) {
  if (!(verifiedCueIds instanceof Set) ||
      (modelJudge !== undefined && typeof modelJudge !== 'function'))
    throw Error('continuity_config_invalid');
  return async function judgeContinuity(args) {
    const { from, to } = args || {};
    const a = from?.cue_id, b = to?.cue_id;
    if (a && b && verifiedCueIds.has(a) && verifiedCueIds.has(b)) {
      const same = a === b && from.token_end === to.token_start;
      return Object.freeze({
        same_utterance: same,
        resolution_path: 'verified_source_cue',
        evidence: [same ? 'source_same_utterance_cue' : 'source_distinct_utterance_cue',
          'cue:' + a, 'cue:' + b],
      });
    }
    if (!modelJudge) return Object.freeze({
      same_utterance: null, resolution_path: 'unresolved_no_model',
      evidence: ['verified_cue_unavailable'],
    });
    const decision = await modelJudge(args);
    if (!decision || ![true, false, null].includes(decision.same_utterance))
      throw Error('continuity_model_decision_invalid');
    return Object.freeze({
      ...decision, resolution_path: 'model_proposal',
      evidence: [...(decision.evidence || []), 'unverified_source_cue'],
    });
  };
}

export function normalizeSpeakerCue(value) {
  if (typeof value !== 'string') return '';
  return value
    .replace(/(?:\s*\((?:V\.O\.|O\.S\.|PHONE|VOICE\s+OVER|OFF\s+SCREEN)\))*\s*$/gi, '')
    .replace(/[\p{P}\p{S}]/gu, ' ')
    .replace(/\s+/g, ' ').trim().toLocaleLowerCase('en');
}

// sourceCues is an indexed, verified record of exact source ranges produced
// by an authorized parser, not an LLM-extracted guess.
export function createEvidenceFirstSpeakerChooser({
  sourceCues, modelJudge,
} = {}) {
  if (!(sourceCues instanceof Map) ||
      (modelJudge !== undefined && typeof modelJudge !== 'function'))
    throw Error('speaker_config_invalid');
  return async function chooseSpeaker(args) {
    const { line, standingGraph } = args || {};
    if (!line || !Array.isArray(standingGraph?.characters))
      throw Error('speaker_inputs_invalid');
    const key = line.token_start + ':' + line.token_end;
    const cue = sourceCues.get(key);
    if (cue !== undefined) {
      if (typeof cue !== 'string' || !cue.trim())
        throw Error('source_cue_invalid');
      const name = normalizeSpeakerCue(cue);
      const matches = standingGraph.characters.filter(c => {
        const names = [c.label, ...(Array.isArray(c.aliases) ? c.aliases : [])];
        return names.some(n => normalizeSpeakerCue(n) === name);
      });
      if (matches.length !== 1) return Object.freeze({
        speaker_id: null,
        resolution_path: matches.length ? 'ambiguous_source_cue' : 'unlinked_source_cue',
        evidence: ['source_cue:' + cue, 'source_line_span:' + key],
      });
      const cid = matches[0].cid || matches[0].id;
      if (!cid) throw Error('speaker_cid_invalid');
      return Object.freeze({ speaker_id: cid, resolution_path: 'verified_source_cue',
        evidence: ['source_cue:' + cue, 'source_line_span:' + key] });
    }
    if (!modelJudge) return Object.freeze({
      speaker_id: null, resolution_path: 'unresolved_no_model',
      evidence: ['source_cue_missing'],
    });
    const proposal = await modelJudge(args);
    if (!proposal || typeof proposal !== 'object') throw Error('speaker_model_decision_invalid');
    return Object.freeze({ ...proposal, resolution_path: 'model_proposal',
      evidence: [...(proposal.evidence || []), 'source_cue_missing'] });
  };
}
