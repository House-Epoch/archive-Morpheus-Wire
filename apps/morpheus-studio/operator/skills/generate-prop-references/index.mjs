// Skill: generate-prop-references (MEDIA_LOCKED §5). LOWEST PRIORITY: cheap and fast, built last. Thin: maps the chosen props onto the chat
// wave tool, wave "references", as request_approval (it runs at once; its cost is cost_info, information only). The base is text only (Nano Banana 2.1, preset prop prompt, prop slice,
// style line). The state grid is one edit of that base (Nano Banana 2.1, one credit); the program cuts equal cells.
import { PROJECT, NODE, checkInput, checkList, callTool, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const PROP_REFERENCES = {
  name: 'generate-prop-references',
  description: 'Makes the reference pictures of the chosen props: one isolated 1:1 base picture from text, and for props with states one state grid cut into equal cells. It runs at once; its cost comes back as cost_info (information only).',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      props: { type: 'array', items: NODE, description: 'Prop node ids, 1 to 50, unique.' },
    },
    required: ['project_id', 'props'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool: { wave_id, workspace_id, wave: "references", state, estimate_credits, items, approve? }. Its cost comes back as cost_info (information only).',
};

/**
 * Runs the prop references step for the chosen props. `ctx` is the chat context; `run` is the tool runner (a test seam).
 * Throws invalid_request on bad input, or the wave tool's own error code.
 */
export async function generatePropReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(PROP_REFERENCES.input_schema, input);
  checkList('props', a.props, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.props }), run);
}
