import { z } from 'zod';
import {reviewWaveInput,confirmWaveInput,approveWaveInput,reviewConversationWave,confirmConversationWave,approveFrozenWave} from './execution/conversation-approval.js';
import { coded, UNIT } from './execution/waves.js';
import { tablePrice } from './execution/routes.js';
import { callNativeMedia, nativeMediaCatalog, nativeMediaRequest } from './native-media.js';
import { jobView } from './execution/jobs.js';
import { providerSelection } from './execution/native.js';
import { isUserId, jobId, projectId, waveId, workspaceId } from './ids.js';
import { withPress } from './press.js';
import { USER_HEADER, serviceAuth } from './story-atom.js';
import { frameDecisions, frameFlag, rebaseChoices, rebasePress } from './tools/flags.js';

// SA → MW over *.railway.internal (docs/samo 01 §3, 08 note): Story Atom's widgets call Story Atom only, and Story Atom hands
// the person's widget actions to Morpheus Wire with the shared SERVICE_TOKEN and the person's user id.
//   POST /internal/rebase_choices  {project_id, workspace_id, base_version, rebase:[{node, choice}], press_id}           REBASE FORM press
//   POST /internal/frame_flag      {project_id, workspace_id, decisions:[{time_point, value, job_id?}], press_id?}      FRAME REVIEW press
//   POST /internal/approve         {project_id, workspace_id, wave_id | job_id, manifest_hash, expected_version, press_id} APPROVE press
// Every one that spends carries the press's one-time press_id and runs only on Story Atom's {valid:true} (press.js):
// approve and rebase always; frame_flag when a decision regenerates a prepared frame job. A frame_flag that only records
// keep / edit spends nothing and needs no press. Nothing here sets a press without that answer. payload_hash is taken
// over the body exactly as Story Atom handed it over (without press_id), so display fields it sends are bound too.
const approval = z.object({ project_id: projectId, workspace_id: workspaceId, wave_id: waveId.optional(), job_id: jobId.optional(),
  manifest_hash: z.string().regex(/^[a-f0-9]{64}$/), expected_version: z.number().int().positive(), press_id: z.string().max(100).optional() })
  .refine(v => Boolean(v.wave_id) !== Boolean(v.job_id), 'wave_id or job_id'); // display fields (estimate) are ignored
const framePress = frameDecisions.extend({ press_id: z.string().max(100).optional() });
const mismatch = () => Object.assign(Error('invalid_request'), { status: 400 });
// Studio → MW (cloud-studio images.mjs makeJobPress): the person's Approve press on their own image card, handed over by the
// Studio with the shared SERVICE_TOKEN after it checked the session person owns the card. The owner is the person's own session
// token in X-Person-Authorization, verified with Story Atom as on /mcp (live 2026-10-30: the Studio knows only its own uuid for a
// person, never the Story Atom user_<name> that X-User-Id needs, so every press was refused); X-User-Id is still taken without it.
//   POST /internal/job_approve     {project_id, job_id, manifest_hash, expected_version}                               CARD press
// It approves only a prepared job on a card route (STUDIO_PRESS_ROUTES), outside any workspace or wave, at the hash and
// version the card showed; a repeat of the same press answers the same approval (mwcp_execution_approve). Never a model tool.
export const STUDIO_PRESS_ROUTES = Object.freeze(new Set(['studio_image', 'cast_edit']));
const cardPress = z.object({ project_id: projectId, job_id: jobId, manifest_hash: z.string().regex(/^[a-f0-9]{64}$/), expected_version: z.number().int().positive() });
// ONE approval of a prepared card-route job, for the card press (job_approve) and the agent (approve_wave {job_id}): the same repo call, the
// same hash and version binding. refuse(job) is what each door throws for a job that is not a lone card-route job.
async function approveCardJob({ repo }, owner, p, refuse) {
  const job = await repo.execution(owner, 'read', { project_id: p.project_id, job_id: p.job_id });
  if (!STUDIO_PRESS_ROUTES.has(job.spec?.route) || job.workspace_id || job.wave_id) throw refuse(job);
  return { view: jobView({ ...(await repo.approveExecution(owner, p.job_id, p.manifest_hash, p.expected_version)), outputs: [] }), params: job.spec?.arguments?.params ?? {} };
}
// An agent's own approval of one such job: the approved job and its price (the native estimate, else the route table), text first.
const agentApproveJob = async (deps, owner, p) => {
  const { view, params } = await approveCardJob(deps, owner, p, j => coded('route_not_card_job', 409, { job_id: p.job_id, route: j.spec?.route ?? null }));
  const credits = view.native?.estimate?.credits ?? tablePrice(params);
  const unit = view.native?.estimate?.unit ?? UNIT;
  return { job_id: view.job_id, route: view.route, status: view.state, price: { estimate_credits: credits, unit }, credits,
    summary: 'Job ' + view.job_id + ' on route ' + view.route + ' is ' + view.state + (credits != null ? ' (' + credits + ' ' + unit + ')' : '') + '. The queue submits it once.', job: view };
};
// The card press's owner: the person's session token when given (a bad one is 401, as on /mcp), else a Story Atom user id.
async function pressOwner(req, deps) {
  const bearer = /^Bearer (\S{1,4096})$/.exec(req.get('x-person-authorization') || '')?.[1];
  if (bearer) return (await deps.storyAtom.verifyToken(bearer)).owner;
  const user = req.get(USER_HEADER) || '';
  if (!isUserId(user)) throw mismatch();
  return user;
}

export function internalRoutes(app, deps) {
  const { repo, config } = deps;
  const ctxFor = res => ({ ...deps, owner: res.locals.owner, identity: { owner: res.locals.owner, scopes: [] } });
  const run = handler => async (req, res, next) => { try { res.json(await handler(req, res)); } catch (error) { next(error); } };
  app.get('/internal/health', serviceAuth(config, { user: false }), run(async (_q, res) => {
    const database = await repo.ready();
    if (!database) res.status(503);
    return {status:database?'ok':'unavailable',service:config.name,database,git_sha:process.env.RAILWAY_GIT_COMMIT_SHA||null,story_atom:deps.storyAtom.status()};
  }));
  // Read-only delivery handoff. Story Atom checks project ownership before calling;
  // the repository independently filters all media and links by owner + project.
  app.post('/internal/project_media', serviceAuth(config), run((req,res) => {
    const project_id=projectId.parse(req.body?.project_id);
    return repo.portal(res.locals.owner,project_id);
  }));
  // The SDK forwards only verified identity/scopes over the private service boundary.
  // This endpoint never grants approval; the native job and press gates still apply.
  app.post('/internal/native_media', serviceAuth(config), run((req,res) => {
    const p=nativeMediaRequest.parse(req.body);
    return p.action==='catalog' ? nativeMediaCatalog(p.scopes)
      : callNativeMedia(deps,{owner:res.locals.owner,scopes:p.scopes,selectedProvider:p.selected_provider??null},p.name,p.arguments);
  }));
  // Story Atom's list_media_providers (bridge.mjs mediaRead '/internal/providers'): the connections, plus what a job runs on when the call
  // names no provider (selected_provider, selected_in_account, selection_error), from the same code as this service's own list_media_providers.
  app.get('/internal/providers', serviceAuth(config), run(async (_req,res) => ({ ...await deps.providers.list(res.locals.owner), ...await providerSelection(ctxFor(res)) })));
  app.post('/internal/rebase_choices', serviceAuth(config), run((req, res) => {
    const ctx = ctxFor(res), p = rebasePress.parse(req.body);
    return withPress(ctx, { action: 'rebase', project_id: p.project_id, workspace_id: p.workspace_id, body: req.body }, () => rebaseChoices(ctx, p, { pressed: true }));
  }));
  app.post('/internal/frame_flag', serviceAuth(config), run((req, res) => {
    const ctx = ctxFor(res), p = framePress.parse(req.body);
    const work = async () => ({ project_id: p.project_id, workspace_id: p.workspace_id, decisions: await frameFlag(ctx, p, { pressed: true }) });
    if (!p.decisions.some(d => d.value === 'regenerate' && d.job_id)) return frameFlag(ctx, p).then(decisions => ({ project_id: p.project_id, workspace_id: p.workspace_id, decisions }));
    return withPress(ctx, { action: 'frame_regenerate', project_id: p.project_id, workspace_id: p.workspace_id, body: req.body }, work);
  }));
  app.post('/internal/review_wave',serviceAuth(config),run((req,res)=>reviewConversationWave(ctxFor(res),reviewWaveInput.parse(req.body))));
  // An agent's own approval of one frozen wave (also a generate_all wave). Same auth as confirm_wave; no presentation_id, press_id or verify callback.
  //   POST /internal/approve_wave {project_id, workspace_id, wave_id, manifest_hash, expected_version, estimate_credits, items_hash} -> the canonical approved wave + price
  //   POST /internal/approve_wave {project_id, job_id, manifest_hash, expected_version} -> {job_id, route, status, price, credits, summary, job}: the same door for ONE prepared
  //   job on a Studio card route (STUDIO_PRESS_ROUTES: cast_edit, studio_image) of the caller's project; any other route is refused 409 route_not_card_job.
  app.post('/internal/approve_wave',serviceAuth(config),run((req,res)=>req.body?.job_id!==undefined
    ?agentApproveJob(deps,res.locals.owner,cardPress.strict().parse(req.body))
    :approveFrozenWave(ctxFor(res),approveWaveInput.parse(req.body))));
  app.post('/internal/confirm_wave',serviceAuth(config),run((req,res)=>confirmConversationWave(ctxFor(res),confirmWaveInput.parse(req.body))));
  app.post('/internal/approve', serviceAuth(config), run((req, res) => {
    const ctx = ctxFor(res), p = approval.parse(req.body), owner = res.locals.owner;
    return withPress(ctx, { action: 'approve', project_id: p.project_id, workspace_id: p.workspace_id, body: req.body }, async () => {
      // The press is bound to this project and workspace: the wave or job must be theirs.
      if (p.wave_id) {
        const wave = await repo.wave(owner, 'read', { project_id: p.project_id, wave_id: p.wave_id });
        if (wave.workspace_id !== p.workspace_id) throw mismatch();
        const { owner_user_id, ...w } = await repo.approveWave(owner, p.wave_id, p.manifest_hash, p.expected_version);
        return w;
      }
      const job = await repo.execution(owner, 'read', { project_id: p.project_id, job_id: p.job_id });
      if (job.workspace_id !== p.workspace_id) throw mismatch();
      return jobView({ ...(await repo.approveExecution(owner, p.job_id, p.manifest_hash, p.expected_version)), outputs: [] });
    });
  }));
  app.post('/internal/job_approve', serviceAuth(config, { user: false }), run(async req => {
    const p = cardPress.parse(req.body), owner = await pressOwner(req, deps);
    return { data: (await approveCardJob(deps, owner, p, mismatch)).view };
  }));
}
