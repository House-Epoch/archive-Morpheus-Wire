// Chat tools for the pre-graph skill (studio/skills/pre-graph). The person never approves here: a run waits for their Approve press.
import { createHash } from 'node:crypto';
import { ATTACHED, ATTACHMENT, PID_NOTE, attachedSource, attachmentById, clean, needProject, obj, sa } from '../tool-helpers.mjs';

const RUN = { type: 'string', minLength: 1, maxLength: 80 };
// A resumable run keeps its id: build_graph with run_id relaunches that same run (studio/run-journal.mjs).
const RESUME_ID = { type: 'string', pattern: '^pg_[0-9a-f-]{36}$', maxLength: 80 };

/** The plain sentence the person is told for each run status. Never carries ids, levels or file names. */
const TELL = {
  awaiting_approval: name => `Your story is ready. Press Approve on the card to build the graph for ${name}.`,
  running: name => `The graph for ${name} is being built. Meanwhile, let's work on the details.`,
  done: name => `The graph for ${name} is ready.`,
  interrupted: () => 'The build was interrupted before it finished. Do you want me to resume it?',
  stopped: () => 'The build stopped before it finished. Do you want me to try again?',
  blocked: () => 'The build stopped before it finished. Do you want me to try again?',
  needs_repair: () => 'The build stopped before it finished. Do you want me to try again?',
  stage1_done: () => 'The build stopped before it finished. Do you want me to try again?',
  failed: () => 'The build stopped before it finished. Do you want me to try again?',
  expired: () => 'The approval window closed, so nothing was built. Do you want me to ask again?',
  declined: () => 'The build was declined, so nothing was built.',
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
 * A script given while a project is open goes into that project, never a second one. An empty project takes the script
 * as its source and builds there; a project that already has time points is not rebuilt (the model switches to add_source).
 */
async function buildOpenProject(ctx, a, source) {
  const text = source ? source.text : a.text;
  if (!text) throw new Error('text_required');
  const overview = await sa(ctx, 'story_atom_projects', { action: 'open', project_id: ctx.project }) ?? {};
  const raw = overview.time_points;
  const points = raw === undefined || raw === null ? NaN : Number(raw);
  if (!Number.isFinite(points)) throw new Error('project_state_unknown');
  if (points > 0) return { status: 'has_graph', tell: 'This project already has a story. Shall I add these pages as a new scene instead?' };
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
    ? { status: 'already_building', tell: "Your story is already being built. Let's keep going on the details meanwhile." }
    : { status: 'busy', tell: 'Another story is being built right now. I can start this one when it is done.' };
}

/** A pasted script shorter than this is an idea or a sketch, not a story: the agent writes the treatment with the person first. */
const MIN_WORDS = 150;
const wordsOf = text => text.trim().split(/\s+/).filter(Boolean).length;

function tellOf(status, name, counts) {
  const say = TELL[status] ?? TELL.running;
  if (status !== 'done' || !Object.keys(counts).length) return say(name);
  const parts = [];
  if (counts.scenes !== undefined) parts.push(`${counts.scenes} scenes`);
  if (counts.characters !== undefined) parts.push(`${counts.characters} characters`);
  if (counts.places !== undefined) parts.push(`${counts.places} places`);
  return `${say(name)} It has ${parts.join(', ')}.`;
}

export const TOOLS = [
  {
    name: 'build_graph',
    description: 'Builds the graph of a script or treatment; run_id resumes an interrupted build. Waits for Approve; you cannot approve.',
    params: obj({ name: { type: 'string', minLength: 1, maxLength: 160 }, text: { type: 'string', minLength: 1, maxLength: 600000 }, attached: ATTACHED, attachment_id: ATTACHMENT, project_id: PID_NOTE, run_id: RESUME_ID }),
    async handler(ctx, a) {
      // A run_id resumes that run under the same id: no new project, no Approve (the person approved it when it first started).
      if (a.run_id !== undefined) {
        const r = await ctx.resumePregraph(a.run_id);
        return { run_id: r.id, project_id: r.project, status: r.status, tell: TELL.running('this project') };
      }
      // A short pasted text is an idea, not a story: no run starts. Attached scripts and project_id-only calls are not gated.
      if (!a.attached && a.text !== undefined && wordsOf(a.text) < MIN_WORDS) {
        return { status: 'needs_treatment', tell: null, note: 'Too short to build. Write the full treatment with the person first and build only after they approve it.' };
      }
      // A chat file (attachment_id) is read whole from the Studio; an attached script comes from the paste or the newest document file.
      const source = a.attachment_id ? await attachmentById(ctx, a.attachment_id) : a.attached ? await attachedSource(ctx) : null;
      // One build per person: while one is awaiting approval or running, no run starts (checked before anything is created).
      const active = ctx.activeBuild?.() ?? null;
      if (active) return alreadyBuilding(ctx, a, active, source ? source.text : a.text);
      let args;
      if (ctx.project && (source || a.text !== undefined)) return buildOpenProject(ctx, a, source);
      if (source) {
        args = { name: a.name || source.name, text: source.text };
      } else if (a.text !== undefined || a.name !== undefined) {
        if (!a.name || !a.text) throw new Error('name_and_text_required');
        args = { name: a.name, text: a.text };
      } else args = { project_id: needProject(ctx, a) };
      const r = await ctx.startPregraph(args);
      const name = args.name ?? 'this project';
      return {
        run_id: r.run_id,
        project_id: r.project_id,
        status: 'awaiting_approval',
        tell: TELL.awaiting_approval(name),
      };
    },
  },
  {
    name: 'build_graph_status',
    description: 'Status of a build_graph run, by run_id. Call it when the person asks, or after Approve. Say the "tell" text when it changes; never narrate steps.',
    params: obj({ run_id: RUN }, ['run_id']),
    async handler(ctx, a) {
      const v = await ctx.pregraphView(a.run_id);
      const status = v.status;
      const name = v.name ?? 'your project';
      const counts = countsOf(v);
      return {
        run_id: v.run_id ?? v.id,
        project_id: v.project_id ?? v.project,
        status,
        counts,
        tell: tellOf(status, name, counts),
      };
    },
  },
];
