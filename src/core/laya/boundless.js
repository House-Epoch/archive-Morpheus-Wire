// Experimental, server-side ONLY. Laya answers typed questions about supplied
// candidates. It does not extract names or author Story Atom graph nodes.
// Boundless System One contract: POST /v1/systemone {model,state,questions}.
export const LAYA_MODEL = 'convaiinnovations/laya';
export const LAYA_ENDPOINT = 'https://api.inference.boundless.network/v1/systemone';

export function createBoundlessClient({
  apiKey,
  fetchImpl = globalThis.fetch,
  endpoint = LAYA_ENDPOINT,
  timeoutMs = 8000,
} = {}) {
  if (typeof apiKey !== 'string' || !apiKey.trim()) throw Error('boundless_key_missing');
  if (typeof fetchImpl !== 'function' || !Number.isSafeInteger(timeoutMs) || timeoutMs < 1) throw Error('boundless_config_invalid');
  if (endpoint !== LAYA_ENDPOINT) throw Error('boundless_endpoint_untrusted');
  return Object.freeze({
    async decide({ state, questions, signal } = {}) {
      if (!questions || typeof questions !== 'object' || Array.isArray(questions) || !Object.keys(questions).length) {
        throw Error('laya_questions_required');
      }
      for (const q of Object.values(questions)) {
        if (!q || !['noul', 'choice', 'score'].includes(q.type) || typeof q.instructions !== 'string' || !q.instructions.trim()) throw Error('laya_question_invalid');
        if (q.type === 'choice' && (!q.criteria || Array.isArray(q.criteria))) throw Error('laya_criteria_missing');
        if (q.type === 'score' && !Array.isArray(q.criteria)) throw Error('laya_criteria_missing');
      }
      const timeout = AbortSignal.timeout(timeoutMs);
      const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
      // Never include the API key in receipts, logs, candidate nodes or errors.
      const response = await fetchImpl(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + apiKey },
        body: JSON.stringify({ model: LAYA_MODEL, state, questions }),
        signal: combined,
      });
      if (!response.ok) throw Error('boundless_http_' + response.status);
      const body = await response.json();
      if (!body?.answers || typeof body.answers !== 'object') throw Error('laya_answers_invalid');
      return body.answers;
    },
  });
}

// A preceding recognizer supplies possible facts from this precise source slice.
// Laya merely evaluates those options with "noul" probabilities. Neither step
// promotes a candidate to canon, and no threshold is silently assumed.
export function createCandidateScorer(client, { maxCandidatesPerCall = 8 } = {}) {
  if (typeof client?.decide !== 'function' || !Number.isSafeInteger(maxCandidatesPerCall) ||
      maxCandidatesPerCall < 1 || maxCandidatesPerCall > 20) throw Error('laya_scorer_config_invalid');
  return async function scoreCandidates({ level, point, candidates, signal }) {
    if (!Array.isArray(candidates)) throw Error('laya_candidates_invalid');
    const scores = [];
    // Bounded provider batches, NOT a cap on how many candidates survive.
    // Preserve their original order and report every probability to the agent.
    for (let from = 0; from < candidates.length; from += maxCandidatesPerCall) {
      if (signal?.aborted) throw signal.reason || Error('aborted');
      const batch = candidates.slice(from, from + maxCandidatesPerCall);
      const state = {
        excerpt: point.excerpt,
        level,
        candidates: batch.map((c, index) => ({ id: 'c' + index, kind: c.kind, name: c.label })),
      };
      const questions = Object.fromEntries(batch.map((c, index) => [
        'c' + index,
        { type: 'noul', instructions: 'Does the supplied source excerpt support a Level ' + level +
          ' observation of kind "' + c.kind + '" labeled "' + c.label + '"?' },
      ]));
      const answers = await client.decide({ state, questions, signal });
      for (let index = 0; index < batch.length; index++) {
        const probability = answers['c' + index]?.noul;
        if (typeof probability !== 'number' || !Number.isFinite(probability) ||
            probability < 0 || probability > 1) throw Error('laya_probability_invalid');
        scores.push(probability);
      }
    }
    return scores;
  };
}
