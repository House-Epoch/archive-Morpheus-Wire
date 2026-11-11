// Chat tools for the pre-graph skill (studio/skills/pre-graph). A call in the person's own turn launches the run
// (the server decides; see chatCtx in server.mjs); a held run (a Studio notice turn) still waits for the card press,
// which stays as optional UI. The tool reports whichever status the start returned, never a press that did not happen.
import { createHash } from 'node:crypto';
import { graphUnfinished } from '../build-facts.mjs';
import { ATTACHED, ATTACHMENT, PID_NOTE, attachedSource, attachmentById, clean, needProject, obj, sa } from '../tool-helpers.mjs';

const RUN = { type: 'string', minLength: 1, maxLength: 80 };
// A resumable run keeps its id: build_graph with run_id relaunches that same run (studio/run-journal.mjs).
const RESUME_ID = { type: 'string', pattern: '^pg_[0-9a-f-]{36}$', maxLength: 80 };

/** The plain sentence the person is told for each run status. Never carries ids, levels or file names. */
const TELL = {
  // chat-13 (D3): a yes in words starts a held build (build_graph again on the person's turn); the card is an optional way to do the same.
  awaiting_approval: () => 'Your story is ready to build. It starts as soon as the person says yes (the card\'s Approve button does the same).',
  awaiting_review: () => 'Your story draft is built and waiting for review before it becomes your story.',
  // A cut-off build waiting for a yes: the card's optional button is Continue building (the card reads resume: true).
  resumeReady: () => 'Your story is ready to continue where it stopped. It picks up as soon as the person says yes (the card\'s Continue building button does the same).',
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

const RETRY_READY = 'That failed model task is ready for one more try. It runs as soon as the person says yes (the card\'s Approve button does the same).';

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
 * Resumes an unfinished project's build. In the person's own turn the server launches it at once (the run comes back
 * running); on a Studio notice turn it is held as awaiting_approval for the card's Continue building press
 * (POST .../approve). A build already running for this person answers with its id, or busy.
 */
async function resumeOf(ctx, project) {
  const r = await ctx.resumeProject(project);
  if (r.blocked) return r.blocked.id
    ? { status: 'already_building', run_id: r.blocked.id, project_id: project, tell: "Your story is already being built. Let's keep going on the details meanwhile." }
    : { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' };
  const status = r.run.status ?? 'awaiting_approval';
  return { run_id: r.run.id, project_id: project, status, resume: true, tell: status === 'awaiting_approval' ? TELL.resumeReady() : tellOf(status, 'your project') };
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
  const status = r.status ?? 'awaiting_approval';
  const name = overview.name ?? a.name ?? 'this project';
  return {
    run_id: r.run_id,
    project_id: r.project_id,
    ...(r.staging_project_id ? { staging_project_id: r.staging_project_id } : {}),
    status,
    tell: status === 'awaiting_approval' ? TELL.awaiting_approval(name) : tellOf(status, name),
  };
}

/**
 * A build is already running or held for this person (one at a time, any project): no second run starts; a held one of the same
 * story is launched instead (ctx.approvePregraph). The same story (this project, or the
 * same text) is already being built; anything else waits for that build to finish.
 */
async function alreadyBuilding(ctx, a, active, sent) {
  const target = a.project_id ?? ctx.project ?? null;
  const same = (target !== null && active.project === target) || (typeof sent === 'string' && sent !== '' && active.source_hash === createHash('sha256').update(sent).digest('hex'))
    || (a.run_id !== undefined && a.run_id === active.run_id);
  // The same story held for a yes (a Studio-started turn held it): this call on the person's own turn is that yes, so it launches.
  if (same && active.status === 'awaiting_approval' && typeof ctx.approvePregraph === 'function') {
    const r = await ctx.approvePregraph(active.run_id);
    if (r && r.status && r.status !== 'awaiting_approval') {
      return { run_id: r.id ?? active.run_id, project_id: r.project ?? active.project, status: r.status, launched: true, tell: tellOf(r.status, 'your project') };
    }
  }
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
    description: 'Builds graph into a staging draft; run_id resumes or promotes it (promote/promote_nodes). retry_task_key retries one failed task. Calling launches; no card press. from_message: a pasted script.',
    params: obj({ name: { type: 'string', minLength: 1, maxLength: 160 }, text: { type: 'string', minLength: 1, maxLength: 600000 }, from_message: { type: 'boolean' }, attached: ATTACHED, attachment_id: ATTACHMENT, project_id: PID_NOTE, run_id: RESUME_ID,
      promote: { type: 'boolean' },
      promote_nodes: { type: 'array', items: { type: 'string', minLength: 1, maxLength: 160 }, maxItems: 200 },
      retry_task_key: { type: 'string', pattern: '^[0-9a-f]{64}$', description: 'Exact failed task key from build_graph_status; requires project_id.' } }),
    async handler(ctx, input) {
      // Promote a reviewed staging draft (audit #5): no build starts here; the run's staging graph - whole, or
      // only promote_nodes with their closure - is copied into its canonical project by Story Atom.
      if (input.promote === true || input.promote_nodes !== undefined) {
        if (!input.run_id) throw new Error('promote_run_id_required');
        if (typeof ctx.promotePregraph !== 'function') throw new Error('promote_unavailable');
        const nodes = input.promote_nodes ?? null;
        const r = await ctx.promotePregraph(input.run_id, nodes);
        const promotion = r?.promotion ?? {};
        return {
          run_id: r?.id ?? input.run_id,
          project_id: r?.project,
          ...(r?.staging_project || r?.staging_project_id ? { staging_project_id: r.staging_project ?? r.staging_project_id } : {}),
          status: r?.status,
          partial: Boolean(promotion.partial),
          ...(promotion.promoted_nodes ? { promoted_nodes: promotion.promoted_nodes } : {}),
          ...(promotion.copied ? { copied: promotion.copied } : {}),
          ...(promotion.canonical_counts ? { canonical_counts: promotion.canonical_counts } : {}),
          tell: promotion.partial ? 'Those details are now in your story. The rest of the draft is still waiting for review.' : 'Your reviewed story is now in place.',
        };
      }
      if (input.retry_task_key !== undefined) {
        if (!input.project_id || input.run_id !== undefined || input.text !== undefined || input.name !== undefined || input.attached !== undefined || input.attachment_id !== undefined || input.from_message !== undefined) throw new Error('retry_task_requires_project_only');
        const active = ctx.activeBuild?.() ?? null;
        if (active) return alreadyBuilding(ctx, input, active);
        const r = await ctx.startPregraph({ project_id: input.project_id, retry_task_key: input.retry_task_key });
        const status = r.status ?? 'awaiting_approval';
        return { run_id: r.run_id, project_id: r.project_id, status, retry_task_key: input.retry_task_key,
          tell: status === 'awaiting_approval' ? RETRY_READY : 'That failed model task is being tried again now.' };
      }
      // A run_id resumes that run under the same id (no new project). The server launches it in the person's own turn;
      // on a Studio notice turn it stays held for the card's press, and the tell follows the returned status either way.
      if (input.run_id !== undefined) {
        const active = ctx.activeBuild?.() ?? null;
        if (active) return alreadyBuilding(ctx, input, active);
        const r = await ctx.resumePregraph(input.run_id);
        const status = r.status ?? 'awaiting_approval';
        return { run_id: r.id, project_id: r.project, status, resume: true, tell: status === 'awaiting_approval' ? TELL.resumeReady() : tellOf(status, 'your project') };
      }
      // from_message: the script is the person's pasted message of this turn, so the model never re-types it. Then it is the same as text.
      const msgText = input.from_message === true ? messageScript(ctx) : undefined;
      const a = input.from_message === true
        ? { ...input, text: (typeof input.text === 'string' && wordsOf(input.text) >= MIN_WORDS && wordsOf(msgText) < MIN_WORDS) ? input.text : msgText }
        : input;
      // A short pasted text is an idea, not a story (WP3: advisory). It is warned, not refused: calling build_graph at all
      // launches the build, so the warning is the model's cue to write the treatment instead. Attached scripts and
      // project_id-only calls get no warning.
      const warnings = (!a.attached && a.text !== undefined && wordsOf(a.text) < MIN_WORDS)
        ? [{ code: 'short_text', message: 'This text is under 150 words: it reads like an idea, not a story. Recommended: write the full treatment with the person before calling build_graph; calling it starts the build at once.' }]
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
      const status = r.status ?? 'awaiting_approval';
      return {
        run_id: r.run_id,
        project_id: r.project_id,
        ...(r.staging_project_id ? { staging_project_id: r.staging_project_id } : {}),
        status,
        tell: status === 'awaiting_approval' ? TELL.awaiting_approval(name) : tellOf(status, name),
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
        ...(v.staging_project ? { staging_project_id: v.staging_project } : v.staging_project_id ? { staging_project_id: v.staging_project_id } : {}),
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
