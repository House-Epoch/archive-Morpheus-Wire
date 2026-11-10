// Skill: generate-cast-references (MEDIA_LOCKED §3). Thin: maps the chosen cast nodes onto the chat wave tool, wave "references", as
// request_approval (the wave runs at once; its cost comes back as cost_info, information only). The sheet is made by Morpheus Wire's route:
// the locked cast template (Figma 168:2247, static asset), the style reference image from the L6 expression node, the cast fields
// and the verbatim preset prompt. No prompt, route or pixel is built here.
import { PROJECT, NODE, checkInput, checkList, callTool, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const CAST_REFERENCES = {
  name: 'generate-cast-references',
  description: 'Makes the base reference sheet of each chosen cast member, cell by cell: seven single pictures (front, back, portrait, eyes, both profiles, back of head) placed into the cast guide and cut into exact pieces; the portrait is the thumbnail. It runs at once; its cost comes back as cost_info (information only).',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      cast: { type: 'array', items: NODE, description: 'Cast node ids, 1 to 50, unique.' },
    },
    required: ['project_id', 'cast'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool: { wave_id, workspace_id, wave: "references", state, estimate_credits, items, approve? }. Its cost comes back as cost_info (information only).',
};

/**
 * Runs the cast references step for the chosen cast. `ctx` is the chat context (the same one the chat tools get); `run` is the tool
 * runner (runTool by default; a test seam). Throws invalid_request on bad input, or the wave tool's own error code.
 */
export async function generateCastReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(CAST_REFERENCES.input_schema, input);
  checkList('cast', a.cast, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.cast }), run);
}
