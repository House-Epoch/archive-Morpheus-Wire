import { z } from 'zod';
import { jobView } from './jobs.js';

const approval = z.object({
  manifest_hash: z.string().regex(/^[a-f0-9]{64}$/), expected_version: z.number().int().positive(),
  approved_by_user: z.literal(true), accept_unquoted_cost: z.literal(true),
}).strict();

// This is backend authorization, not an SDK component. There is deliberately no MCP approval tool.
export function executionApprovalRoutes(app, repo, config) {
  app.use('/operations', (req, res, next) => {
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });
  app.get('/operations/jobs/:job', async (req, res) => {
    const job = z.uuid().parse(req.params.job);
    const token = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '')?.[1];
    if (!token) return res.status(401).json({ error: 'unauthorized' });
    const owner = await repo.identity(token, config.termsVersion);
    res.json(await repo.reviewExecution(owner, job));
  });
  app.post('/operations/jobs/:job/approve', async (req, res) => {
    const job = z.uuid().parse(req.params.job);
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
