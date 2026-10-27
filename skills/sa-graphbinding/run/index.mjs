// sa-graphbinding execution: Graph Binding alone (Stage 2 of the pregraph engine: the name merge pre-binding, Round 1
// identities / places / time of day / mentions, Round 2 owners), behind story_atom_graphbinding_start.
// The engine code is shared in pregraph/skill/ (binding.mjs, mentions.mjs, names.mjs, merge-rules.mjs, places.mjs,
// slice-tool.mjs, context-block.mjs, prompts binding_*.md).
import { CONFIG, callModel } from '../../../pregraph/pregraph.mjs';
import { BINDING_STEPS } from '../../../pregraph/skill/binding.mjs';
import { startEngineRun } from '../../../service/sa/pregraph_runs.mjs';

export async function startGraphBindingRun(store, user, project_id, { config = CONFIG } = {}) {
  return startEngineRun(store, user, project_id, { config, kind: 'graphbinding_build', steps: BINDING_STEPS,
    work: async ({ client, report }) => {
      const { runBinding } = await import('../../../pregraph/skill/binding.mjs');
      report({ type: 'stage2_mode', mode: 'binding' });
      const out = await runBinding({ client, project: project_id, ask: config.callModel ?? callModel, config, report });
      report({ type: 'stage2_mode_done', mode: 'binding' });
      return { binding_done: true, mvg_ms: out?.mvg_ms ?? null };
    } });
}
