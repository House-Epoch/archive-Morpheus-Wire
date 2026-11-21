import test from 'node:test';
import assert from 'node:assert/strict';
import { providerReportedAmount } from '../src/core/execution/provider-io.js';
import { jobView } from '../src/core/execution/jobs.js';

// Rule-Clear-Authority detail 8: Morpheus Wire shows the provider's own tracked amount, as the provider sent it.
test('the provider\'s own amount passes through as it was sent; none sent is null', () => {
  assert.deepEqual(providerReportedAmount({ structuredContent: { job_id: 'x', credits_used: 1.5, cost_usd: '0.12', status: 'queued' } }), { credits_used: 1.5, cost_usd: '0.12' });
  assert.deepEqual(providerReportedAmount({ content: [{ type: 'text', text: JSON.stringify({ id: 'y', credits: 3 }) }] }), { credits: 3 });
  assert.equal(providerReportedAmount({ structuredContent: { job_id: 'x' } }), null);
  assert.equal(providerReportedAmount(null), null);
});

test('a job read carries provider_reported_amount', () => {
  const job = { job_id: 'job_1', project_id: 'project_julie', version: 1, state: 'response_received', spec: { provider: 'higgsfield', route: 'clip', tool: 'generate_video' },
    response: { structuredContent: { job_id: 'x', credits_charged: 15 } } };
  assert.deepEqual(jobView(job).provider_reported_amount, { credits_charged: 15 });
  assert.equal(jobView({ ...job, response: null }).provider_reported_amount, null);
});
