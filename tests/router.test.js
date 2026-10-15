import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clientMemory, negotiate } from '../src/core/router.js';

const ALL = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const sdk = { ui: '<html></html>' };
const mcp = { ui: null };

test('tier 1 hosts get the inline app only from a service that has one', () => {
  const chatgpt = negotiate({ clientInfo: { name: 'openai-mcp' }, scopes: ALL, service: sdk });
  assert.deepEqual([chatgpt.host, chatgpt.surface, chatgpt.ui_mime, chatgpt.media_drive, chatgpt.reasoning], ['chatgpt', 'inline_app', 'text/html;profile=mcp-app', 'stream_and_sync', 'read_write']);
  const claude = negotiate({ oauthClientName: 'Claude', scopes: ALL, service: sdk });
  assert.deepEqual([claude.host, claude.ui_mime, claude.signals[0]], ['claude', 'text/html;profile=mcp-app', 'oauth_client']);
  const fallback = negotiate({ clientInfo: { name: 'openai-mcp' }, scopes: ALL, service: mcp });
  assert.deepEqual([fallback.surface, fallback.media_drive, fallback.ui_mime], ['chat_exposed', 'reference_only', null]);
});

test('tier 2 and 3 hosts, orchestration depth and read-only scope', () => {
  const grok = negotiate({ hint: 'grok', scopes: ['projects:read'], service: sdk });
  assert.deepEqual([grok.surface, grok.orchestrate, grok.reasoning, grok.signals[0]], ['chat_exposed', 'server_batched', 'read_only', 'query']);
  assert.equal(negotiate({ clientInfo: { name: 'Grokbot' }, service: mcp }).surface, 'compact_receipt');
  assert.equal(negotiate({ clientInfo: { name: 'grok-cli' }, service: mcp }).host, 'grok');
  assert.equal(negotiate({ clientInfo: { name: 'claude-code' }, service: sdk }).host, 'cli');
  assert.equal(negotiate({ userAgent: 'gemini-cli/2.1', service: mcp }).orchestrate, 'autonomous_loop');
  assert.equal(negotiate({ clientInfo: { name: 'kimi' }, service: mcp }).orchestrate, 'server_batched');
  const unknown = negotiate({ clientInfo: { name: 'some-agent' }, service: mcp });
  assert.deepEqual([unknown.host, unknown.surface, unknown.signals.length], ['generic', 'chat_exposed', 0]);
});

test('the query hint wins, and a client advertising MCP Apps gets the inline app', () => {
  assert.equal(negotiate({ hint: 'gemini', clientInfo: { name: 'openai-mcp' }, service: sdk }).host, 'gemini');
  const apps = negotiate({ clientInfo: { name: 'some-editor' }, capabilities: { extensions: { 'io.modelcontextprotocol/ui': { mimeTypes: ['text/html;profile=mcp-app'] } } }, scopes: ALL, service: sdk });
  assert.equal(apps.surface, 'inline_app');
});

test('client memory expires and evicts', () => {
  const memory = clientMemory({ ttl: 50, max: 2 });
  memory.remember('a', { clientInfo: { name: 'x' } });
  memory.remember('b', { clientInfo: { name: 'y' } });
  memory.remember('c', { clientInfo: { name: 'z' } });
  assert.equal(memory.recall('a'), null);
  assert.equal(memory.recall('c').clientInfo.name, 'z');
});
