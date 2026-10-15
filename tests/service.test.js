import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { service } from '../src/service.js';
import { stack } from './stack.js';

test('this service is the sdk role with the built inline workspace', async () => {
  assert.deepEqual([service.role, service.redirectPolicy, service.uiFile], ['sdk', 'allowlist', 'dist/widget.html']);
  const html = await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8');
  assert.match(html, /^<!doctype html>/);
  assert.ok(html.includes('openai:set_globals'), 'ChatGPT bridge is bundled');
  assert.ok(html.includes('ui/update-model-context'), 'MCP Apps bridge is bundled');
  assert.ok(!html.includes('</script') || html.indexOf('</script') === html.lastIndexOf('</script'), 'no early script close');
});

test('the built workspace is served to ChatGPT and Claude', async () => {
  const html = await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8');
  const s = await stack({ service: { ...service, ui: html } });
  try {
    for (const [client, mime] of [['chatgpt', 'text/html;profile=mcp-app'], ['claude', 'text/html;profile=mcp-app']]) {
      const content = (await s.rpc('resources/read', { uri: 'ui://morpheus-wire/workspace.html' }, { client })).body.result.contents[0];
      assert.equal(content.mimeType, mime);
      assert.equal(content.text, html);
    }
  } finally { await s.close(); }
});
