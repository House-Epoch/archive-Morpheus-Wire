import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { startSpatialHost } from './spatial-host.mjs';

test('startSpatialHost boots packaged SpatialLang on loopback and serves identical CLI/MCP tool calls', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'spatial-host-test-'));
  const host = await startSpatialHost({ workspaceDir: tmpDir, port: 0 });
  try {
    assert.match(host.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    assert.equal(host.mcpUrl, `${host.origin}/mcp`);

    const tools = await host.listTools();
    const names = tools.map(t => t.name);
    for (const expected of ['spatial_guide', 'spatial_world', 'spatial_scope', 'spatial_apply', 'spatial_stamp', 'spatial_status', 'spatial_scene', 'spatial_job']) {
      assert.ok(names.includes(expected), `expected tool ${expected} in ${names.join(', ')}`);
    }

    const guideRes = await host.callTool('spatial_guide', { topic: 'worlds' });
    assert.equal(Boolean(guideRes.isError), false);
    const guideText = (guideRes.content || []).map(c => c.text || '').join('\n');
    assert.ok(guideText.includes('complete, rational, working architectural space'), 'vendored AGENT_WORLDS.md includes rational architectural planning');

    const scopeRes = await host.callTool('spatial_scope', { action: 'status' });
    assert.equal(Boolean(scopeRes.isError), false);
    const scopeText = (scopeRes.content || []).map(c => c.text || '').join('\n');
    assert.ok(scopeText.includes('[SPX OK]'));

    // Verify HTTP JSON-RPC on host.mcpUrl returns the exact same tools
    const httpRes = await fetch(host.mcpUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 42, method: 'tools/list', params: {} }),
    });
    assert.equal(httpRes.status, 200);
    const httpJson = await httpRes.json();
    assert.deepEqual(httpJson.result.tools.map(t => t.name), names);
  } finally {
    await host.close();
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
