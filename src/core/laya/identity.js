// First-pass identity comparison only. No canonical merge is performed here.
// Standing entities and incoming observations share a project, level and kind.
// All evaluated pairs are retained for agent/graph review, even low scores.
export async function compareIdentityCandidates({
  projectId, standingEntities = [], incomingEntities = [], scorePairs,
  batchSize = 8, signal,
} = {}) {
  if (!projectId || typeof scorePairs !== 'function' ||
      !Array.isArray(standingEntities) || !Array.isArray(incomingEntities) ||
      !Number.isSafeInteger(batchSize) || batchSize < 1 || batchSize > 20) {
    throw Error('identity_comparison_invalid');
  }
  const all = [...standingEntities, ...incomingEntities];
  const seen = new Set();
  for (const entity of all) {
    if (!entity || entity.project_id !== projectId ||
        !Number.isInteger(entity.level) || entity.level < 2 || entity.level > 6 ||
        typeof entity.kind !== 'string' || !entity.kind ||
        typeof entity.cid !== 'string' || !entity.cid ||
        typeof entity.label !== 'string' || !entity.label ||
        !Array.isArray(entity.evidence) || !entity.evidence.length ||
        entity.evidence.some(e => typeof e !== 'string' || !e)) {
      throw Error('identity_entity_invalid');
    }
    if (seen.has(entity.cid)) throw Error('identity_duplicate_candidate');
    seen.add(entity.cid);
  }
  const pairs = [];
  // Only compare against at least one incoming observation. Existing-only
  // pairs are untouched: their canon may have been explicitly corrected.
  for (let i = standingEntities.length; i < all.length; i++) {
    for (let j = 0; j < i; j++) {
      const a = all[j], b = all[i];
      if (a.level !== b.level || a.kind !== b.kind) continue;
      pairs.push(Object.freeze({ from_cid: a.cid, to_cid: b.cid,
        level: a.level, kind: a.kind, from_name: a.label,
        to_name: b.label, evidence: [...new Set([...a.evidence, ...b.evidence])] }));
    }
  }
  const comparisons = [];
  for (let i = 0; i < pairs.length; i += batchSize) {
    if (signal?.aborted) throw signal.reason || Error('aborted');
    const batch = pairs.slice(i, i + batchSize);
    const scores = await scorePairs({ projectId, pairs: batch, signal });
    if (!Array.isArray(scores) || scores.length !== batch.length) throw Error('identity_scores_mismatch');
    for (let j = 0; j < batch.length; j++) {
      const score = scores[j];
      if (typeof score !== 'number' || !Number.isFinite(score) || score < 0 || score > 1) throw Error('identity_score_invalid');
      comparisons.push(Object.freeze({
        op: 'needs_review', reason: 'same_entity_comparison',
        ...batch[j], probability: score, status: 'unreviewed_candidate',
      }));
    }
  }
  return Object.freeze({ project_id: projectId, comparisons, status: 'proposals_only' });
}
