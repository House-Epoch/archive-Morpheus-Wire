import { jobId, waveId } from '../ids.js';

// The homepage's read-only review of a wave or job (a confirmed browser session). Approval is not here: a paid action is
// approved only by the person's widget press, verified with Story Atom (press contract, internal.js + press.js). There is
// deliberately no MCP approval tool and no browser approval route.
export function executionApprovalRoutes(app, repo, config) {
  app.use('/operations', (req, res, next) => {
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });
  const session = async req => {
    const token = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '')?.[1];
    return token ? repo.identity(token, config.termsVersion) : null;
  };
  app.get('/operations/waves/:wave', async (req, res) => {
    const wave = waveId.parse(req.params.wave);
    const owner = await session(req);
    if (!owner) return res.status(401).json({ error: 'unauthorized' });
    const { owner_user_id, ...w } = await repo.reviewWave(owner, wave);
    res.json(w);
  });
  app.get('/operations/jobs/:job', async (req, res) => {
    const job = jobId.parse(req.params.job);
    const token = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '')?.[1];
    if (!token) return res.status(401).json({ error: 'unauthorized' });
    const owner = await repo.identity(token, config.termsVersion);
    res.json(await repo.reviewExecution(owner, job));
  });
}
