// Skill: build-storyboard (MEDIA_LOCKED §7). The director board is INTERNAL ONLY: it is composed by Morpheus Wire, is never shown, previewed,
// linked or downloadable, and never named to the person. The person sees storyboard FRAMES (one time point = one frame = 8 s). This entry
// maps the chosen time points onto the chat wave tool, wave "storyboards": request_approval (the wave runs at once; its cost is information only).
// The one-shot four-frame edit (Nano Banana 2.1) and the internal composition run in Morpheus Wire after approval.
// The person's review of the frames is reviewStoryboard: results reads the frames as one list, submit keeps or redoes each frame.
// The storyboard is approved (approve_storyboard) once every frame of its board is kept; clips wait for kept frames and an approved storyboard, by design.
import { TIME_POINT, WAVE_ID, DECISION, NODE, MEDIA, GROUNDING_NOTE, checkInput, checkList, checkDecisions, callTool, reviewArgs, waveArgs, linkGrounding, invalid } from '../media-calls.mjs';
import { runTool } from '../../tools.mjs';

/** What the chat agent is told about the skill. */
export const BUILD_STORYBOARD = {
  name: 'build-storyboard',
  description: 'Prepares the storyboard frames for up to four consecutive time points (one frame each, 8 seconds each, so a clip of at most 30 seconds (the last time point is trimmed to 6 s)). The frames run at once; the cost comes back as cost_info (information only). Speaks of frames only.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      time_points: { type: 'array', items: TIME_POINT, description: 'Time point ids, 1 to 4, in story order, one frame each.' },
      grounding: {
        type: 'array',
        description: "Optional. Per time point: { time_point, media_id }, a grounding picture drawn into that time point's cell of the storyboard grid. Each time_point must be one of time_points. " + GROUNDING_NOTE,
        items: { type: 'object', properties: { time_point: TIME_POINT, media_id: MEDIA }, required: ['time_point', 'media_id'], additionalProperties: false },
      },
    },
    required: ['project_id', 'time_points'],
    additionalProperties: false,
  },
  output: 'The wave card from the wave tool, for wave "storyboards": { wave_id, workspace_id, wave, state, estimate_credits, items, approve? }. Items are storyboard frames. The cost comes back as cost_info (information only); nothing waits for approval.',
};

/**
 * Runs the storyboard step for the chosen time points. `ctx` is the chat context; `run` is the tool runner (a test seam).
 * Throws invalid_request on bad input (more than four frames, repeats, an unknown shape), or the wave tool's own error code.
 */
export async function buildStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(BUILD_STORYBOARD.input_schema, input);
  checkList('time_points', a.time_points, { min: 1, max: 4 });
  const items = (a.grounding ?? []).map(g => {
    if (!a.time_points.includes(g.time_point)) throw invalid({ errors: [`grounding: ${g.time_point} is not in time_points`] });
    return { node: g.time_point, slot: 'grounding_frame', media_id: g.media_id };
  });
  if (new Set(items.map(i => i.node)).size !== items.length) throw invalid({ errors: ['grounding: one picture per time point'] });
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'storyboards', nodes: a.time_points }), run);
}

/** What the chat agent is told about reviewing the storyboard frames. */
export const REVIEW_STORYBOARD = {
  name: 'build-storyboard-review',
  description: 'Reviews the storyboard frames of one wave: results reads the frames as one list with one total; submit keeps or redoes each frame, and only rejected frames are redone. The storyboard is approved (approve_storyboard) once every frame is kept; clips wait for kept frames and an approved storyboard, by design. REVIEW ASSIST: review each item against the time point\'s verbatim text, sheets and states, style reference, continuity and final_prompt; tell the person per item what matches and what contradicts and propose keep or redo with a note; advisory, the person decides, never auto-keep or spend on your own.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      action: { type: 'string', enum: ['results', 'submit'], description: 'results: the list and the total. submit: keep or redo for each frame.' },
      wave_id: WAVE_ID,
      decisions: { type: 'array', items: DECISION, maxItems: 500, description: 'For submit: one keep or redo per frame of the list, each frame once.' },
    },
    required: ['project_id', 'wave_id', 'action'],
    additionalProperties: false,
  },
  output: 'results: the frames as the review tool returns them (one list, one total). submit: the decided count and, when frames were redone, the approval card of the redo wave.',
};

/**
 * Reads or records the review of storyboard frames through the chat review tool. `ctx` is the chat context; `run` is the tool runner
 * (a test seam). Throws invalid_request on bad input (results with decisions, submit without decisions, a repeated frame), or the review
 * tool's own error code.
 */
export async function reviewStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_STORYBOARD.input_schema, input);
  if (a.action === 'submit') checkDecisions(a.decisions);
  else if (a.decisions !== undefined) throw Object.assign(new Error('invalid_request'), { code: 'invalid_request', details: { errors: ['results takes no decisions'] } });
  return callTool(ctx, 'review', reviewArgs(a), run);
}
