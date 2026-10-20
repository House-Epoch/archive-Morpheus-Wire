import { z } from 'zod';
import { jobView } from './execution/jobs.js';
import { jobId, waveId } from './ids.js';
import { serviceAuth } from './story-atom.js';
import { frameDecisions, frameFlag, rebaseChoices, rebaseInput } from './tools/flags.js';

// SA → MW over *.railway.internal (docs/samo 01 §3, 08 note): Story Atom's widgets call Story Atom only, and Story Atom hands
// the person's widget actions to Morpheus Wire with the shared SERVICE_TOKEN and the person's user id.
//   POST /internal/rebase_choices  {project_id, workspace_id, idempotency_key, rebase:[{node, choice}]}   REBASE FORM press (starts the rebuild)
//   POST /internal/frame_flag      {project_id, workspace_id, decisions:[{time_point, value, job_id?}]}   FRAME REVIEW press
//   POST /internal/approve         {wave_id | job_id, manifest_hash, expected_version}                    APPROVE press
// Each is a press in a widget, so here (and only here) a regenerate press, a REBASE press or APPROVE approves paid work.
const approval = z.object({ wave_id: waveId.optional(), job_id: jobId.optional(), manifest_hash: z.string().regex(/^[a-f0-9]{64}$/),
  expected_version: z.number().int().positive() }).refine(v => Boolean(v.wave_id) !== Boolean(v.job_id), 'wave_id or job_id'); // display fields (estimate) are ignored

export function internalRoutes(app, deps) {
  const { repo, config } = deps;
  const ctxFor = res => ({ ...deps, owner: res.locals.owner, identity: { owner: res.locals.owner, scopes: [] } });
  const run = handler => async (req, res, next) => { try { res.json(await handler(req, res)); } catch (error) { next(error); } };
  app.get('/internal/health', serviceAuth(config, { user: false }), (_q, res) => res.json({ status: 'ok', service: config.name, story_atom: deps.storyAtom.status() }));
  app.post('/internal/rebase_choices', serviceAuth(config), run((req, res) => rebaseChoices(ctxFor(res), rebaseInput.parse(req.body), { pressed: true })));
  app.post('/internal/frame_flag', serviceAuth(config), run(async (req, res) => {
    const p = frameDecisions.parse(req.body);
    return { project_id: p.project_id, workspace_id: p.workspace_id, decisions: await frameFlag(ctxFor(res), p, { pressed: true }) };
  }));
  app.post('/internal/approve', serviceAuth(config), run(async (req, res) => {
    const p = approval.parse(req.body);
    if (p.wave_id) { const { owner_user_id, ...w } = await repo.approveWave(res.locals.owner, p.wave_id, p.manifest_hash, p.expected_version); return w; }
    return jobView({ ...(await repo.approveExecution(res.locals.owner, p.job_id, p.manifest_hash, p.expected_version)), outputs: [] });
  }));
}
