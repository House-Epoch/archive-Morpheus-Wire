// Skill: generate-cast-references (MEDIA_LOCKED §3). Thin: maps the chosen cast nodes onto the chat wave tool, wave "references", as
// estimate (price, writes nothing) or request_approval (the person's approval card). The sheet is made by Morpheus Wire's route:
// the locked cast template (Figma 168:2247, static asset), the style reference image from the L6 expression node, the cast fields
// and the verbatim preset prompt. No prompt, route or pixel is built here.
import { PROJECT, NODE, STEP, checkInput, checkList, callTool, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const CAST_REFERENCES = {
  name: 'generate-cast-references',
  description: 'Makes the base reference sheet of each chosen cast member, cell by cell: seven single pictures (front, back, portrait, eyes, both profiles, back of head) placed into the cast guide and cut into exact pieces; the portrait is the thumbnail. Step estimate prices it; step request asks the person to approve it.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      cast: { type: 'array', items: NODE, description: 'Cast node ids, 1 to 50, unique.' },
      step: STEP,
    },
    required: ['project_id', 'cast'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool: { wave_id, workspace_id, wave: "references", state, estimate_credits, items, approve? }. estimate writes nothing; request_approval returns the card the person approves.',
};

/**
 * Runs the cast references step for the chosen cast. `ctx` is the chat context (the same one the chat tools get); `run` is the tool
 * runner (runTool by default; a test seam). Throws invalid_request on bad input, or the wave tool's own error code.
 */
export async function generateCastReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(CAST_REFERENCES.input_schema, input);
  checkList('cast', a.cast, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', step: a.step ?? 'estimate', nodes: a.cast }), run);
}
