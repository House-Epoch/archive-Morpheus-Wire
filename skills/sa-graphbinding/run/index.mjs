// sa-graphbinding execution: PLAN-010 Stage 2 on main's pregraph/skill/binding.mjs, behind story_atom_graphbinding_start.
//   inverted_collision_binding - characters and locations in bounded parallel collision buckets (buildCollisionBuckets)
//   parallel_2_wave_micro      - surviving locations in two parallel micro-call waves (runTwoWaveLocations), Planetary Guard
// runBinding runs both steps with main's CONFIG (effort low, one pass, noCodeMerges by default). Nothing is copied or re-run
// here: the per-step stats are the ones runBinding already returns (round1.characters.stats, round1.locations.stats).
// story_atom_pregraph_start runs time_graph and then this same execution (runPregraph -> runBinding), with the same stats.
import { CONFIG, callModel, allowedModels } from '../../../pregraph/pregraph.mjs';
import { createGovernor } from '../../../pregraph/governor.mjs';
import { BINDING_STEPS } from '../../../pregraph/skill/binding.mjs';
import { startEngineRun } from '../../../service/sa/pregraph_runs.mjs';

/** The per-step stats of one Binding run, from runBinding's round 1 answer. */
export function bindingStepStats(round1) {
  const characters = round1?.characters?.stats ?? null, locations = round1?.locations?.stats ?? null;
  return {
    inverted_collision_binding: {
      characters: characters?.step === 'parallel_2_wave_micro'
        ? { ...characters, step: 'inverted_collision_binding', chunks: characters.collision_chunks }
        : characters,
      locations_collision_chunks: locations?.collision_chunks ?? locations?.chunks ?? null,
    },
    parallel_2_wave_micro: locations?.step === 'parallel_2_wave_micro' ? locations : null,
    parallel_2_wave_micro_characters: characters?.step === 'parallel_2_wave_micro' ? characters : null,
  };
}

export async function startGraphBindingRun(store, user, project_id, { config = CONFIG } = {}) {
  return startEngineRun(store, user, project_id, { config, kind: 'graphbinding_build', steps: BINDING_STEPS,
    work: async ({ client, report, config: runConfig }) => {
      const { runBinding } = await import('../../../pregraph/skill/binding.mjs');
      // Incident 2026-10-29: Binding alone shares one build governor (in-flight cap, call budget, retry policy) like
      // runPregraph; a 401/403, an empty quota or a spent budget ends the run blocked, never as a finished graph.
      const governor = runConfig.governor ?? createGovernor({ maxInFlight: runConfig.maxInFlight, budget: runConfig.callBudget, models: allowedModels(runConfig),
        ...(runConfig.providerTaskLedger ? { maxRetries: 0 } : {}),
        onRetry: e => report({ type: 'model_retry', ...e }) });
      report({ type: 'stage2_mode', mode: 'binding' });
      let out;
      try { out = await runBinding({ client, project: project_id, ask: runConfig.callModel ?? callModel, config: { ...runConfig, governor }, report }); }
      catch (e) { if (!(e?.buildAbort && governor.aborted)) throw e; }
      if (governor.aborted) {
        const r = governor.reason, calls = governor.stats();
        report({ type: 'blocked', abort: r.code, reason: r.message, calls });
        return { done: false, blocked: true, abort: r.code, reason: r.message, calls, step_sequence: [...BINDING_STEPS] };
      }
      const provider_task_failures = await runConfig.providerTaskLedger?.failures?.() ?? [];
      if (provider_task_failures.length) {
        report({ type: 'binding_blocked', provider_task_failures });
        return { done: false, binding_done: false, blocked: true, stage: 'binding_retry_required', provider_task_failures,
          step_sequence: [...BINDING_STEPS], step_stats: bindingStepStats(out?.round1) };
      }
      report({ type: 'stage2_mode_done', mode: 'binding' });
      return { binding_done: true, step_sequence: [...BINDING_STEPS], step_stats: bindingStepStats(out?.round1), mvg_ms: out?.mvg_ms ?? null };
    } });
}
