import { exposurePoints, reconciliationWindows } from './clock.js';
import { LEVELS, validateObservation, validateCandidate } from './contracts.js';
import { classifyKind } from './taxonomy.js';

// The original Electron Laya engine separates candidate extraction from
// decision heads. This Cloud scaffold must do the same:
//   extractCandidates: proposes source-attested labels (NOT Laya).
//   scoreCandidates: typed probabilities for those proposals (Laya or mock).
//   reconcile: proposes operations against the standing graph (NOT a writer).
//
// This intentionally does NOT commit canonical graph mutations. A future
// versioned MCP writer validates all proposals before anything becomes canon.
export async function planIngestion(source, {
  extractCandidates, scoreCandidates, reconcile, standingGraph = {}, signal,
} = {}) {
  if (typeof extractCandidates !== 'function' ||
      typeof scoreCandidates !== 'function' ||
      typeof reconcile !== 'function') throw Error('adapter_required');
  const points = exposurePoints(source);
  const observations = [];
  for (const point of points) {
    if (signal?.aborted) throw signal.reason || Error('aborted');
    // Distinct level heads examine the SAME immutable Time coordinate.
    const outputs = await Promise.all(LEVELS.map(async level => {
      const raw = await extractCandidates({ level, point, standingGraph, signal });
      if (!Array.isArray(raw)) throw Error('invalid_extractor_output');
      const candidates = raw.map(value => {
        if (value.level !== level) throw Error('specialist_level_mismatch');
        return validateObservation(value, point);
      });
      const scores = await scoreCandidates({ level, point, candidates, standingGraph, signal });
      if (!Array.isArray(scores) || scores.length !== candidates.length) throw Error('laya_scores_mismatch');
      return candidates.map((candidate, i) => {
        const probability = scores[i];
        if (typeof probability !== 'number' || !Number.isFinite(probability) ||
            probability < 0 || probability > 1) throw Error('laya_probability_invalid');
        return Object.freeze({ ...candidate, classification: classifyKind(level, candidate.kind),
          decision_probability: probability, status: 'unreviewed_candidate' });
      });
    }));
    for (const output of outputs) observations.push(...output);
  }

  const candidates = [];
  for (const window of reconciliationWindows(points)) {
    const ids = new Set(window.points.map(x => x.id));
    const proposals = await reconcile({
      standingGraph, window,
      observations: observations.filter(x => ids.has(x.point_id)), signal,
    });
    if (!Array.isArray(proposals)) throw Error('invalid_reconciler_output');
    for (const value of proposals) candidates.push(validateCandidate(value));
  }
  return Object.freeze({
    source: { id: source.sourceId, revision: source.revision },
    points, observations, candidates, status: 'proposals_only',
  });
}
