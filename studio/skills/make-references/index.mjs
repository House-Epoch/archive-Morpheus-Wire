// Skill: make-references (MEDIA_LOCKED §2). The orchestrating pipeline, run after suggest-states. Thin: it runs the steps in the locked order
// through the chat tools and adds no behaviour of its own:
//   1. CONFIRM STATES: the person's chosen states (states tool, confirm). Only chosen states are ever made.
//   2. DIFF, PRICE, APPROVAL: the wave tool, wave "references", request_approval. The service counts only what is missing or changed; the card it returns shows the price, and nothing is made before the person approves it.
// Generation, the basic checks, storing unmarked originals, dissection, linking run in Morpheus Wire after approval.
// The walk of the results is reviewReferences: the chat review tool reads the finished wave as one list, and records keep or redo.
import { PROJECT, NODE, WAVE_ID, DECISION, checkInput, checkList, checkDecisions, callTool, reviewArgs, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const MAKE_REFERENCES = {
  name: 'make-references',
  description: 'Makes the reference pictures for a project in one pass: the chosen states are confirmed, the missing or changed references are priced as one wave, and the person approves that wave once. Scope is all references, or the chosen nodes. Rejected pictures are redone alone afterwards.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      scope: { type: 'string', enum: ['all', 'chosen'], description: 'all: every reference the graph needs. chosen: only the nodes in nodes.' },
      nodes: { type: 'array', items: NODE, description: 'Node ids, for scope chosen. 1 to 200, unique.' },
      exclude: { type: 'array', items: { type: 'string', maxLength: 100 }, description: 'Item keys to leave out of the wave. Only with scope chosen.' },
      confirmed_states: { type: 'array', items: { type: 'string', maxLength: 100 }, description: 'State ids the person chose in suggest-states. Confirmed first.' },
    },
    required: ['project_id', 'scope'],
    additionalProperties: false,
  },
  output: '{ steps: [the states confirm result, when there were confirmed states], wave: the approval card, which shows the price }. Nothing is generated before the person approves it.',
};

/**
 * Runs the pipeline steps for the project. `ctx` is the chat context; `run` is the tool runner (a test seam). Throws invalid_request on bad
 * input (scope chosen without nodes, nodes with scope all, exclude without scope chosen), or the failing tool's own error code.
 */
export async function makeReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(MAKE_REFERENCES.input_schema, input);
  if (a.scope === 'chosen') checkList('nodes', a.nodes, { max: 200 });
  else if (a.nodes !== undefined || a.exclude !== undefined) throw Object.assign(new Error('invalid_request'), { code: 'invalid_request', details: { errors: ['nodes and exclude need scope chosen'] } });
  if (a.confirmed_states) checkList('confirmed_states', a.confirmed_states, { min: 1, max: 50 });
  const steps = [];
  if (a.confirmed_states) {
    steps.push({ tool: 'states', action: 'confirm', result: await callTool(ctx, 'states', { project_id: a.project_id, action: 'confirm', states: a.confirmed_states }, run) });
  }
  const wave = await callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.scope === 'chosen' ? a.nodes : undefined, exclude: a.exclude }), run);
  return { steps, wave };
}

/** What the chat agent is told about the walk of a finished references wave. */
export const REVIEW_REFERENCES = {
  name: 'make-references-review',
  description: 'Walks a finished references wave: results reads every picture as one list with one total; submit records keep or redo for each item. Only the redone pictures are made again, as one wave the person approves. REVIEW ASSIST: review each item against the time point\'s verbatim text, sheets and states, style reference, continuity and final_prompt; tell the person per item what matches and what contradicts and propose keep or redo with a note; advisory, the person decides, never auto-keep or spend on your own.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: PROJECT,
      wave_id: WAVE_ID,
      action: { type: 'string', enum: ['results', 'submit'], description: 'results: the list and the total. submit: keep or redo for each item.' },
      decisions: { type: 'array', items: DECISION, maxItems: 500, description: 'For submit: one keep or redo per item of the list, each item once.' },
    },
    required: ['project_id', 'wave_id', 'action'],
    additionalProperties: false,
  },
  output: 'results: the wave as the review tool returns it (one list, one total). submit: the decided count, and when anything was redone, the approval card of the redo wave.',
};

/**
 * Reads or records the review of a finished references wave through the chat review tool. `ctx` is the chat context; `run` is the tool
 * runner (a test seam). Throws invalid_request on bad input (decisions with results, submit without decisions, a repeated item), or the
 * review tool's own error code.
 */
export async function reviewReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_REFERENCES.input_schema, input);
  if (a.action === 'submit') checkDecisions(a.decisions);
  else if (a.decisions !== undefined) throw Object.assign(new Error('invalid_request'), { code: 'invalid_request', details: { errors: ['decisions need action submit'] } });
  return callTool(ctx, 'review', reviewArgs(a), run);
}
