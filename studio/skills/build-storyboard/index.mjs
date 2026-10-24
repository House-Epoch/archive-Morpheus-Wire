// Skill: build-storyboard (MEDIA_LOCKED §7). The director board is INTERNAL ONLY: it is composed by Morpheus Wire, is never shown, previewed,
// linked or downloadable, and never named to the person. The person sees storyboard FRAMES (one time point = one frame = 5 s). This entry
// maps the chosen time points onto the chat wave tool, wave "storyboards": estimate (frames x price) or request_approval (the frames card).
// The one-shot six-frame edit (Nano Banana 2.1) and the internal composition run in Morpheus Wire after approval.
// The person's review of the frames is reviewStoryboard: results reads the frames as one list, submit keeps or redoes each frame, and
// approve_storyboard records the approval once every frame is kept (it spends nothing).
import { STEP, TIME_POINT, WAVE_ID, DECISION, NODE, checkInput, checkList, checkDecisions, callTool, reviewArgs, waveArgs } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const BUILD_STORYBOARD = {
  name: 'build-storyboard',
  description: 'Prepares the storyboard frames for up to six consecutive time points (one frame each, 5 seconds each, so a clip of at most 30 seconds). Step estimate shows the frames and the price; step request asks the person to approve the frames. Speaks of frames only.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      time_points: { type: 'array', items: TIME_POINT, description: 'Time point ids, 1 to 6, in story order, one frame each.' },
      step: STEP,
    },
    required: ['project_id', 'time_points'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool, for wave "storyboards": { wave_id, workspace_id, wave, state, estimate_credits, items, approve? }. Items are storyboard frames. estimate writes nothing; request_approval returns the card the person approves.',
};

/**
 * Runs the storyboard step for the chosen time points. `ctx` is the chat context; `run` is the tool runner (a test seam).
 * Throws invalid_request on bad input (more than six frames, repeats, an unknown shape), or the wave tool's own error code.
 */
export async function buildStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(BUILD_STORYBOARD.input_schema, input);
  checkList('time_points', a.time_points, { min: 1, max: 6 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'storyboards', step: a.step ?? 'estimate', nodes: a.time_points }), run);
}

/** What the chat agent is told about reviewing the storyboard frames. */
export const REVIEW_STORYBOARD = {
  name: 'build-storyboard-review',
  description: 'Reviews the storyboard frames: results reads the frames of one wave as one list; submit keeps or redoes each frame, and only rejected frames are redone; approve_storyboard approves the storyboard once every frame is kept. Video and final output come after that approval.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      action: { type: 'string', enum: ['results', 'submit', 'approve_storyboard'], description: 'results and submit take wave_id; approve_storyboard takes workspace_id and storyboard.' },
      wave_id: WAVE_ID,
      decisions: { type: 'array', items: DECISION, maxItems: 500, description: 'For submit: one keep or redo per frame of the list, each frame once.' },
      workspace_id: { type: 'string', pattern: '^[a-z][a-z0-9]*(_[a-z0-9]+)*$', maxLength: 160, description: 'The workspace of the storyboard, for approve_storyboard.' },
      storyboard: { ...NODE, description: 'The storyboard node, for approve_storyboard.' },
    },
    required: ['project_id', 'action'],
    additionalProperties: false,
  },
  output: 'results: the frames as the review tool returns them (one list, one total). submit: the decided count and, when frames were redone, the approval card of the redo wave. approve_storyboard: the frames kept.',
};

/**
 * Reads or records the review of storyboard frames through the chat review tool. `ctx` is the chat context; `run` is the tool runner
 * (a test seam). Throws invalid_request on input that does not fit the action (results or submit without wave_id, submit without
 * decisions, approve_storyboard without workspace_id and storyboard, fields of another action), or the review tool's own error code.
 */
export async function reviewStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_STORYBOARD.input_schema, input);
  const refuse = errors => { throw Object.assign(new Error('invalid_request'), { code: 'invalid_request', details: { errors } }); };
  if (a.action === 'approve_storyboard') {
    if (!a.workspace_id || !a.storyboard) refuse(['approve_storyboard: needs workspace_id and storyboard']);
    if (a.wave_id || a.decisions) refuse(['approve_storyboard: takes no wave_id or decisions']);
  } else {
    if (!a.wave_id) refuse([a.action + ': needs wave_id']);
    if (a.workspace_id || a.storyboard) refuse([a.action + ': takes no workspace_id or storyboard']);
    if (a.action === 'submit') checkDecisions(a.decisions);
    else if (a.decisions !== undefined) refuse(['results takes no decisions']);
  }
  return callTool(ctx, 'review', reviewArgs(a), run);
}
