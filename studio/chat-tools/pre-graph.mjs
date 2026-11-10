// Chat tools for the pre-graph skill (studio/skills/pre-graph). The person never approves here: a run waits for their Approve press.
import { createHash } from 'node:crypto';
import { graphUnfinished } from '../build-facts.mjs';
import { ATTACHED, ATTACHMENT, PID_NOTE, attachedSource, attachmentById, clean, needProject, obj, sa } from '../tool-helpers.mjs';

const RUN = { type: 'string', minLength: 1, maxLength: 80 };
// A resumable run keeps its id: build_graph with run_id relaunches that same run (studio/run-journal.mjs).
const RESUME_ID = { type: 'string', pattern: '^pg_[0-9a-f-]{36}$', maxLength: 80 };

/** The plain sentence the person is told for each run status. Never carries ids, levels or file names. */
const TELL = {
  awaiting_approval: () => 'Your story is ready. Press Approve on the card to build your story.',
  // A cut-off build waiting for its press: the card's button is Continue building (the card reads resume: true).
  resumeReady: () => 'Your story is ready to continue. Press Continue building on the card to pick it up where it stopped.',
  running: name => `Your story for ${name} is being built. Meanwhile, let's work on the details.`,
  done: name => `Your story for ${name} is ready.`,
  graph_missing: () => 'The build finished, but no saved story facts were found. Your source is still saved; a new approved build may be needed.',
  graph_unverified: () => 'The build finished, but its saved story facts could not be confirmed yet. Please check again before relying on it.',
  interrupted: () => 'The build was interrupted before it finished. Do you want me to resume it?',
  stopped: () => 'The build stopped before it finished. Do you want me to try again?',
  blocked: () => 'The build stopped before it finished. Do you want me to try again?',
  needs_repair: () => 'The build stopped before it finished. Do you want me to try again?',
  stage1_done: () => 'The build stopped before it finished. Do you want me to try again?',
  failed: () => 'The build stopped before it finished. Do you want me to try again?',
  // An expired card built nothing: the tell is chosen by the project's state (expiredTell), never the bare status.
  expired: () => 'That card ran out, so nothing was built. Shall I put up a fresh one?',
  expiredUnfinished: () => 'That card ran out before anything was built, and your story was cut off earlier. Shall I pick it up where it stopped?',
  expiredBuilt: () => 'That card ran out, so nothing new was built. Your story is already built. What would you like to change?',
  declined: () => 'The build was declined, so nothing was built.',
};

/** A build the engine aborted (result.abort): why it stopped and what to do, in place of the generic failed tell. */
const ABORT_TELL = {
  // In the cloud the engine calls the provider with the service's own key: a refusal is ours to fix, not the person's sign-in.
  auth_failed: () => 'The build stopped because the model provider refused our service key, so nothing more was spent. This is on our side; please try again later.',
  quota_exhausted: () => 'The build stopped because the provider has no credit left, so nothing more was spent.',
  budget_exhausted: () => 'The build stopped at its spending limit, so nothing more was spent.',
  model_not_allowed: () => 'The build stopped because it asked for a model that is not allowed, so nothing was spent on it.',
};

/** Counts the status carries, shown only when present: scenes from the run's time points, characters and places when reported. */
function countsOf(view) {
  const c = view.counts ?? {};
  const counts = {};
  const scenes = c.scenes ?? view.result?.time_points;
  if (Number.isFinite(scenes)) counts.scenes = scenes;
  if (Number.isFinite(c.characters)) counts.characters = c.characters;
  if (Number.isFinite(c.places)) counts.places = c.places;
  return counts;
}

/**
 * Offers to resume an unfinished project's build. The model never launches it: the run waits as awaiting_approval and the
 * card's Continue building press (POST .../approve) starts it at Story Atom's current job. A build already running for this
 * person answers with its id, or busy.
 */
async function resumeOf(ctx, project) {
  const r = await ctx.resumeProject(project);
  if (r.blocked) return r.blocked.id
    ? { status: 'already_building', run_id: r.blocked.id, project_id: project, tell: "Your story is already being built. Let's keep going on the details meanwhile." }
    : { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' };
  return { run_id: r.run.id, project_id: project, status: r.run.status, resume: true, tell: TELL.resumeReady() };
}

/**
 * A script given while a project is open goes into that project, never a second one. An empty project takes the script
 * as its source and builds there; a project that already has time points is not rebuilt (the model switches to add_source),
 * unless its graph is unfinished: then the build resumes.
 */
async function buildOpenProject(ctx, a, source) {
  const text = source ? source.text : a.text;
  if (!text) throw new Error('text_required');
  const overview = await sa(ctx, 'story_atom_projects', { action: 'open', project_id: ctx.project }) ?? {};
  const raw = overview.time_points;
  const points = raw === undefined || raw === null ? NaN : Number(raw);
  if (!Number.isFinite(points)) throw new Error('project_state_unknown');
  if (points > 0) return graphUnfinished(overview) ? resumeOf(ctx, ctx.project) : { status: 'has_graph', tell: 'This project already has a story. Shall I add these pages as a new scene instead?' };
  // One start call takes the script as the project's source (server: startPregraph with project_id and text). No separate add_source, so the script is never added twice.
  const r = await ctx.startPregraph(clean({ project_id: ctx.project, text, name: a.name ?? (a.attachment_id ? source.name : undefined) }));
  return {
    run_id: r.run_id,
    project_id: r.project_id,
    status: 'awaiting_approval',
    tell: TELL.awaiting_approval('this project'),
  };
}

/**
 * A build is already running for this person (one at a time, any project): no second run starts. The same story (this project, or the
 * same text) is already being built; anything else waits for that build to finish.
 */
function alreadyBuilding(ctx, a, active, sent) {
  const target = a.project_id ?? ctx.project ?? null;
  const same = (target !== null && active.project === target) || (typeof sent === 'string' && sent !== '' && active.source_hash === createHash('sha256').update(sent).digest('hex'));
  return same
    ? { status: 'already_building', run_id: active.run_id, project_id: active.project, tell: "Your story is already being built. Let's keep going on the details meanwhile." }
    : { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' };
}

/** A pasted script shorter than this is an idea or a sketch, not a story: the agent writes the treatment with the person first. */
const MIN_WORDS = 150;
const wordsOf = text => text.trim().split(/\s+/).filter(Boolean).length;

/** A lead-in the person types before a pasted script: "Here's my script, build it: " or "Here is the story! Let's build it: ". */
const LEAD_IN = /^\s*here(?:'s|’s| is) (?:my|the) (?:script|treatment|story)\b[^:\n]{0,40}:\s*/i;

/** The script the person pasted in this message, lead-in cut. Refused when this turn has no message text. */
function messageScript(ctx) {
  if (typeof ctx.message !== 'string') throw new Error('message_text_required');
  return ctx.message.replace(LEAD_IN, '');
}

/**
 * An expired card (never approved, lapsed after 30 minutes) built nothing. The tell follows the project: no saved time points ->
 * a fresh card for the same story; saved and unfinished -> resume; already built -> no add-scene offer (only new pages do that).
 */
async function expiredTell(ctx, project) {
  if (!project) return TELL.expired();
  const overview = await sa(ctx, 'story_atom_projects', { action: 'open', project_id: project }) ?? {};
  if (graphUnfinished(overview)) return TELL.expiredUnfinished();
  return Number(overview.time_points) > 0 ? TELL.expiredBuilt() : TELL.expired();
}

// The tell is words only: counts travel in the structured result (counts), never in the sentence the person reads.
function tellOf(status, name) {
  const say = TELL[status] ?? TELL.running;
  return say(name);
}

export const TOOLS = [
  {
    name: 'build_graph',
    description: 'Builds graph; run_id resumes. retry_task_key retries a failed task from build_graph_status. Approved on the card or via studio_action. from_message: true for a script pasted in this message.',
    params: obj({ name: { type: 'string', minLength: 1, maxLength: 160 }, text: { type: 'string', minLength: 1, maxLength: 600000 }, from_message: { type: 'boolean' }, attached: ATTACHED, attachment_id: ATTACHMENT, project_id: PID_NOTE, run_id: RESUME_ID,
      retry_task_key: { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Exact failed task key from build_graph_status; requires project_id.' } }),
    async handler(ctx, input) {
      if (input.retry_task_key !== undefined) {
        if (!input.project_id || input.run_id !== undefined || input.text !== undefined || input.name !== undefined || input.attached !== undefined || input.attachment_id !== undefined || input.from_message !== undefined) throw new Error('retry_task_requires_project_only');
        const active = ctx.activeBuild?.() ?? null;
        if (active) return alreadyBuilding(ctx, input, active);
        const r = await ctx.startPregraph({ project_id: input.project_id, retry_task_key: input.retry_task_key });
        return { run_id: r.run_id, project_id: r.project_id, status: 'awaiting_approval', retry_task_key: input.retry_task_key,
          tell: 'That failed model task is ready for a manual retry. Press Approve to try it once.' };
      }
      // A run_id offers to resume that run under the same id (no new project). Nothing launches here: the card's press does.
      if (input.run_id !== undefined) {
        const active = ctx.activeBuild?.() ?? null;
        if (active) return alreadyBuilding(ctx, input, active);
        const r = await ctx.resumePregraph(input.run_id);
        return { run_id: r.id, project_id: r.project, status: r.status, resume: true, tell: TELL.resumeReady() };
      }
      // from_message: the script is the person's pasted message of this turn, so the model never re-types it. Then it is the same as text.
      const msgText = input.from_message === true ? messageScript(ctx) : undefined;
      const a = input.from_message === true
        ? { ...input, text: (typeof input.text === 'string' && wordsOf(input.text) >= MIN_WORDS && wordsOf(msgText) < MIN_WORDS) ? input.text : msgText }
        : input;
      // A short pasted text is an idea, not a story (WP3: advisory). It is warned, not refused: the card still waits for the person's Approve,
      // and nothing is spent before it. Attached scripts and project_id-only calls get no warning.
      const warnings = (!a.attached && a.text !== undefined && wordsOf(a.text) < MIN_WORDS)
        ? [{ code: 'short_text', message: 'This text is under 150 words: it reads like an idea, not a story. Recommended: write the full treatment with the person first; the build starts only when they approve the card.' }]
        : [];
      // A chat file (attachment_id) is read whole from the Studio; an attached script comes from the paste or the newest document file.
      const source = a.attachment_id ? await attachmentById(ctx, a.attachment_id) : a.attached ? await attachedSource(ctx) : null;
      // One build per person: while one is awaiting approval or running, no run starts (checked before anything is created).
      const active = ctx.activeBuild?.() ?? null;
      if (active) return alreadyBuilding(ctx, a, active, source ? source.text : a.text);
      let args;
      if (ctx.project && (source || a.text !== undefined)) {
        const opened = await buildOpenProject(ctx, a, source);
        return warnings.length ? { ...opened, warnings } : opened;
      }
      if (source) {
        args = { name: a.name || source.name, text: source.text };
      } else if (a.text !== undefined || a.name !== undefined) {
        if (!a.name || !a.text) throw new Error('name_and_text_required');
        args = { name: a.name, text: a.text };
      } else {
        // Build / try again / continue on a project with saved time points: an unfinished graph resumes; a finished one goes on as before.
        const project_id = needProject(ctx, a);
        const overview = await sa(ctx, 'story_atom_projects', { action: 'open', project_id }) ?? {};
        if (graphUnfinished(overview)) return resumeOf(ctx, project_id);
        args = { project_id };
      }
      const r = await ctx.startPregraph(args);
      const name = args.name ?? 'this project';
      return {
        run_id: r.run_id,
        project_id: r.project_id,
        status: 'awaiting_approval',
        tell: TELL.awaiting_approval(name),
        ...(warnings.length ? { warnings } : {}),
      };
    },
  },
  {
    name: 'build_graph_status',
    description: 'Status of a build_graph run (run_id), only when the person asks: the Studio reports each step itself. Never narrate steps.',
    params: obj({ run_id: RUN }, ['run_id']),
    async handler(ctx, a) {
      const v = await ctx.pregraphView(a.run_id);
      const status = v.status;
      const name = v.name ?? 'your project';
      const counts = countsOf(v);
      const project_id = v.project_id ?? v.project;
      const abort = status === 'failed' && ABORT_TELL[v.result?.abort] ? v.result.abort : null;
      const failedTasks = Array.isArray(v.result?.provider_task_failures) ? v.result.provider_task_failures
        .filter(task => /^[0-9a-f]{64}$/.test(task?.task_key ?? '') && ['failed', 'in_flight'].includes(task.state))
        .map(({ task_key, state, attempts, total_attempts }) => ({ task_key, state, attempts, total_attempts })) : [];
      return {
        run_id: v.run_id ?? v.id,
        project_id,
        status,
        counts,
        ...(failedTasks.length ? { failed_tasks: failedTasks } : {}),
        ...(abort ? { reason: abort } : {}),
        tell: abort ? ABORT_TELL[abort]()
          : status === 'expired' ? await expiredTell(ctx, project_id)
          : v.awaiting_resume && status === 'awaiting_approval' ? TELL.resumeReady() : tellOf(status, name),
      };
    },
  },
];
