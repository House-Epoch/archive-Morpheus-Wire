import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LOCAL_READ_TOOLS, MW_READ_TOOLS, MW_WRITE_TOOLS, guardCloudClient, guardJobPress, isCloudWritePath } from './cloud-write-guard.mjs';

// A spy cloud client: records every call that reaches it.
function spyClient(tools = []) {
  const reached = [];
  return {
    reached,
    tools: tools.map(name => ({ name })),
    instructions: 'mw instructions',
    call: async (name, args) => { reached.push({ name, args }); return { content: [{ type: 'text', text: 'cloud ok' }], structuredContent: { cloud: true } }; },
  };
}

function logSink() {
  const lines = [];
  return { lines, log: line => lines.push(line) };
}

const localSpy = (result = { media_id: 'media_' + '0'.repeat(32) }) => {
  const calls = [];
  return {
    calls,
    linkNodeMedia: async args => { calls.push(['linkNodeMedia', args]); return result; },
    saveMedia: async args => { calls.push(['saveMedia', args]); return result; },
    deleteProjectMedia: async args => { calls.push(['deleteProjectMedia', args]); return result; },
    planTrailer: async args => { calls.push(['planTrailer', args]); return result; },
    saveTrailerPlan: async args => { calls.push(['saveTrailerPlan', args]); return result; },
    setWorkspaceCorrections: async args => { calls.push(['setWorkspaceCorrections', args]); return result; },
  };
};

test('the audited write set and read set are the mw tools the operator calls', () => {
  assert.deepEqual([...MW_WRITE_TOOLS].sort(), [
    'approve_storyboard', 'cancel_provider_job', 'collect_provider_job', 'compose_style_sheet', 'delete_project_media', 'execute_provider_job',
    'finalize_media_upload', 'import_exploration_image', 'link_node_media', 'plan_trailer', 'prepare_provider_job', 'prepare_wave_item',
    'request_wave_approval', 'reserve_media_upload', 'save_trailer_plan', 'set_master_audio', 'set_workspace_corrections', 'submit_review',


  ]);
  assert.deepEqual([...MW_READ_TOOLS].sort(), [
    'get_agent_policy', 'get_media_delivery', 'get_skill', 'get_workspace_audio', 'list_media', 'list_node_media',
    'read_provider_job', 'read_wave', 'review_results',
  ]);
  assert.deepEqual([...LOCAL_READ_TOOLS].sort(), [
    'get_agent_policy', 'get_media_delivery', 'get_skill', 'get_workspace_audio', 'list_media', 'list_node_media',
  ]);
  for (const name of LOCAL_READ_TOOLS) assert.equal(MW_READ_TOOLS.has(name), true, name);
  for (const name of ['read_wave', 'review_results', 'read_provider_job']) assert.equal(LOCAL_READ_TOOLS.has(name), false, name);
  for (const name of MW_READ_TOOLS) assert.equal(MW_WRITE_TOOLS.has(name), false, name);
});

test('no mw write tool ever reaches the underlying cloud client', async () => {
  const client = spyClient();
  const { log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log });
  for (const name of MW_WRITE_TOOLS) {
    const result = await guarded.call(name, { project_id: 'p1', media_id: 'm1', node: 'n1' });
    assert.ok(result && typeof result === 'object', name);
  }
  assert.deepEqual(client.reached, [], 'the cloud client must receive no write');
});

test('link_node_media goes to the local handler and returns an MCP success shape', async () => {
  const client = spyClient();
  const local = localSpy({ link_id: 'local-1' });
  const { lines, log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local, log });
  const args = { project_id: 'p1', media_id: 'media_' + 'a'.repeat(32), node: 'character_1', role: 'reference' };
  const out = await guarded.call('link_node_media', args);
  assert.deepEqual(local.calls, [['linkNodeMedia', args]]);
  assert.deepEqual(client.reached, []);
  assert.equal(out.isError, undefined);
  assert.equal(out.content[0].type, 'text');
  assert.equal(typeof out.content[0].text, 'string');
  assert.equal(out.structuredContent.ok, true);
  assert.equal(out.structuredContent.local, true);
  assert.equal(out.structuredContent.link_id, 'local-1');
  assert.equal(lines.length, 1);
  assert.equal(lines[0].action, 'redirected');
});

test('reserve, finalize and import route to the local saveMedia handler', async () => {
  const client = spyClient();
  const local = localSpy({ media_id: 'media_' + 'b'.repeat(32), status: 'ready' });
  const guarded = guardCloudClient({ service: 'mw', client, local, log: () => {} });
  for (const name of ['reserve_media_upload', 'finalize_media_upload', 'import_exploration_image']) {
    const out = await guarded.call(name, { project_id: 'p1', filename: 'x.png' });
    assert.equal(out.structuredContent.ok, true, name);
    assert.equal(out.structuredContent.media_id, 'media_' + 'b'.repeat(32), name);
  }
  assert.deepEqual(local.calls.map(c => c[0]), ['saveMedia', 'saveMedia', 'saveMedia']);
  assert.deepEqual(client.reached, []);
});

test('a throwing local handler returns an isError result and never throws', async () => {
  const client = spyClient();
  const local = { linkNodeMedia: async () => { throw new Error('secret path C:/x/y'); }, saveMedia: async () => ({}) };
  const { lines, log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local, log });
  const out = await guarded.call('link_node_media', { project_id: 'p1' });
  assert.equal(out.isError, true);
  assert.equal(out.content[0].text.includes('secret path'), false);
  assert.deepEqual(client.reached, []);
  assert.equal(JSON.stringify(lines).includes('secret path'), false);
});

test('an unknown tool is blocked, fails closed and is logged', async () => {
  const client = spyClient();
  const { lines, log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log });
  const out = await guarded.call('delete_everything', { project_id: 'p1', secret: 'abc-123' });
  assert.equal(out.isError, true);
  assert.deepEqual(client.reached, []);
  assert.equal(lines.length, 1);
  assert.equal(lines[0].action, 'blocked');
  assert.equal(lines[0].reason, 'unknown_tool');
  assert.equal(lines[0].tool, 'unknown_tool');
  assert.equal(JSON.stringify(lines).includes('abc-123'), false, 'no argument content in the log');
});

test('the local read set passes through to the cloud client with its args unchanged, and is not logged', async () => {
  const client = spyClient();
  const { lines, log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log });
  for (const name of LOCAL_READ_TOOLS) {
    const args = { project_id: 'p1', media_id: 'media_' + 'c'.repeat(32), node_id: 'character_1' };
    const out = await guarded.call(name, args);
    assert.equal(client.reached.at(-1).name, name, name);
    assert.equal(client.reached.at(-1).args, args, name + ': the same args object reaches the client');
    assert.deepEqual(out, { content: [{ type: 'text', text: 'cloud ok' }], structuredContent: { cloud: true } }, name);
  }
  assert.equal(client.reached.length, LOCAL_READ_TOOLS.size);
  assert.deepEqual(lines, [], 'an allowed read is not logged as blocked');
});

test('get_skill and get_agent_policy are known reads and pass through; an unknown tool still fails closed', async () => {
  const client = spyClient();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log: () => {} });
  assert.equal((await guarded.call('get_skill', { name: 'story' })).structuredContent.cloud, true);
  assert.equal((await guarded.call('get_agent_policy', {})).structuredContent.cloud, true);
  assert.deepEqual(client.reached, [{ name: 'get_skill', args: { name: 'story' } }, { name: 'get_agent_policy', args: {} }]);
  assert.equal((await guarded.call('get_secret_store', {})).isError, true);
  assert.equal(client.reached.length, 2);
});

test('a read tool outside the local set is blocked, and a caller can narrow the set', async () => {
  const client = spyClient();
  const { lines, log } = logSink();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log });
  for (const name of ['read_wave', 'review_results', 'read_provider_job']) {
    const out = await guarded.call(name, { project_id: 'p1', wave_id: 'w1' });
    assert.equal(out.isError, true, name);
    assert.equal(out.content[0].text, 'local_mode_unavailable: ' + name + ' needs the cloud; Local Studio keeps all data local (D12).', name);
  }
  assert.deepEqual(client.reached, []);
  assert.deepEqual(lines.map(line => line.reason), ['cloud_read', 'cloud_read', 'cloud_read']);

  const narrowed = guardCloudClient({ service: 'mw', client, local: localSpy(), log, localReads: new Set(['list_media']) });
  assert.equal((await narrowed.call('list_media', { project_id: 'p1' })).structuredContent.cloud, true);
  assert.equal((await narrowed.call('list_node_media', { project_id: 'p1' })).isError, true, 'only the named read passes through');
  assert.deepEqual(client.reached.map(c => c.name), ['list_media']);
});

test('the job press is refused locally: the cloud press is never called and a coded error is thrown', async () => {
  let pressCalls = 0;
  const press = async () => { pressCalls += 1; return { version: 1 }; };
  const { lines, log } = logSink();
  const blocked = guardJobPress(press, log);
  await assert.rejects(blocked({ owner: 'user_1', project_id: 'p1', job_id: 'job_secret_1', manifest_hash: 'h', expected_version: 1 }),
    error => error.code === 'provider_job_press_blocked');
  assert.equal(pressCalls, 0);
  assert.equal(lines.length, 1);
  assert.equal(lines[0].route, 'provider_job_press');
  assert.equal(lines[0].action, 'blocked');
  assert.equal(JSON.stringify(lines).includes('job_secret_1'), false, 'no argument content in the log');
  assert.equal(typeof guardJobPress(null, log), 'function', 'a missing press still yields a refusing press');
});

test('wave, review, storyboard and style tools return an isError local_mode_unavailable result', async () => {
  const client = spyClient();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log: () => {} });
  const names = ['request_wave_approval', 'submit_review', 'prepare_wave_item', 'approve_storyboard', 'compose_style_sheet', 'set_master_audio'];
  for (const name of names) {
    const out = await guarded.call(name, { project_id: 'p1', wave_id: 'wave_' + '1'.repeat(32) });
    assert.equal(out.isError, true, name);
    assert.equal(out.content.length, 1, name);
    assert.equal(out.content[0].type, 'text', name);
    assert.equal(out.content[0].text, 'local_mode_unavailable: ' + name + ' needs the cloud; Local Studio keeps all data local (D12).', name);
  }
  assert.deepEqual(client.reached, []);
});

test('provider job writes are blocked, and the provider start path is blocked for direct fetches', async () => {
  const client = spyClient();
  const guarded = guardCloudClient({ service: 'mw', client, local: localSpy(), log: () => {} });
  for (const name of ['prepare_provider_job', 'execute_provider_job', 'cancel_provider_job', 'collect_provider_job']) {
    assert.equal((await guarded.call(name, { project_id: 'p1' })).isError, true, name);
  }
  assert.deepEqual(client.reached, []);
  assert.deepEqual(isCloudWritePath('POST', 'https://mw.example/providers/higgsfield/start'), { blocked: true, reason: 'provider_connection_start' });
  assert.deepEqual(isCloudWritePath('POST', '/providers/' + 'runway' + '/start'), { blocked: true, reason: 'provider_connection_start' });
  assert.deepEqual(isCloudWritePath('POST', 'https://mw.example/internal/job_approve'), { blocked: true, reason: 'provider_job_press' });
});

test('isCloudWritePath passes provider reads and logs one line for a blocked call', () => {
  assert.deepEqual(isCloudWritePath('GET', 'https://mw.example/providers/connections'), { blocked: false });
  assert.deepEqual(isCloudWritePath('get', '/providers/higgsfield/balance'), { blocked: false });
  assert.equal(isCloudWritePath('POST', '/providers/higgsfield/images').blocked, true);
  const { lines, log } = logSink();
  isCloudWritePath('POST', '/providers/higgsfield/start', log);
  isCloudWritePath('GET', '/providers/connections', log);
  assert.equal(lines.length, 1);
  assert.equal(lines[0].action, 'blocked');
  assert.equal(lines[0].service, 'mw');
  assert.equal(JSON.stringify(lines).includes('/start'), false, 'the path is not logged');
});

test('a non-mw service is returned untouched', () => {
  const client = spyClient();
  assert.equal(guardCloudClient({ service: 'sa', client, local: localSpy() }), client);
  assert.equal(guardCloudClient({ service: 'sdk', client, local: localSpy() }), client);
});
