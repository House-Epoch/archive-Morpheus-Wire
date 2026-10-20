import { z } from 'zod';
import { jobView } from './jobs.js';
import { jobId, waveId } from '../ids.js';

const approval = z.object({
  manifest_hash: z.string().regex(/^[a-f0-9]{64}$/), expected_version: z.number().int().positive(),
  approved_by_user: z.literal(true), accept_unquoted_cost: z.literal(true),
}).strict();

// The homepage fallback for approval (a confirmed browser session). The APPROVE widget's press reaches Morpheus Wire
// through Story Atom (internal.js). There is deliberately no MCP approval tool.
export function executionApprovalRoutes(app, repo, config) {
  app.use('/operations', (req, res, next) => {
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });
  // Waves: the itemized estimate of one chunk of paid media, approved once for all its items (v0.11).
  const waveApproval = z.object({ manifest_hash: z.string().regex(/^[a-f0-9]{64}$/), expected_version: z.number().int().positive(), approved_by_user: z.literal(true) }).strict();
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
  app.post('/operations/waves/:wave/approve', async (req, res) => {
    const wave = waveId.parse(req.params.wave);
    const p = waveApproval.parse(req.body);
    // A confirmed Supabase session of the wave's owner, with the current beta terms; an MCP bearer cannot approve.
    const owner = await session(req);
    if (!owner) return res.status(401).json({ error: 'unauthorized' });
    const { owner_user_id, ...w } = await repo.approveWave(owner, wave, p.manifest_hash, p.expected_version);
    res.json(w);
  });
  app.get('/operations/jobs/:job', async (req, res) => {
    const job = jobId.parse(req.params.job);
    const token = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '')?.[1];
    if (!token) return res.status(401).json({ error: 'unauthorized' });
    const owner = await repo.identity(token, config.termsVersion);
    res.json(await repo.reviewExecution(owner, job));
  });
  app.post('/operations/jobs/:job/approve', async (req, res) => {
    const job = jobId.parse(req.params.job);
    const p = approval.parse(req.body);
    const token = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '')?.[1];
    if (!token) return res.status(401).json({ error: 'unauthorized' });
    // Supabase session verification, confirmed account, and configured current beta terms.
    // A Morpheus opaque MCP bearer is not a browser session and cannot impersonate consent.
    const owner = await repo.identity(token, config.termsVersion);
    const result = await repo.approveExecution(owner, job, p.manifest_hash, p.expected_version);
    res.json(jobView(result));
  });
}
