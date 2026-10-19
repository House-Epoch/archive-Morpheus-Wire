// Real HTTP parser/serializer and real form compiler. Persistence is covered by the PG suites.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createStoryAtomServer } from '../service/server.mjs';
import { STORY_TOOLS } from '../service/story_tools.mjs';
import { compileNodeForm, publicNodeForm } from '../service/node_forms.mjs';
import { instructionsForStage, reinforceResponse } from '../service/pipeline.mjs';
import { ROLE_REINFORCEMENT, WORKSPACE_REINFORCEMENT } from '../service/schema_mode.mjs';
import { createCompactFormFixture } from './compact_form_fixture.mjs';

test('compact cleanup and living forms fit the actual HTTP route and submit without changing immutable metadata', async t => {
  for (const [stage, node_count] of [['cleanup', 100], ['living', 200]]) {
    await t.test(stage + ' ' + node_count + ' nodes and 30 source moments', async () => {
      const fixture = createCompactFormFixture({ stage, node_count });
      const instructions = instructionsForStage(stage);
      const identity = { owner_user_id: 'user_transport_test', client_id: 'oauth_client_transport_test', scopes: ['projects:read', 'projects:write'] };
      let submissions = 0;
      const toolService = {
        tools: STORY_TOOLS.filter(tool => ['story_atom_next', 'story_atom_submit'].includes(tool.name)),
        async call(name, args, context) {
          assert.equal(context.owner_user_id, identity.owner_user_id);
          assert.equal(args.project_id, 'project_transport_test');
          if (name === 'story_atom_next') return reinforceResponse({ run: 'run_benchmark_0001', project_id: args.project_id,
            stage, source_status: 'ready', done: false, instructions, form: publicNodeForm(fixture.issued),
            source: fixture.time_points.map(({ id, text }) => ({ id, text })) });
          submissions++;
          const compiled = compileNodeForm(fixture.issued, args.answer, fixture.graph, fixture.context);
          return reinforceResponse({ accepted: compiled.accepted, nodes: compiled.nodes, flags: compiled.flags });
        },
      };
      const server = createStoryAtomServer({ toolService, authentication: {
        publicOrigin: 'https://story.transport.test',
        authenticate: async authorization => {
          if (authorization !== 'Bearer transport_test') throw Object.assign(Error('unauthorized'), { status: 401 });
          return identity;
        },
      } });
      await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
      const endpoint = 'http://127.0.0.1:' + server.address().port + '/mcp';
      const call = async (name, extra = {}) => {
        const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: {
          name, arguments: { project_id: 'project_transport_test', run: 'run_benchmark_0001', ...extra },
        } });
        const response = await fetch(endpoint, { method: 'POST', headers: {
          Authorization: 'Bearer transport_test', 'Content-Type': 'application/json',
        }, body });
        const raw = await response.text();
        assert.equal(response.status, 200, raw);
        return { request_bytes: Buffer.byteLength(body), response_bytes: Buffer.byteLength(raw), raw, result: JSON.parse(raw).result };
      };
      try {
        const next = await call('story_atom_next');
        assert.ok(next.response_bytes < 262144, 'HTTP response exceeds the existing request budget');
        assert.deepEqual(next.result.structuredContent.form, fixture.form);
        assert.deepEqual(next.result.structuredContent.source, fixture.time_points.map(({ id, text }) => ({ id, text })));
        assert.equal(next.result.structuredContent.instructions, instructions);
        assert.ok(next.result.content.some(item => item.type === 'text' && item.text === instructions));
        assert.ok(!next.raw.includes('private_context'));
        assert.equal(next.result.structuredContent.graph, undefined);
        const text = next.result.content.filter(item => item.type === 'text').map(item => item.text).join('\n');
        assert.ok(text.includes(ROLE_REINFORCEMENT)); assert.ok(text.includes(WORKSPACE_REINFORCEMENT));
        assert.ok(!text.includes('"form_id"'), 'full form was duplicated into content');
        const submit = await call('story_atom_submit', { answer: fixture.filled });
        assert.ok(submit.request_bytes < 262144, 'filled form exceeds the unchanged HTTP parser limit');
        assert.equal(submit.result.structuredContent.accepted, true, JSON.stringify(submit.result.structuredContent.flags));
        const changed = submit.result.structuredContent.nodes.find(node => node.id === fixture.graph.nodes[0].id);
        assert.equal(changed.fields.description, 'The source confirms this character waits patiently.');
        assert.equal(submissions, 1);
        t.diagnostic(stage + ': response=' + next.response_bytes + ' bytes; filled submission=' + submit.request_bytes + ' bytes');
      } finally { await new Promise(resolve => server.close(resolve)); }
    });
  }
});
