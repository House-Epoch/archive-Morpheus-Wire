import { exposurePoints, reconciliationWindows } from './clock.js';
import { LEVELS, validateObservation, validateCandidate } from './contracts.js';

// Caller supplies a read-only standing graph snapshot and a decision adapter.
// The adapter may be mocked in tests or implemented by a hosted provider later.
// No network, database writes, or Graph mutation occurs in this module.
export async function planIngestion(source, { specialist, reconcile, standingGraph = {}, signal } = {}) {
  if (typeof specialist !== 'function' || typeof reconcile !== 'function') throw Error('adapter_required');
  const points = exposurePoints(source);
  const observations = [];
  for (const point of points) {
    if (signal?.aborted) throw signal.reason || Error('aborted');
    const outputs = await Promise.all(LEVELS.map(level => specialist({ level, point, standingGraph, signal })));
    for (const [index, batch] of outputs.entries()) {
      if (!Array.isArray(batch)) throw Error('invalid_specialist_output');
      for (const value of batch) {
        if (value.level !== LEVELS[index]) throw Error('specialist_level_mismatch');
        observations.push(validateObservation(value, point));
      }
    }
  }
  const candidates = [];
  for (const window of reconciliationWindows(points)) {
    const ids = new Set(window.points.map(x => x.id));
    const batch = await reconcile({
      standingGraph, window,
      observations: observations.filter(x => ids.has(x.point_id)), signal,
    });
    if (!Array.isArray(batch)) throw Error('invalid_reconciler_output');
    for (const value of batch) candidates.push(validateCandidate(value));
  }
  return Object.freeze({ source: { id: source.sourceId, revision: source.revision }, points, observations, candidates, status: 'proposals_only' });
}
