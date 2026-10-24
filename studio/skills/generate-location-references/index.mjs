// Skill: generate-location-references (MEDIA_LOCKED §4). Thin: maps the chosen location nodes onto the chat wave tool, wave "references",
// as estimate or request_approval. Step 1 (dollhouse, Seedream 5 Flash, text only), step 2 (perspective = icon, Nano Banana 2.1) and step 3
// (final top-down, Nano Banana 2.1) are run by Morpheus Wire's route with the verbatim prompts. No drift check here (Nik, 2026-10-24).
import { PROJECT, NODE, STEP, checkInput, checkList, callTool, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const LOCATION_REFERENCES = {
  name: 'generate-location-references',
  description: 'Makes the reference pictures of the chosen locations: a top-down dollhouse (16:9), a perspective icon (1:1) and a final top-down (16:9), each from the location and everything it contains. Sub-locations get their own perspective and no top-down of their own. Step estimate prices it; step request asks the person to approve.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      locations: { type: 'array', items: NODE, description: 'Location node ids, 1 to 50, unique. A sub-location id is allowed.' },
      step: STEP,
    },
    required: ['project_id', 'locations'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool: { wave_id, workspace_id, wave: "references", state, estimate_credits, items, approve? }. estimate writes nothing; request_approval returns the card the person approves.',
};

/**
 * Runs the location references step for the chosen locations. `ctx` is the chat context; `run` is the tool runner (a test seam).
 * Throws invalid_request on bad input, or the wave tool's own error code.
 */
export async function generateLocationReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(LOCATION_REFERENCES.input_schema, input);
  checkList('locations', a.locations, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', step: a.step ?? 'estimate', nodes: a.locations }), run);
}
