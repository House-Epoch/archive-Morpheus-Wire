// sa-graphbinding execution: PLAN-010 Stage 2 on main's pregraph/skill/binding.mjs, behind story_atom_graphbinding_start.
//   inverted_collision_binding - characters and locations in bounded parallel collision buckets (buildCollisionBuckets)
//   parallel_2_wave_micro      - surviving locations in two parallel micro-call waves (runTwoWaveLocations), Planetary Guard
// runBinding runs both steps with main's CONFIG (effort low, one pass, noCodeMerges by default). Nothing is copied or re-run
// here: the per-step stats are the ones runBinding already returns (round1.characters.stats, round1.locations.stats).
// story_atom_pregraph_start runs time_graph and then this same execution (runPregraph -> runBinding), with the same stats.
import { CONFIG, callModel } from '../../../pregraph/pregraph.mjs';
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
    work: async ({ client, report }) => {
      const { runBinding } = await import('../../../pregraph/skill/binding.mjs');
      report({ type: 'stage2_mode', mode: 'binding' });
      const out = await runBinding({ client, project: project_id, ask: config.callModel ?? callModel, config, report });
      report({ type: 'stage2_mode_done', mode: 'binding' });
      return { binding_done: true, step_sequence: [...BINDING_STEPS], step_stats: bindingStepStats(out?.round1), mvg_ms: out?.mvg_ms ?? null };
    } });
}
