// Skill: generate-location-references (MEDIA_LOCKED §4). Thin: maps the chosen location nodes onto the chat wave tool, wave "references",
// as request_approval (it runs at once; its cost is cost_info, information only). Step 1 (dollhouse, Nano Banana 2.1, text only), step 2 (perspective = icon, Nano Banana 2.1) and step 3
// (final top-down, Nano Banana 2.1) are run by Morpheus Wire's route with the verbatim prompts. No drift check here (Nik, 2026-10-24).
import { PROJECT, NODE, MEDIA, GROUNDING_NOTE, checkInput, checkList, callTool, waveArgs, linkGrounding, invalid } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const LOCATION_REFERENCES = {
  name: 'generate-location-references',
  description: 'Makes the reference pictures of the chosen locations: a top-down dollhouse (16:9), a perspective icon (1:1) and a final top-down (16:9), each from the location and everything it contains. Sub-locations get their own perspective and no top-down of their own. It runs at once; its cost comes back as cost_info (information only).',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      locations: { type: 'array', items: NODE, description: 'Location node ids, 1 to 50, unique. A sub-location id is allowed.' },
      grounding: {
        type: 'array',
        description: 'Optional. Per location: { node, top_down?, left?, right? }, media ids of grounding pictures drawn in as step 1 references. Each node must be one of locations. ' + GROUNDING_NOTE,
        items: { type: 'object', properties: { node: NODE, top_down: MEDIA, left: MEDIA, right: MEDIA }, required: ['node'], additionalProperties: false },
      },
    },
    required: ['project_id', 'locations'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool: { wave_id, workspace_id, wave: "references", state, estimate_credits, items, approve? }. Its cost comes back as cost_info (information only).',
};

/**
 * Runs the location references step for the chosen locations. `ctx` is the chat context; `run` is the tool runner (a test seam).
 * Throws invalid_request on bad input, or the wave tool's own error code.
 */
export async function generateLocationReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(LOCATION_REFERENCES.input_schema, input);
  checkList('locations', a.locations, { max: 50 });
  const slots = { top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' };
  const items = [];
  for (const g of a.grounding ?? []) {
    if (!a.locations.includes(g.node)) throw invalid({ errors: [`grounding: ${g.node} is not in locations`] });
    for (const [k, slot] of Object.entries(slots)) if (g[k]) items.push({ node: g.node, slot, media_id: g[k] });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.locations }), run);
}
